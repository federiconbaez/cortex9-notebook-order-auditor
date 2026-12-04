.PHONY: all lint test demo
all: lint test demo

lint:
	ruff check .
	ruff format --check .
	mypy
	scripts/check-hexagonal.sh

# La aceptación (12 defectuosos, 8 limpios, notebook largo) corre también en make demo, con la tabla.
test:
	python -m pytest -q

demo:
	scripts/demo.sh
