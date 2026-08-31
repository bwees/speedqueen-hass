.PHONY: install lint format test

install:
	python3 -m venv .venv
	.venv/bin/pip install -r requirements-dev.txt

lint:
	.venv/bin/ruff check .
	.venv/bin/ruff format --check .

format:
	.venv/bin/ruff format .
	.venv/bin/ruff check --fix .

test:
	.venv/bin/python -m pytest
