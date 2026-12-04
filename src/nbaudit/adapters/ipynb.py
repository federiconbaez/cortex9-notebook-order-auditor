"""NotebookSource para archivos .ipynb (nbformat 4), sin depender de nbformat."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from nbaudit.domain.model import Cell, Notebook


class NotebookError(Exception):
    pass


def _text(v: Any) -> str:
    return "".join(v) if isinstance(v, list) else str(v or "")


def saved_output(outputs: list[dict[str, Any]]) -> str:
    """Salida guardada en el mismo formato que produce el kernel: stdout y luego el text/plain del resultado."""
    parts = []
    for o in outputs:
        if o.get("output_type") == "stream" and o.get("name") == "stdout":
            parts.append(_text(o.get("text")))
        elif o.get("output_type") == "execute_result":
            parts.append(_text(o.get("data", {}).get("text/plain")) + "\n")
    return "".join(parts)


class IpynbSource:
    def load(self, path: str) -> Notebook:
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            raise NotebookError(f"{path}: no se pudo leer el notebook ({e})") from e
        if not isinstance(data, dict) or not isinstance(data.get("cells"), list):
            raise NotebookError(f"{path}: no es un notebook de Jupyter (falta la lista de celdas)")
        cells = []
        for number, c in enumerate(data["cells"], start=1):
            if c.get("cell_type") != "code":
                continue
            count = c.get("execution_count")
            out = saved_output(c.get("outputs") or []) if count is not None else None
            cells.append(Cell(number, _text(c.get("source")), count, out))
        return Notebook(path, tuple(cells))


def write_notebook(path: str, cells: list[dict[str, Any]]) -> None:
    """Escribe un notebook nbformat 4 mínimo. Cada celda: source y, opcionalmente, markdown, execution_count,
    output (texto de stdout) y result (text/plain del resultado)."""
    out = []
    for c in cells:
        lines = c["source"].splitlines(keepends=True)
        if c.get("markdown"):
            out.append({"cell_type": "markdown", "metadata": {}, "source": lines})
            continue
        outputs: list[dict[str, Any]] = []
        if c.get("output"):
            outputs.append(
                {"output_type": "stream", "name": "stdout", "text": c["output"].splitlines(keepends=True)}
            )
        if c.get("result") is not None:
            outputs.append(
                {
                    "output_type": "execute_result",
                    "execution_count": c.get("execution_count"),
                    "metadata": {},
                    "data": {"text/plain": c["result"].splitlines(keepends=True)},
                }
            )
        out.append(
            {
                "cell_type": "code",
                "execution_count": c.get("execution_count"),
                "metadata": {},
                "outputs": outputs,
                "source": lines,
            }
        )
    nb = {
        "cells": out,
        "metadata": {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"}},
        "nbformat": 4,
        "nbformat_minor": 5,
    }
    Path(path).write_text(json.dumps(nb, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
