"""Modelo: celdas, ejecuciones y hallazgos. Las celdas se identifican por su posición entre las celdas de código
(0-based); `number` es la posición en el notebook completo (1-based), la que ve el usuario."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import StrEnum


@dataclass(frozen=True)
class Cell:
    number: int
    source: str
    execution_count: int | None = None
    saved_output: str | None = None

    @property
    def head(self) -> str:
        for line in self.source.splitlines():
            if line.strip():
                return line.strip()[:60]
        return ""


@dataclass(frozen=True)
class Notebook:
    name: str
    cells: tuple[Cell, ...]

    def recorded_order(self) -> list[int] | None:
        """Orden de la última ejecución de cada celda según los contadores guardados, si no es el de arriba
        hacia abajo. Es la mejor pista de cómo la corrió el autor."""
        ran = [(c.execution_count, i) for i, c in enumerate(self.cells) if c.execution_count is not None]
        order = [i for _, i in sorted(ran)]
        return order if order != sorted(order) else None


@dataclass(frozen=True)
class CellResult:
    output: str
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.error is None

    @property
    def error_type(self) -> str | None:
        return self.error.split(":", 1)[0] if self.error else None


@dataclass(frozen=True)
class Execution:
    order: tuple[int, ...]
    results: tuple[CellResult, ...]

    def last(self) -> CellResult | None:
        """Resultado del último paso del orden, o None si la ejecución se cortó antes."""
        return self.results[-1] if len(self.results) == len(self.order) and self.results else None

    def first_error(self) -> int | None:
        for pos, r in enumerate(self.results):
            if not r.ok:
                return pos
        return None


class Kind(StrEnum):
    ORDER = "falla-en-orden"  # de arriba hacia abajo falla; otro orden funciona
    HIDDEN = "estado-oculto"  # falla y ningún orden de las celdas que quedan lo arregla
    STALE = "salida-rancia"  # corre, pero la salida guardada vino de otro orden
    RERUN = "no-idempotente"  # la salida guardada vino de correr una celda más de una vez
    UNREPRODUCIBLE = "irreproducible"  # la salida guardada no sale con ningún orden probado


@dataclass
class Finding:
    kind: Kind
    cell: int
    detail: str
    failing: list[int]
    working: list[int] | None = None
    runs: int = 0
    confirmed: bool = False
    why: list[str] = field(default_factory=list)


_ADDR = re.compile(r"0x[0-9a-fA-F]+")


def normalize(text: str) -> str:
    """Normaliza salidas para compararlas: espacios al final de línea y direcciones de memoria."""
    lines = [_ADDR.sub("0x…", line.rstrip()) for line in text.splitlines()]
    while lines and not lines[-1]:
        lines.pop()
    return "\n".join(lines)
