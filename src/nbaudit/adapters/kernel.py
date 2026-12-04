"""Kernel hermético: cada ejecución es un intérprete nuevo, en un directorio temporal vacío (o con una copia de
los datos indicados), con PYTHONHASHSEED fijo. No usa Jupyter: ejecuta las celdas como lo haría un kernel
(la última expresión se muestra con repr) y se corta en el primer error."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from collections.abc import Sequence

from nbaudit.domain.dataflow import strip_magics
from nbaudit.domain.model import CellResult, Execution

DRIVER = r"""
import ast, contextlib, io, json, sys
data = json.loads(sys.stdin.read())
real = sys.stdout
g = {"__name__": "__main__"}
for i in data["order"]:
    src, buf, err = data["sources"][i], io.StringIO(), None
    name = "<celda %d>" % i
    try:
        tree = ast.parse(src, name)
        last = None
        if tree.body and isinstance(tree.body[-1], ast.Expr):
            last = ast.Expression(tree.body.pop().value)
        with contextlib.redirect_stdout(buf):
            exec(compile(tree, name, "exec"), g)
            if last is not None:
                value = eval(compile(last, name, "eval"), g)
                if value is not None:
                    print(repr(value))
    except BaseException as e:
        err = "%s: %s" % (type(e).__name__, e)
    real.write(json.dumps({"output": buf.getvalue(), "error": err}) + "\n")
    real.flush()
    if err:
        break
"""


class KernelError(Exception):
    pass


class SubprocessKernel:
    def __init__(self, python: str = "python", timeout: float = 30.0, data_dir: str | None = None) -> None:
        self.python = python
        self.timeout = timeout
        self.data_dir = data_dir

    def run(self, sources: Sequence[str], order: Sequence[int]) -> Execution:
        payload = json.dumps({"sources": [strip_magics(s) for s in sources], "order": list(order)})
        env = {k: v for k, v in os.environ.items() if not k.startswith(("PYTHONSTARTUP", "JPY", "IPY"))}
        env["PYTHONHASHSEED"] = "0"
        timed_out = False
        with tempfile.TemporaryDirectory(prefix="nbaudit-") as tmp:
            cwd = tmp
            if self.data_dir:
                cwd = os.path.join(tmp, "datos")
                shutil.copytree(self.data_dir, cwd)
            try:
                p = subprocess.run(
                    [self.python, "-c", DRIVER],
                    input=payload,
                    capture_output=True,
                    text=True,
                    cwd=cwd,
                    env=env,
                    timeout=self.timeout,
                )
                stdout, code, stderr = p.stdout, p.returncode, p.stderr
            except subprocess.TimeoutExpired as e:
                raw = e.stdout or b""
                stdout = raw.decode() if isinstance(raw, bytes) else raw
                code, stderr, timed_out = 0, "", True
            except OSError as e:
                raise KernelError(f"no se pudo ejecutar {self.python}: {e}") from e
        results = []
        for line in stdout.splitlines():
            try:
                d = json.loads(line)
            except ValueError:
                continue
            results.append(CellResult(d["output"], d["error"]))
        if timed_out and len(results) < len(order):
            results.append(CellResult("", f"Timeout: más de {self.timeout:g} s"))
        elif len(results) < len(order) and (not results or results[-1].ok):
            if not results and code != 0 and "Traceback" in stderr:
                raise KernelError(f"el intérprete {self.python} falló: {stderr.strip().splitlines()[-1]}")
            results.append(CellResult("", f"Crash: el intérprete terminó con código {code}"))
        return Execution(tuple(order), tuple(results))
