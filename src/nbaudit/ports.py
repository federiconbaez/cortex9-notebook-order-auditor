"""Puertos: de dónde salen los notebooks, cómo se ejecutan las celdas y cómo se reporta."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from nbaudit.domain.model import Execution, Finding, Notebook


class NotebookSource(Protocol):
    def load(self, path: str) -> Notebook: ...


class Kernel(Protocol):
    def run(self, sources: Sequence[str], order: Sequence[int]) -> Execution:
        """Ejecuta `order` (índices sobre `sources`) en un intérprete nuevo y un directorio vacío; se corta en el
        primer error."""
        ...


class Report(Protocol):
    def write(self, notebook: Notebook, findings: Sequence[Finding], runs: int) -> str: ...
