#!/usr/bin/env bash
# Capas con import-linter (contratos en pyproject.toml) y, además, el dominio sin módulos de E/S.
set -euo pipefail
lint-imports
python3 - <<'PY'
import ast, pathlib, sys, tomllib
cfg = tomllib.loads(pathlib.Path("pyproject.toml").read_text())
pkg = cfg["tool"]["importlinter"]["root_package"]
io = {"os", "sys", "subprocess", "socket", "pathlib", "io", "shutil", "tempfile", "json", "pickle", "sqlite3",
      "urllib", "http", "requests", "pytest", "logging", "time", "random"}
bad = 0
for p in pathlib.Path("src", pkg, "domain").rglob("*.py"):
    for node in ast.walk(ast.parse(p.read_text(), str(p))):
        names = []
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names = [node.module]
        for n in names:
            if n.split(".")[0] in io:
                print(f"::error::{p}:{node.lineno} el dominio importa {n}")
                bad = 1
sys.exit(bad)
PY
echo "hexagonal OK"
