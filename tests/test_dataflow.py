from nbaudit.domain.dataflow import analyze, strip_magics


def test_assign_and_uses_in_order():
    f = analyze("a = b + 1\nc = a * d\n")
    assert f.uses == ("b", "d") and f.defs == {"a", "c"}
    assert not f.self_dependent


def test_builtins_and_imports():
    f = analyze("import os.path\nfrom math import sqrt as raiz\nprint(len(os.sep), raiz(4))")
    assert f.uses == () and f.defs == {"os", "raiz"}


def test_augassign_and_mutators_are_self_dependent():
    f = analyze("saldo += 1")
    assert f.uses == ("saldo",) and "saldo" in f.self_dependent
    g = analyze("filas.append(1)\ncfg['x'] = 2\nobj.attr = 3\nd.update(a=1)")
    assert set(g.uses) == {"filas", "cfg", "obj", "d"}
    assert g.mutates == {"filas", "cfg", "obj", "d"}
    local = analyze("xs = []\nxs.append(1)\nn = 0\nn += 1")
    assert local.uses == () and not local.self_dependent


def test_del_kills():
    f = analyze("total = sum(tmp)\ndel tmp")
    assert f.uses == ("tmp",) and f.kills == {"tmp"} and "tmp" not in f.defs


def test_functions_defer_free_names_and_bind_params():
    f = analyze("def g(x, *a, k=default, **kw):\n    y = x + umbral\n    return y + len(a)\n")
    assert f.uses == ("default", "umbral") and f.defs == {"g"}
    same_cell = analyze("def g():\n    return limite\nlimite = 3")
    assert same_cell.uses == ()
    gl = analyze("def inc():\n    global contador\n    contador += 1")
    assert "contador" in gl.uses


def test_comprehensions_and_lambdas_do_not_leak():
    f = analyze("ys = [x * k for x in datos if x]\nz = {a: b for a, b in pares}\nh = lambda t: t + base")
    assert set(f.uses) == {"k", "datos", "pares", "base"}
    assert f.defs == {"ys", "z", "h"}


def test_compound_statements():
    src = """
for i in rango:
    acc = i
with abrir() as fh:
    linea = fh
try:
    v = riesgo()
except ValueError as e:
    msg = e
if (n := cuenta) > 0:
    pass
match valor:
    case {"k": kk, **resto}:
        pass
class K(Base):
    attr = factor
"""
    f = analyze(src)
    assert set(f.uses) == {"rango", "abrir", "riesgo", "cuenta", "valor", "Base", "factor"}
    assert {"i", "acc", "fh", "linea", "v", "e", "msg", "n", "kk", "resto", "K"} <= f.defs


def test_magics_and_syntax_errors():
    assert strip_magics("%time x = 1\n!ls\n%%bash\nx = 2") == "x = 1\n\n\nx = 2"
    assert analyze("%matplotlib inline\nimport math").defs == {"math"}
    bad = analyze("def (:")
    assert bad.error and bad.error.startswith("SyntaxError")
