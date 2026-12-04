"""Órdenes candidatos. Cada candidato es una permutación mínima del orden de arriba hacia abajo hasta la celda
objetivo: insertar una celda posterior antes de quien la lee, sacar una celda anterior (moverla después) o
repetir una celda. El dataflow ordena los candidatos (primero los que explican el síntoma); después va el orden
que registró el autor y al final el resto, a ciegas, para lo que el AST no ve (archivos, entorno)."""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from nbaudit.domain.dataflow import Flow

_NAME = re.compile(r"name '(\w+)' is not defined")


@dataclass(frozen=True)
class Candidate:
    """`why` lleva `{}` donde va el número de la celda `cell` tal como la ve el usuario."""

    order: tuple[int, ...]
    why: str
    cell: int = -1

    def explain(self, number: Callable[[int], int]) -> str:
        return self.why.format(number(self.cell)) if self.cell >= 0 else self.why


def _unique(cands: list[Candidate]) -> list[Candidate]:
    seen: set[tuple[int, ...]] = set()
    out = []
    for c in cands:
        if c.order not in seen:
            seen.add(c.order)
            out.append(c)
    return out


def relevant(flows: Sequence[Flow], prefix: Sequence[int], target: int) -> set[str]:
    """Nombres de los que depende el objetivo, cerrando hacia atrás sobre el prefijo."""
    names = set(flows[target].uses)
    for k in reversed(prefix):
        if flows[k].writes & names:
            names |= set(flows[k].uses)
    return names


def unprovided(flows: Sequence[Flow], prefix: Sequence[int], target: int) -> list[str]:
    """Nombres que el objetivo o su prefijo leen sin que ninguna celda anterior los defina."""
    out: list[str] = []
    defined: set[str] = set()
    for k in [*prefix, target]:
        for n in flows[k].uses:
            if n not in defined and n not in out:
                out.append(n)
        defined |= flows[k].defs
        defined -= flows[k].kills
    return out


def _recorded(recorded: list[int] | None, target: int) -> list[Candidate]:
    if not recorded or target not in recorded:
        return []
    cut = len(recorded) - recorded[::-1].index(target)
    return [Candidate(tuple(recorded[:cut]), "orden registrado por los contadores de ejecución")]


def _blind(n: int, prefix: tuple[int, ...], target: int) -> list[Candidate]:
    later = [j for j in range(n) if j not in prefix and j != target]
    out = [Candidate((*prefix, j, target), "celda {} antes", j) for j in later]
    out += [Candidate((*(x for x in prefix if x != k), target), "celda {} después", k) for k in prefix]
    for i, k in enumerate(prefix):
        out.append(Candidate((*prefix[: i + 1], k, *prefix[i + 1 :], target), "celda {} dos veces", k))
    out.append(Candidate((*prefix, target, target), "celda {} dos veces", target))
    return out


def for_error(
    flows: Sequence[Flow],
    prefix: tuple[int, ...],
    target: int,
    error: str,
    recorded: list[int] | None,
    *,
    guided: bool = True,
) -> list[Candidate]:
    """Candidatos para que el objetivo, que falla de arriba hacia abajo, deje de fallar."""
    out: list[Candidate] = []
    if guided:
        names = [m.group(1) for m in [_NAME.search(error)] if m]
        names += [x for x in unprovided(flows, prefix, target) if x not in names]
        for name in names:
            for j, f in enumerate(flows):
                if j not in prefix and j != target and name in f.defs:
                    out.append(Candidate((*prefix, j, target), f"`{name}` se define en la celda {{}}", j))
            for k in prefix:
                if name in flows[k].kills:
                    order = (*(x for x in prefix if x != k), target)
                    out.append(Candidate(order, f"la celda {{}} borra `{name}`", k))
    out += _recorded(recorded, target)
    out += _blind(len(flows), prefix, target)
    return _unique(out)


def for_mismatch(
    flows: Sequence[Flow],
    prefix: tuple[int, ...],
    target: int,
    recorded: list[int] | None,
    *,
    guided: bool = True,
) -> list[Candidate]:
    """Candidatos para reproducir la salida guardada del objetivo, que de arriba hacia abajo da otra."""
    out: list[Candidate] = []
    if guided:
        names = relevant(flows, prefix, target)
        for j, f in enumerate(flows):
            hit = sorted(f.writes & names)
            if j in prefix or j == target or not hit:
                continue
            seq = (*prefix, target)
            readers = [p for p in range(len(seq)) if set(flows[seq[p]].uses) & f.writes]
            for p in reversed(readers):
                out.append(Candidate((*seq[:p], j, *seq[p:]), f"la celda {{}} cambia `{hit[0]}`", j))
        for i, k in enumerate(prefix):
            hit = sorted(flows[k].self_dependent & names)
            if hit:
                order = (*prefix[: i + 1], k, *prefix[i + 1 :], target)
                out.append(Candidate(order, f"la celda {{}} acumula `{hit[0]}`", k))
        if flows[target].self_dependent:
            hit = sorted(flows[target].self_dependent)
            out.append(Candidate((*prefix, target, target), f"la celda {{}} acumula `{hit[0]}`", target))
    out += _recorded(recorded, target)
    out += _blind(len(flows), prefix, target)
    return _unique(out)
