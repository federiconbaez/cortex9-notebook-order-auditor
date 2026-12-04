"""Delta debugging (ddmin, Zeller y Hildebrandt 2002) con un predicado inyectado.

`ddmin(items, reproduces)` devuelve un subconjunto 1-minimal de `items` (en el orden original) para el que
`reproduces` sigue siendo verdadero: sacar cualquier elemento lo vuelve falso. Se asume que el predicado es
verdadero con la lista completa; cada subconjunto se evalúa a lo sumo una vez.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import TypeVar

T = TypeVar("T")


def _split(idx: list[int], n: int) -> list[list[int]]:
    size, rest = divmod(len(idx), n)
    out, start = [], 0
    for i in range(n):
        end = start + size + (1 if i < rest else 0)
        if end > start:
            out.append(idx[start:end])
        start = end
    return out


def ddmin(items: Sequence[T], reproduces: Callable[[list[T]], bool], *, empty: bool | None = None) -> list[T]:
    """Subconjunto 1-minimal. `empty` es el resultado ya conocido del predicado con la lista vacía, si lo hay."""
    cache: dict[tuple[int, ...], bool] = {}
    if empty is not None:
        cache[()] = empty

    def test(subset: list[int]) -> bool:
        key = tuple(subset)
        if key not in cache:
            cache[key] = reproduces([items[i] for i in subset])
        return cache[key]

    current = list(range(len(items)))
    if not current or test([]):
        return []
    n = 2
    while len(current) >= 2:
        chunks = _split(current, n)
        reduced = False
        for chunk in chunks:
            if test(chunk):
                current, n, reduced = chunk, 2, True
                break
        if not reduced and len(chunks) > 2:
            for chunk in chunks:
                drop = set(chunk)
                complement = [i for i in current if i not in drop]
                if test(complement):
                    current, n, reduced = complement, max(n - 1, 2), True
                    break
        if not reduced:
            if n >= len(current):
                break
            n = min(len(current), 2 * n)
    return [items[i] for i in current]
