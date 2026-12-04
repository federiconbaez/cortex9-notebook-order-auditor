"""Caso de uso: auditar un notebook. Corre de arriba hacia abajo en un kernel nuevo (dos veces, para separar lo
no determinista); si una celda falla o su salida no coincide con la guardada, prueba permutaciones mínimas
propuestas por el dataflow, minimiza con ddmin el orden que falla y el que funciona, y los confirma."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from nbaudit.domain import plan
from nbaudit.domain.dataflow import Flow, analyze
from nbaudit.domain.ddmin import ddmin
from nbaudit.domain.model import CellResult, Execution, Finding, Kind, Notebook, normalize
from nbaudit.ports import Kernel


class BudgetExceeded(Exception):
    pass


@dataclass(frozen=True)
class Options:
    guided: bool = True
    max_runs: int = 200


class _Counted:
    def __init__(self, kernel: Kernel, sources: list[str], limit: int) -> None:
        self.kernel, self.sources, self.limit = kernel, sources, limit
        self.cache: dict[tuple[int, ...], Execution] = {}
        self.total = 0

    def run(self, order: tuple[int, ...], *, fresh: bool = False) -> Execution:
        if fresh or order not in self.cache:
            if self.total >= self.limit:
                raise BudgetExceeded(f"se alcanzó el máximo de {self.limit} ejecuciones")
            self.total += 1
            ex = self.kernel.run(self.sources, order)
            if fresh:
                return ex
            self.cache[order] = ex
        return self.cache[order]

    def last(self, order: tuple[int, ...], *, fresh: bool = False) -> CellResult | None:
        return self.run(order, fresh=fresh).last()


Check = Callable[[CellResult | None], bool]


def _minimize(counted: _Counted, order: tuple[int, ...], keep: Check) -> list[int]:
    """Saca del orden todas las celdas que no hacen falta para que el último paso siga cumpliendo `keep`."""
    target = order[-1]
    rest = ddmin(list(order[:-1]), lambda sub: keep(counted.last((*sub, target))))
    return [*rest, target]


def _search(counted: _Counted, cands: list[plan.Candidate], ok: Check) -> plan.Candidate | None:
    for c in cands:
        if ok(counted.last(c.order)):
            return c
    return None


def _flows(nb: Notebook) -> list[Flow]:
    return [analyze(c.source) for c in nb.cells]


def audit(nb: Notebook, kernel: Kernel, opts: Options | None = None) -> tuple[list[Finding], int]:
    """Audita un notebook. Devuelve a lo sumo un hallazgo (el primero en orden de arriba hacia abajo: después de
    una celda rota, lo que sigue no se puede juzgar) y la cantidad de ejecuciones."""
    opts = opts or Options()
    if not nb.cells:
        return [], 0
    counted = _Counted(kernel, [c.source for c in nb.cells], opts.max_runs)
    ctx = _Ctx(nb, counted, _flows(nb), nb.recorded_order(), opts)
    base = tuple(range(len(nb.cells)))
    first = counted.run(base)
    pos = first.first_error()
    if pos is not None:
        return [ctx.explain_error(base[: pos + 1], first.results[pos])], counted.total
    second = counted.run(base, fresh=True)
    for i, cell in enumerate(nb.cells):
        if cell.saved_output is None:
            continue
        now, again = normalize(first.results[i].output), normalize(second.results[i].output)
        if now != again or now == normalize(cell.saved_output):
            continue
        return [ctx.explain_mismatch(base[: i + 1], first.results[i])], counted.total
    return [], counted.total


@dataclass
class _Ctx:
    nb: Notebook
    counted: _Counted
    flows: list[Flow]
    recorded: list[int] | None
    opts: Options

    def _number(self, i: int) -> int:
        return self.nb.cells[i].number

    def _finish(
        self, order: tuple[int, ...], found: plan.Candidate | None, bad: Check, good: Check
    ) -> tuple[list[int], list[int] | None, bool]:
        failing = _minimize(self.counted, order, bad)
        working = _minimize(self.counted, found.order, good) if found else None
        confirmed = bad(self.counted.last(tuple(failing), fresh=True))
        if working is not None:
            confirmed = confirmed and good(self.counted.last(tuple(working), fresh=True))
        return failing, working, confirmed

    def explain_error(self, order: tuple[int, ...], bad: CellResult) -> Finding:
        start = self.counted.total
        target, prefix = order[-1], order[:-1]
        cands = plan.for_error(
            self.flows, prefix, target, bad.error or "", self.recorded, guided=self.opts.guided
        )

        def fails(r: CellResult | None) -> bool:
            return r is not None and not r.ok and r.error_type == bad.error_type

        def works(r: CellResult | None) -> bool:
            return r is not None and r.ok

        found = _search(self.counted, cands, works)
        failing, working, confirmed = self._finish(order, found, fails, works)
        if found is None:
            why = ["ninguna permutación de las celdas que quedan lo arregla: estado oculto"]
            return Finding(Kind.HIDDEN, target, bad.error or "", failing, None, self.counted.total - start,
                           confirmed, why)  # fmt: skip
        return Finding(Kind.ORDER, target, bad.error or "", failing, working, self.counted.total - start,
                       confirmed, [found.explain(self._number)])  # fmt: skip

    def explain_mismatch(self, order: tuple[int, ...], now: CellResult) -> Finding:
        start = self.counted.total
        target, prefix = order[-1], order[:-1]
        saved = normalize(self.nb.cells[target].saved_output or "")
        current = normalize(now.output)
        cands = plan.for_mismatch(self.flows, prefix, target, self.recorded, guided=self.opts.guided)

        def matches(r: CellResult | None) -> bool:
            return r is not None and r.ok and normalize(r.output) == saved

        def differs(r: CellResult | None) -> bool:
            return r is not None and r.ok and normalize(r.output) == current

        found = _search(self.counted, cands, matches)
        failing, working, confirmed = self._finish(order, found, differs, matches)
        detail = f"la salida guardada {_short(saved)} no sale de arriba hacia abajo, que da {_short(current)}"
        runs = self.counted.total - start
        if found is None or working is None:
            why = ["ningún orden probado reproduce la salida guardada"]
            return Finding(Kind.UNREPRODUCIBLE, target, detail, failing, None, runs, confirmed, why)
        kind = Kind.RERUN if len(set(working)) < len(working) else Kind.STALE
        return Finding(kind, target, detail, failing, working, runs, confirmed, [found.explain(self._number)])


def _short(text: str) -> str:
    one = text.replace("\n", " ⏎ ")
    return repr(one if len(one) <= 40 else one[:39] + "…")
