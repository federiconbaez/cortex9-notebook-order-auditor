"""Dataflow entre celdas sobre el AST: qué nombres lee cada celda antes de definirlos, cuáles define, borra o
modifica en el lugar. Es una aproximación de alcances de Python suficiente para proponer órdenes candidatos;
la re-ejecución decide."""

from __future__ import annotations

import ast
import builtins
from dataclasses import dataclass

MUTATORS = frozenset(
    {"append", "extend", "insert", "update", "pop", "popitem", "remove", "clear", "setdefault", "add",
     "discard", "sort", "reverse", "__setitem__"}
)  # fmt: skip
BUILTINS = frozenset(dir(builtins)) | {"__name__", "__file__", "display", "get_ipython", "In", "Out", "_"}
_SCOPES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef, ast.ListComp, ast.SetComp,
           ast.DictComp, ast.GeneratorExp)  # fmt: skip


@dataclass(frozen=True)
class Flow:
    uses: tuple[str, ...]
    defs: frozenset[str]
    kills: frozenset[str]
    mutates: frozenset[str]
    error: str | None = None

    @property
    def writes(self) -> frozenset[str]:
        return self.defs | self.mutates

    @property
    def self_dependent(self) -> frozenset[str]:
        """Nombres que la celda lee de antes y a la vez cambia: correrla dos veces da otro estado."""
        return frozenset(self.uses) & self.writes


def strip_magics(source: str) -> str:
    """Saca las líneas mágicas de IPython (%, %%, !, ?) que no son Python. `%time x` y `%timeit x` dejan `x`."""
    keep = []
    for line in source.splitlines():
        s = line.lstrip()
        for magic in ("%time ", "%timeit "):
            if s.startswith(magic):
                s = s[len(magic) :].lstrip()
                line = line[: len(line) - len(line.lstrip())] + s
                break
        keep.append("" if s.startswith(("%", "!", "?")) else line)
    return "\n".join(keep)


def _root(node: ast.expr) -> str | None:
    while isinstance(node, ast.Attribute | ast.Subscript | ast.Call):
        node = node.func if isinstance(node, ast.Call) else node.value
    return node.id if isinstance(node, ast.Name) else None


def _scope_free(node: ast.AST) -> set[str]:
    """Nombres libres de un alcance anidado: leídos adentro y no ligados adentro (aproximado)."""
    bound: set[str] = set()
    loads: set[str] = set()
    if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda):
        a = node.args
        for arg in [*a.posonlyargs, *a.args, *a.kwonlyargs, a.vararg, a.kwarg]:
            if arg is not None:
                bound.add(arg.arg)
    body: list[ast.AST] = []
    if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
        body = list(node.body)
    elif isinstance(node, ast.Lambda):
        body = [node.body]
    elif isinstance(node, ast.DictComp):
        body = [node.key, node.value, *node.generators[1:]]
        body += [g.target for g in node.generators[:1]] + list(node.generators[0].ifs)
    elif isinstance(node, ast.ListComp | ast.SetComp | ast.GeneratorExp):
        body = [node.elt, *node.generators[1:]]
        body += [g.target for g in node.generators[:1]] + list(node.generators[0].ifs)
    declared_global: set[str] = set()
    for b in body:
        for sub in ast.walk(b):
            if isinstance(sub, ast.Name):
                (bound if isinstance(sub.ctx, ast.Store | ast.Del) else loads).add(sub.id)
            elif isinstance(sub, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
                bound.add(sub.name)
            elif isinstance(sub, ast.Import | ast.ImportFrom):
                bound.update((a.asname or a.name).split(".")[0] for a in sub.names)
            elif isinstance(sub, ast.ExceptHandler) and sub.name:
                bound.add(sub.name)
            elif isinstance(sub, ast.arg):
                bound.add(sub.arg)
            elif isinstance(sub, ast.Global):
                declared_global.update(sub.names)
            elif isinstance(sub, ast.comprehension):
                for t in ast.walk(sub.target):
                    if isinstance(t, ast.Name):
                        bound.add(t.id)
    free = (loads - bound) | declared_global
    if isinstance(node, ast.ListComp | ast.SetComp | ast.GeneratorExp | ast.DictComp):
        free |= _loads(node.generators[0].iter)
    return free


def _loads(node: ast.AST) -> set[str]:
    """Nombres leídos al evaluar `node` ahora, incluidos los libres de alcances anidados."""
    out: set[str] = set()
    stack = [node]
    while stack:
        n = stack.pop()
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load):
            out.add(n.id)
        elif isinstance(n, _SCOPES):
            if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
                stack.extend(n.decorator_list)
            if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda):
                stack.extend(d for d in [*n.args.defaults, *n.args.kw_defaults] if d is not None)
            if isinstance(n, ast.ClassDef):
                stack.extend(n.bases)
            out |= _scope_free(n)
        else:
            stack.extend(ast.iter_child_nodes(n))
    return out


class _Walker:
    def __init__(self) -> None:
        self.bound: set[str] = set()
        self.uses: list[str] = []
        self.deferred: list[str] = []
        self.defs: set[str] = set()
        self.kills: set[str] = set()
        self.mutates: set[str] = set()

    def use(self, names: set[str] | list[str]) -> None:
        for n in sorted(names):
            if n not in self.bound and n not in BUILTINS and n not in self.uses:
                self.uses.append(n)

    def bind(self, name: str) -> None:
        self.bound.add(name)
        self.defs.add(name)
        self.kills.discard(name)

    def store(self, target: ast.AST) -> None:
        if isinstance(target, ast.Name):
            self.bind(target.id)
        elif isinstance(target, ast.Tuple | ast.List):
            for t in target.elts:
                self.store(t)
        elif isinstance(target, ast.Starred):
            self.store(target.value)
        elif isinstance(target, ast.Attribute | ast.Subscript):
            self.use(_loads(target))
            root = _root(target)
            if root:
                self.mutates.add(root)

    def mutations_in(self, node: ast.AST) -> None:
        stack = [node]
        while stack:
            n = stack.pop()
            if isinstance(n, _SCOPES):
                continue
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in MUTATORS:
                root = _root(n.func.value)
                if root:
                    self.mutates.add(root)
            if isinstance(n, ast.NamedExpr):
                self.bind(n.target.id)
            stack.extend(ast.iter_child_nodes(n))

    def expr(self, node: ast.AST | None) -> None:
        if node is not None:
            self.use(_loads(node))
            self.mutations_in(node)

    def block(self, stmts: list[ast.stmt]) -> None:
        for s in stmts:
            self.stmt(s)

    def stmt(self, s: ast.stmt) -> None:
        if isinstance(s, ast.FunctionDef | ast.AsyncFunctionDef):
            for d in [*s.decorator_list, *s.args.defaults, *s.args.kw_defaults]:
                self.expr(d)
            self.deferred.extend(sorted(_scope_free(s)))
            self.bind(s.name)
        elif isinstance(s, ast.ClassDef):
            for d in [*s.decorator_list, *s.bases]:
                self.expr(d)
            self.use(_scope_free(s))
            self.bind(s.name)
        elif isinstance(s, ast.Assign):
            self.expr(s.value)
            for t in s.targets:
                self.store(t)
        elif isinstance(s, ast.AnnAssign):
            self.expr(s.value)
            if s.value is not None:
                self.store(s.target)
        elif isinstance(s, ast.AugAssign):
            self.expr(s.value)
            if isinstance(s.target, ast.Name):
                self.use([s.target.id])
                if s.target.id in self.bound:
                    self.bind(s.target.id)
                else:
                    self.mutates.add(s.target.id)
                    self.defs.add(s.target.id)
            else:
                self.store(s.target)
        elif isinstance(s, ast.For | ast.AsyncFor):
            self.expr(s.iter)
            self.store(s.target)
            self.block(s.body)
            self.block(s.orelse)
        elif isinstance(s, ast.While | ast.If):
            self.expr(s.test)
            self.block(s.body)
            self.block(s.orelse)
        elif isinstance(s, ast.With | ast.AsyncWith):
            for item in s.items:
                self.expr(item.context_expr)
                if item.optional_vars is not None:
                    self.store(item.optional_vars)
            self.block(s.body)
        elif isinstance(s, ast.Try | ast.TryStar):
            self.block(s.body)
            for h in s.handlers:
                self.expr(h.type)
                if h.name:
                    self.bind(h.name)
                self.block(h.body)
            self.block(s.orelse)
            self.block(s.finalbody)
        elif isinstance(s, ast.Import):
            for a in s.names:
                self.bind(a.asname or a.name.split(".")[0])
        elif isinstance(s, ast.ImportFrom):
            for a in s.names:
                if a.name != "*":
                    self.bind(a.asname or a.name)
        elif isinstance(s, ast.Delete):
            for t in s.targets:
                if isinstance(t, ast.Name):
                    self.use([t.id])
                    self.bound.discard(t.id)
                    self.defs.discard(t.id)
                    self.kills.add(t.id)
                else:
                    self.store(t)
        elif isinstance(s, ast.Match):
            self.expr(s.subject)
            for case in s.cases:
                for p in ast.walk(case.pattern):
                    name = getattr(p, "name", None) or getattr(p, "rest", None)
                    if isinstance(name, str):
                        self.bind(name)
                self.expr(case.guard)
                self.block(case.body)
        elif isinstance(s, ast.Global | ast.Nonlocal | ast.Pass | ast.Break | ast.Continue):
            return
        else:
            self.expr(s)


def analyze(source: str) -> Flow:
    try:
        tree = ast.parse(strip_magics(source))
    except SyntaxError as e:
        return Flow((), frozenset(), frozenset(), frozenset(), error=f"SyntaxError: {e.msg}")
    w = _Walker()
    w.block(tree.body)
    w.use([n for n in w.deferred if n not in w.bound])
    return Flow(tuple(w.uses), frozenset(w.defs), frozenset(w.kills), frozenset(w.mutates))
