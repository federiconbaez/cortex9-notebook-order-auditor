from nbaudit.domain.ddmin import ddmin
from nbaudit.domain.model import Cell, CellResult, Execution, Notebook, normalize


def test_recorded_order_only_when_out_of_order():
    nb = Notebook("n", (Cell(1, "a", 1), Cell(2, "b", 3), Cell(3, "c", 2), Cell(4, "d", None)))
    assert nb.recorded_order() == [0, 2, 1]
    assert Notebook("n", (Cell(1, "a", 1), Cell(2, "b", 2))).recorded_order() is None


def test_execution_helpers():
    ok, bad = CellResult("x\n"), CellResult("", "NameError: name 'a' is not defined")
    assert bad.error_type == "NameError" and not bad.ok and ok.error_type is None
    full = Execution((0, 1), (ok, bad))
    assert full.last() is bad and full.first_error() == 1
    cut = Execution((0, 1, 2), (ok, bad))
    assert cut.last() is None


def test_normalize_and_head():
    assert normalize("<object at 0x7f3a>  \n\n") == "<object at 0x…>"
    assert Cell(1, "\n  # título\nx = 1").head == "# título"


def test_ddmin_finds_pair():
    assert ddmin(list(range(8)), lambda s: 2 in s and 5 in s) == [2, 5]
    assert ddmin([1, 2], lambda s: True) == []
