"""Kernel falso en proceso, para probar la app sin subprocesos."""

from __future__ import annotations

import ast
import contextlib
import io
from collections.abc import Sequence

from nbaudit.domain.model import CellResult, Execution


class FakeKernel:
    def __init__(self, flaky: bool = False) -> None:
        self.calls = 0
        self.flaky = flaky

    def run(self, sources: Sequence[str], order: Sequence[int]) -> Execution:
        self.calls += 1
        g: dict[str, object] = {"__name__": "__main__", "LLAMADA": self.calls}
        results = []
        for i in order:
            buf = io.StringIO()
            try:
                tree = ast.parse(sources[i])
                last = tree.body.pop() if tree.body and isinstance(tree.body[-1], ast.Expr) else None
                with contextlib.redirect_stdout(buf):
                    exec(compile(tree, "<c>", "exec"), g)
                    if isinstance(last, ast.Expr):
                        v = eval(compile(ast.Expression(last.value), "<c>", "eval"), g)
                        if v is not None:
                            print(repr(v))
                if self.flaky and self.calls > 6:
                    raise RuntimeError("inestable")
                results.append(CellResult(buf.getvalue()))
            except Exception as e:
                results.append(CellResult(buf.getvalue(), f"{type(e).__name__}: {e}"))
                break
        return Execution(tuple(order), tuple(results))
