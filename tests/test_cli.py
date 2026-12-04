import json
import sys
from pathlib import Path

from nbaudit.cli import main

NB = Path(__file__).resolve().parent.parent / "examples" / "notebooks"


def test_exit_codes_and_json(capsys):
    py = ["--python", sys.executable]
    assert main(["check", *py, str(NB / "limpio_01_lineal.ipynb")]) == 0
    capsys.readouterr()
    assert main(["check", *py, "--json", str(NB / "07_funcion_despues.ipynb")]) == 1
    doc = json.loads(capsys.readouterr().out)
    assert doc["findings"][0]["kind"] == "falla-en-orden"
    assert doc["findings"][0]["working_order"] == [1, 3, 2]


def test_errors(capsys, tmp_path):
    assert main(["check", str(tmp_path / "no.ipynb")]) == 2
    assert main(["check", "--python", sys.executable, "--max-runs", "1", str(NB / "01_usa_antes.ipynb")]) == 2
    assert "máximo" in capsys.readouterr().err
    assert main([]) == 2
    assert main(["--help"]) == 0


def test_unguided_still_finds(capsys):
    assert (
        main(["check", "--python", sys.executable, "--sin-guia", str(NB / "04_parametro_cambiado.ipynb")])
        == 1
    )
    assert "SALIDA-RANCIA" in capsys.readouterr().out
