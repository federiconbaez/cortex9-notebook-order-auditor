"""CLI de nbaudit."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence

from nbaudit.adapters.ipynb import IpynbSource, NotebookError
from nbaudit.adapters.kernel import KernelError, SubprocessKernel
from nbaudit.adapters.report import JsonReport, TextReport
from nbaudit.app import BudgetExceeded, Options, audit

EPILOG = """códigos de salida: 0 sin problemas, 1 algún notebook depende del orden o de estado oculto, 2 error.
Cada ejecución es un intérprete nuevo en un directorio vacío (o una copia de --datos)."""


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="nbaudit",
        description="Detecta notebooks que solo funcionan en cierto orden o con estado oculto, "
        "y da el orden mínimo que lo reproduce.",
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="auditar notebooks", epilog=EPILOG,
                       formatter_class=argparse.RawDescriptionHelpFormatter)  # fmt: skip
    c.add_argument("notebooks", nargs="+", help="archivos .ipynb")
    c.add_argument("--python", default="python", help="intérprete con las dependencias del notebook")
    c.add_argument("--datos", help="directorio que se copia como directorio de trabajo de cada ejecución")
    c.add_argument("--timeout", type=float, default=30.0, help="segundos por ejecución (por defecto 30)")
    c.add_argument("--max-runs", type=int, default=200, help="máximo de ejecuciones por notebook")
    c.add_argument("--sin-guia", action="store_true", help="no usar el dataflow para ordenar candidatos")
    c.add_argument("--json", action="store_true", help="salida JSON (una línea por notebook)")
    return p


def main(argv: Sequence[str] | None = None) -> int:
    try:
        args = parser().parse_args(argv)
    except SystemExit as e:
        return 0 if e.code == 0 else 2
    kernel = SubprocessKernel(args.python, args.timeout, args.datos)
    report = JsonReport() if args.json else TextReport()
    opts = Options(guided=not args.sin_guia, max_runs=args.max_runs)
    bad = False
    for path in args.notebooks:
        try:
            nb = IpynbSource().load(path)
            findings, runs = audit(nb, kernel, opts)
        except (NotebookError, KernelError, BudgetExceeded) as e:
            print(f"nbaudit: {e}", file=sys.stderr)
            return 2
        sys.stdout.write(report.write(nb, findings, runs))
        bad = bad or bool(findings)
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
