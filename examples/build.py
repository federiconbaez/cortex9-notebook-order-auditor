"""Genera los notebooks de ejemplo ejecutando el orden en que los corrió el "autor", como lo registraría Jupyter:
cada celda guarda el contador y la salida de su última ejecución; las celdas borradas se ejecutan y después se
sacan. Uso: python examples/build.py [--check]."""

from __future__ import annotations

import json
import re
import sys
import tempfile
from pathlib import Path
from typing import Any

from nbaudit.adapters.ipynb import write_notebook
from nbaudit.adapters.kernel import SubprocessKernel

HERE = Path(__file__).resolve().parent / "notebooks"
_ADDR = re.compile(r"0x[0-9a-f]+")

# Cada notebook: celdas (md = markdown, borrada = se ejecutó y se borró), orden del autor (índices de celdas)
# y lo esperado: tipo y número de celda en el notebook guardado (1-based), o None si está limpio.
SPECS: dict[str, dict[str, Any]] = {
    "01_usa_antes": {
        "cells": [{"md": "# Ventas con IVA"}, "ventas = [120, 80, 200]", "total = sum(ventas) * factor\ntotal",
                  "factor = 1.21"],
        "order": [1, 3, 2], "expect": ("falla-en-orden", 3),
    },
    "02_celda_borrada": {
        "cells": ["import statistics", {"borrada": "datos = [3, 1, 4, 1, 5]"}, "statistics.median(datos)"],
        "order": [0, 1, 2], "expect": ("estado-oculto", 2),
    },
    "03_import_tarde": {
        "cells": ["x = 2.0", "print(math.sqrt(x))", "import math"],
        "order": [0, 2, 1], "expect": ("falla-en-orden", 2),
    },
    "04_parametro_cambiado": {
        "cells": ["precio = 100\ntasa = 0.10", "final = precio * (1 + tasa)", 'print(f"final: {final:.2f}")',
                  "tasa = 0.21  # probar otra tasa"],
        "order": [0, 3, 1, 2], "expect": ("salida-rancia", 3),
    },
    "05_append_doble": {
        "cells": ["filas = []", 'filas.append({"id": len(filas) + 1})', "len(filas)"],
        "order": [0, 1, 1, 2], "expect": ("no-idempotente", 3),
    },
    "06_acumulador": {
        "cells": ["saldo = 1000", "saldo += 250  # depósito", 'print("saldo", saldo)'],
        "order": [0, 1, 1, 2], "expect": ("no-idempotente", 3),
    },
    "07_funcion_despues": {
        "cells": ["notas = [7, 9, 4]", "print(promedio(notas))", "def promedio(xs):\n    return sum(xs) / len(xs)"],
        "order": [0, 2, 1], "expect": ("falla-en-orden", 2),
    },
    "08_funcion_redefinida": {
        "cells": ["def descuento(p):\n    return p * 0.9", "print(descuento(200))",
                  "def descuento(p):\n    return p * 0.8"],
        "order": [0, 2, 1], "expect": ("salida-rancia", 2),
    },
    "09_dict_mutado": {
        "cells": ['config = {"moneda": "ARS", "decimales": 2}', 'print(round(3.14159, config["decimales"]))',
                  "config.update(decimales=4)"],
        "order": [0, 2, 1], "expect": ("salida-rancia", 2),
    },
    "10_borrada_con_del": {
        "cells": ["tmp = [1, 2, 3]", "resumen = sum(tmp)\ndel tmp", "print(len(tmp))"],
        "order": [0, 2, 1], "expect": ("falla-en-orden", 3),
    },
    "11_global_en_funcion": {
        "cells": ["def aprobado(nota):\n    return nota >= umbral", "print([aprobado(n) for n in (5, 7, 9)])",
                  "umbral = 6"],
        "order": [0, 2, 1], "expect": ("falla-en-orden", 2),
    },
    "12_archivo_despues": {
        "cells": ["import json", 'with open("resultados.json") as f:\n    res = json.load(f)\nres["ok"]',
                  'with open("resultados.json", "w") as f:\n    json.dump({"ok": True}, f)'],
        "order": [0, 2, 1], "expect": ("falla-en-orden", 2),
    },
    "limpio_01_lineal": {
        "cells": [{"md": "# Informe"}, "import statistics\nmedidas = [12.5, 13.1, 11.8]",
                  "media = statistics.mean(medidas)", 'print(f"media {media:.2f}")', "max(medidas) - min(medidas)"],
        "order": [1, 2, 3, 4], "expect": None,
    },
    "limpio_02_funciones": {
        "cells": ["def norma(v):\n    total = 0\n    for x in v:\n        total += x * x\n    return total ** 0.5",
                  "pares = [(x, x * x) for x in range(4)]\nx = 10\ncuadrados = {k: v for k, v in pares}",
                  "f = lambda y, z=x: norma([y, z])\nprint(round(f(3), 3), cuadrados[3])"],
        "order": [0, 1, 2], "expect": None,
    },
    "limpio_03_acumulador_una_vez": {
        "cells": ["saldo = 1000", "saldo += 250", 'print("saldo", saldo)'],
        "order": [0, 1, 2], "expect": None,
    },
    "limpio_04_aleatorio": {
        "cells": ["import random\nprint(random.random())", "valores = sorted([3, 1, 2])\nvalores"],
        "order": [0, 1], "expect": None,
    },
    "limpio_05_redefinicion_en_orden": {
        "cells": ["def tasa():\n    return 0.1", "print(tasa())", "def tasa():\n    return 0.2", "print(tasa())"],
        "order": [0, 1, 2, 3], "expect": None,
    },
    "limpio_06_archivo_en_orden": {
        "cells": ['with open("x.txt", "w") as f:\n    f.write("hola")', 'open("x.txt").read()'],
        "order": [0, 1], "expect": None,
    },
    "limpio_07_clases_y_excepciones": {
        "cells": ["class Cuenta:\n    tope = 500\n    def __init__(self):\n        self.saldo = 0\n"
                  "    def depositar(self, m):\n        if m > Cuenta.tope:\n            raise ValueError('tope')\n"
                  "        self.saldo += m",
                  "c = Cuenta()\ntry:\n    c.depositar(900)\nexcept ValueError as e:\n    error = str(e)\n"
                  "c.depositar(100)\nprint(c.saldo, error)",
                  "print(object())"],
        "order": [0, 1, 2], "expect": None,
    },
    "limpio_08_magias_y_sin_ejecutar": {
        "cells": [{"md": "Celda lenta sin ejecutar al final."}, "%matplotlib inline\nimport math",
                  "!echo listo\nr = math.pi * 2 ** 2\nr", "resultado_lento = sum(range(10))"],
        "order": [1, 2], "expect": None,
    },
}  # fmt: skip


def build(name: str, spec: dict[str, Any], out_dir: Path, kernel: SubprocessKernel) -> None:
    raw = spec["cells"]
    sources = [c if isinstance(c, str) else c.get("borrada", c.get("md", "")) for c in raw]
    ex = kernel.run(sources, spec["order"])
    if len(ex.results) != len(spec["order"]) or not all(r.ok for r in ex.results):
        raise SystemExit(f"{name}: el orden del autor no corre: {ex.results}")
    last: dict[int, tuple[int, str]] = {}
    for step, (i, r) in enumerate(zip(spec["order"], ex.results, strict=True), start=1):
        last[i] = (step, r.output)
    cells = []
    for i, c in enumerate(raw):
        if isinstance(c, dict) and "borrada" in c:
            continue
        if isinstance(c, dict):
            cells.append({"markdown": True, "source": c["md"]})
            continue
        count, output = last.get(i, (None, ""))
        cells.append({"source": c, "execution_count": count, "output": output})
    write_notebook(str(out_dir / f"{name}.ipynb"), cells)


def main(argv: list[str]) -> int:
    kernel = SubprocessKernel(sys.executable)
    if "--check" not in argv:
        for name, spec in SPECS.items():
            build(name, spec, HERE, kernel)
        return 0
    with tempfile.TemporaryDirectory() as tmp:
        bad = 0
        for name, spec in SPECS.items():
            build(name, spec, Path(tmp), kernel)
            a, b = (json.loads(_ADDR.sub("0x", (d / f"{name}.ipynb").read_text())) for d in (Path(tmp), HERE))
            if "aleatorio" in name:
                for nb in (a, b):
                    for c in nb["cells"]:
                        c["outputs"] = []
            if a != b:
                print(f"desactualizado: {name}")
                bad = 1
        return bad


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
