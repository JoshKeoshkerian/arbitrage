.PHONY: install lint typecheck test scan run-demo format

install:
	uv sync --dev
	uv run pre-commit install

lint:
	uv run ruff check src tests

typecheck:
	uv run mypy src

test:
	uv run pytest

scan:
	uv run arb scan

run-demo:
	uv run arb init-db
	uv run arb demo-seed
	uv run arb scan --use-demo-data --paper-trade

format:
	uv run ruff check --select I --fix src tests
