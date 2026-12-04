"""Criterio de aceptación: 12 de 12 notebooks defectuosos detectados, cada uno con su orden reproductor, y 0
hallazgos en los 8 limpios. Los órdenes se verifican aparte, re-ejecutándolos con el kernel."""

import subprocess
import sys
from pathlib import Path

from nbaudit.adapters.ipynb import IpynbSource
from nbaudit.adapters.kernel import SubprocessKernel
from nbaudit.app import Options, audit
from nbaudit.domain.model import Kind, normalize

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "examples"))
from build import SPECS  # noqa: E402


def _verify(nb, kernel, f):
    sources = [c.source for c in nb.cells]
    bad = kernel.run(sources, f.failing).last()
    if f.kind in (Kind.ORDER, Kind.HIDDEN):
        assert bad is not None and not bad.ok
        if f.working is not None:
            good = kernel.run(sources, f.working).last()
            assert good is not None and good.ok
    else:
        saved = normalize(nb.cells[f.cell].saved_output or "")
        assert bad is not None and normalize(bad.output) != saved
        good = kernel.run(sources, f.working).last()
        assert good is not None and normalize(good.output) == saved


def test_twelve_of_twelve_and_no_false_positives():
    kernel = SubprocessKernel(sys.executable, timeout=20)
    hits = clean = 0
    total = {True: 0, False: 0}
    for name, spec in SPECS.items():
        nb = IpynbSource().load(str(ROOT / "examples" / "notebooks" / f"{name}.ipynb"))
        runs = {}
        for guided in (True, False):
            findings, runs[guided] = audit(nb, kernel, Options(guided=guided))
            total[guided] += runs[guided]
        findings, _ = audit(nb, kernel)
        if spec["expect"] is None:
            assert findings == [], f"{name}: falso positivo {findings}"
            clean += 1
            continue
        (f,) = findings
        kind, number = spec["expect"]
        assert (f.kind.value, nb.cells[f.cell].number) == (kind, number), name
        assert f.confirmed
        _verify(nb, kernel, f)
        hits += 1
        order = " → ".join(str(nb.cells[i].number) for i in (f.working or f.failing))
        print(f"NB {name:<24} {f.kind.value:<15} celda {number}  orden {order:<14} "
              f"{runs[True]:2d} ejecuciones (sin guía {runs[False]:2d})")  # fmt: skip
    print(f"RESULTADO defectuosos detectados {hits} de 12, falsos positivos 0 de {clean} limpios, "
          f"ejecuciones con guía {total[True]} y sin guía {total[False]}")  # fmt: skip
    assert hits == 12 and clean == 8


def test_example_notebooks_are_up_to_date():
    p = subprocess.run(
        [sys.executable, str(ROOT / "examples" / "build.py"), "--check"], capture_output=True, text=True
    )
    assert p.returncode == 0, p.stdout + p.stderr


def _long_notebook(tmp_path, n=60):
    """Notebook de n celdas: la celda 6 usa `umbral`, que se define recién en la anteúltima (como la corrió el
    autor); el resto son celdas de relleno independientes."""
    from nbaudit.adapters.ipynb import write_notebook

    cells = [{"source": f"relleno_{i} = {i}", "execution_count": i + 1} for i in range(n)]
    cells[5] = {"source": "print(relleno_0 > umbral)", "execution_count": n + 1, "output": "False\n"}
    cells[n - 2] = {"source": "umbral = 3", "execution_count": 6}
    path = tmp_path / "largo.ipynb"
    write_notebook(str(path), cells)
    return IpynbSource().load(str(path))


def test_dataflow_guidance_on_a_long_notebook(tmp_path):
    kernel = SubprocessKernel(sys.executable, timeout=20)
    nb = _long_notebook(tmp_path)
    runs = {}
    for guided in (True, False):
        (f,), runs[guided] = audit(nb, kernel, Options(guided=guided, max_runs=400))
        assert f.kind is Kind.ORDER and f.working == [0, 58, 5]
    nb_unrecorded = nb.__class__(
        nb.name, tuple(c.__class__(c.number, c.source, None, None) for c in nb.cells)
    )
    (f,), blind_no_counts = audit(nb_unrecorded, kernel, Options(guided=False, max_runs=400))
    (g,), guided_no_counts = audit(nb_unrecorded, kernel, Options(guided=True, max_runs=400))
    assert f.working == g.working == [0, 58, 5]
    print(f"LARGO 60 celdas: con guía {runs[True]} ejecuciones, sin guía {runs[False]}; sin contadores guardados: "
          f"con guía {guided_no_counts}, sin guía {blind_no_counts}")  # fmt: skip
    assert guided_no_counts < blind_no_counts
