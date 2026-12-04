import json
import sys

import pytest

from nbaudit.adapters.ipynb import IpynbSource, NotebookError, write_notebook
from nbaudit.adapters.kernel import KernelError, SubprocessKernel
from nbaudit.adapters.report import JsonReport, TextReport
from nbaudit.domain.model import Finding, Kind


@pytest.fixture
def kernel():
    return SubprocessKernel(sys.executable, timeout=10)


def test_ipynb_roundtrip_numbers_and_outputs(tmp_path):
    p = tmp_path / "n.ipynb"
    write_notebook(str(p), [
        {"markdown": True, "source": "# t"},
        {"source": "x = 1\nprint(x)", "execution_count": 2, "output": "1\n", "result": "'r'"},
        {"source": "y = 2"},
    ])  # fmt: skip
    nb = IpynbSource().load(str(p))
    assert [c.number for c in nb.cells] == [2, 3]
    assert nb.cells[0].saved_output == "1\n'r'\n" and nb.cells[0].execution_count == 2
    assert nb.cells[1].saved_output is None and nb.cells[1].source == "y = 2"


def test_ipynb_string_sources_and_stderr_ignored(tmp_path):
    p = tmp_path / "s.ipynb"
    cell = {"cell_type": "code", "execution_count": 1, "source": "a = 1", "metadata": {},
            "outputs": [{"output_type": "stream", "name": "stderr", "text": "aviso"}]}  # fmt: skip
    p.write_text(json.dumps({"cells": [cell], "nbformat": 4}))
    assert IpynbSource().load(str(p)).cells[0].saved_output == ""
    (tmp_path / "x.ipynb").write_text("{}")
    with pytest.raises(NotebookError):
        IpynbSource().load(str(tmp_path / "x.ipynb"))
    with pytest.raises(NotebookError):
        IpynbSource().load(str(tmp_path / "no.ipynb"))


def test_kernel_semantics(kernel):
    src = ["x = 3\nx * 2", "print('hola')\nNone", "%time y = 1\ny", "1 / 0", "print('nunca')"]
    ex = kernel.run(src, [0, 1, 2, 3, 4])
    assert [r.output for r in ex.results[:3]] == ["6\n", "hola\n", "1\n"]
    assert ex.results[3].error_type == "ZeroDivisionError" and len(ex.results) == 4
    assert ex.last() is None and ex.first_error() == 3


def test_kernel_is_hermetic(kernel):
    write = ['open("f.txt", "w").write("x")', 'import os\nos.path.exists("f.txt")']
    assert kernel.run(write, [0, 1]).results[1].output == "True\n"
    assert kernel.run(write, [1]).results[0].output == "False\n", "cada ejecución en un directorio nuevo"
    h = ['hash("abc")']
    assert kernel.run(h, [0]).results[0].output == kernel.run(h, [0]).results[0].output


def test_kernel_data_dir(tmp_path):
    (tmp_path / "datos.csv").write_text("1,2\n")
    k = SubprocessKernel(sys.executable, data_dir=str(tmp_path))
    assert k.run(['open("datos.csv").read()'], [0]).results[0].output == "'1,2\\n'\n"


def test_kernel_timeout_crash_and_missing_python():
    k = SubprocessKernel(sys.executable, timeout=1)
    ex = k.run(["print('a')", "while True:\n    pass"], [0, 1])
    assert ex.results[0].output == "a\n" and ex.results[1].error_type == "Timeout"
    crash = k.run(["import os\nos._exit(3)"], [0])
    assert crash.results[0].error_type == "Crash"
    with pytest.raises(KernelError):
        SubprocessKernel("/no/existe/python").run(["1"], [0])


def test_reports(tmp_path):
    p = tmp_path / "n.ipynb"
    write_notebook(str(p), [{"markdown": True, "source": "#"}, {"source": "a = b"}, {"source": "b = 1"}])
    nb = IpynbSource().load(str(p))
    f = Finding(Kind.ORDER, 0, "NameError: x", [0], [1, 0], 3, True, ["`b` se define en la celda 3"])
    text = TextReport().write(nb, [f], 5)
    assert "1 problema (5 ejecuciones)" in text and "celdas 3 → 2" in text and "FALLA-EN-ORDEN" in text
    doc = json.loads(JsonReport().write(nb, [f], 5))
    assert doc["findings"][0]["working_order"] == [3, 2] and doc["findings"][0]["cell"] == 2
    f.confirmed = False
    assert "sin confirmar" in TextReport().write(nb, [f], 5)
    assert "sin problemas de orden" in TextReport().write(nb, [], 2)
