"""Reportes en texto y JSON. Las celdas se muestran con su número en el notebook (1-based, contando markdown)."""

from __future__ import annotations

import json
from collections.abc import Sequence

from nbaudit.domain.model import Finding, Notebook


def _cells(nb: Notebook, order: Sequence[int]) -> str:
    return " → ".join(str(nb.cells[i].number) for i in order) if order else "(ninguna)"


class TextReport:
    def write(self, notebook: Notebook, findings: Sequence[Finding], runs: int) -> str:
        n = len(findings)
        head = f"{notebook.name}: " + (
            f"{n} problema" + ("s" if n != 1 else "") if n else "sin problemas de orden"
        )
        lines = [f"{head} ({runs} ejecuciones)"]
        for f in findings:
            c = notebook.cells[f.cell]
            lines.append(f"  {f.kind.value.upper():<15} celda {c.number} `{c.head}`: {f.detail}")
            lines.append(f"    falla:     celdas {_cells(notebook, f.failing)}")
            if f.working is not None:
                lines.append(f"    funciona:  celdas {_cells(notebook, f.working)}")
            for w in f.why:
                lines.append(f"    por qué:   {w}")
            if not f.confirmed:
                lines.append("    (sin confirmar: la re-ejecución no dio lo mismo)")
        return "\n".join(lines) + "\n"


class JsonReport:
    def write(self, notebook: Notebook, findings: Sequence[Finding], runs: int) -> str:
        def nums(order: Sequence[int] | None) -> list[int] | None:
            return None if order is None else [notebook.cells[i].number for i in order]

        doc = {
            "notebook": notebook.name,
            "runs": runs,
            "findings": [
                {
                    "kind": f.kind.value,
                    "cell": notebook.cells[f.cell].number,
                    "detail": f.detail,
                    "failing_order": nums(f.failing),
                    "working_order": nums(f.working),
                    "why": f.why,
                    "runs": f.runs,
                    "confirmed": f.confirmed,
                }
                for f in findings
            ],
        }
        return json.dumps(doc, ensure_ascii=False) + "\n"
