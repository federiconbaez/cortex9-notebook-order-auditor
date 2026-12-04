#!/usr/bin/env bash
# Demo de aceptación: nbaudit sobre los 20 notebooks de ejemplo (sale 1: hay defectuosos) y tabla de aceptación.
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$root"
echo "== nbaudit sobre un notebook limpio (sale 0)"
nbaudit check --python python examples/notebooks/limpio_01_lineal.ipynb
echo "== nbaudit sobre los defectuosos (sale 1)"
set +e; nbaudit check --python python examples/notebooks/0*.ipynb examples/notebooks/1*.ipynb; rc=$?; set -e
[ "$rc" -eq 1 ] || { echo "se esperaba código 1 y salió $rc"; exit 1; }
echo "== aceptación"
python -m pytest -q -s tests/test_acceptance.py | grep -oE '(NB|RESULTADO|LARGO) .*|[0-9]+ (passed|failed).*'
