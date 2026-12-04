import pytest

from nbaudit.app import BudgetExceeded, Options, audit
from nbaudit.domain.model import Cell, Kind, Notebook
from tests.fakes import FakeKernel


def nb(*cells):
    return Notebook("t", tuple(Cell(i + 1, s, c, o) for i, (s, c, o) in enumerate(cells)))


def test_clean_notebook_costs_two_runs():
    k = FakeKernel()
    findings, runs = audit(nb(("a = 1", 1, ""), ("a + 1", 2, "2\n")), k)
    assert findings == [] and runs == 2 == k.calls
    assert audit(Notebook("v", ()), k) == ([], 0)


def test_order_failure_minimal_orders():
    k = FakeKernel()
    note = nb(("x = 1", 1, ""), ("ruido = 5", 2, ""), ("print(x + y)", 4, "3\n"), ("y = 2", 3, ""))
    (f,), runs = audit(note, k)
    assert f.kind is Kind.ORDER and f.cell == 2 and f.confirmed
    assert f.failing == [2], "la celda sola ya falla"
    assert f.working == [0, 3, 2], "ruido no hace falta"
    assert f.why == ["`y` se define en la celda 4"]
    assert runs == k.calls and f.runs == runs - 1


def test_hidden_state():
    (f,), _ = audit(nb(("print(fantasma)", 1, "1\n")), FakeKernel())
    assert f.kind is Kind.HIDDEN and f.working is None


def test_unreproducible_and_nondeterministic():
    (f,), _ = audit(nb(("x = 1", 1, ""), ("x", 2, "99\n")), FakeKernel())
    assert f.kind is Kind.UNREPRODUCIBLE and f.working is None
    findings, _ = audit(
        nb(
            ("LLAMADA", 1, "999\n"),
        ),
        FakeKernel(),
    )
    assert findings == [], "una salida que cambia entre dos ejecuciones nuevas no se compara"


def test_unconfirmed_when_kernel_is_unstable():
    note = nb(("x = 1", 1, ""), ("print(x + y)", 3, "3\n"), ("y = 2", 2, ""))
    (f,), _ = audit(note, FakeKernel(flaky=True))
    assert not f.confirmed


def test_budget():
    with pytest.raises(BudgetExceeded):
        audit(nb(("print(z)", 1, "1\n"), ("w = 1", 2, "")), FakeKernel(), Options(max_runs=3))
