from nbaudit.domain import plan
from nbaudit.domain.dataflow import analyze


def flows(*srcs):
    return [analyze(s) for s in srcs]


def test_error_candidates_guided_first_then_recorded_then_blind():
    fl = flows("v = [1]", "t = sum(v) * f", "f = 2", "otra = 1")
    cands = plan.for_error(fl, (0,), 1, "NameError: name 'f' is not defined", [0, 2, 1])
    assert cands[0].order == (0, 2, 1) and "`f`" in cands[0].why and cands[0].cell == 2
    orders = [c.order for c in cands]
    assert len(orders) == len(set(orders)), "sin duplicados"
    assert (0, 3, 1) in orders and (1,) in orders and (0, 0, 1) in orders and (0, 1, 1) in orders
    assert cands[0].explain(lambda i: i + 10) == "`f` se define en la celda 12"


def test_error_candidates_for_kill_and_unguided():
    fl = flows("tmp = 1", "s = tmp\ndel tmp", "print(tmp)")
    guided = plan.for_error(fl, (0, 1), 2, "NameError: name 'tmp' is not defined", None)
    assert guided[0].order == (0, 2) and "borra" in guided[0].why
    blind = plan.for_error(fl, (0, 1), 2, "NameError: name 'tmp' is not defined", [0, 2, 1], guided=False)
    assert blind[0].order == (0, 2) and "registrado" in blind[0].why


def test_mismatch_inserts_before_the_reader():
    fl = flows("p = 100\nt = 0.1", "fin = p * (1 + t)", "print(fin)", "t = 0.2")
    cands = plan.for_mismatch(fl, (0, 1), 2, None)
    assert cands[0].order == (0, 3, 1, 2), "antes de la celda que lee `t`, no antes del print"
    assert plan.relevant(fl, (0, 1), 2) == {"fin", "p", "t"}


def test_mismatch_duplicates_accumulators():
    fl = flows("xs = []", "xs.append(1)", "len(xs)")
    cands = plan.for_mismatch(fl, (0, 1), 2, None)
    assert cands[0].order == (0, 1, 1, 2) and "acumula" in cands[0].why
    own = plan.for_mismatch(flows("n = 0", "n += 1\nn"), (0,), 1, None)
    assert own[0].order == (0, 1, 1)


def test_unprovided_respects_kills():
    fl = flows("a = 1", "del a", "b = a")
    assert plan.unprovided(fl, (0, 1), 2) == ["a"]
    assert plan.unprovided(fl, (0,), 2) == []
