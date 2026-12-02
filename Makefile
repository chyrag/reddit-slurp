.PHONY: all setup run test clean install

all: setup

setup:
	uv sync

run:
	uv run slurp $(ARGS)

install:
	uv tool install --reinstall .

test:
	uv run python -m pytest

clean:
	rm -rf .pytest_cache dist build *.egg-info
	find . -name __pycache__ -not -path './.venv/*' -exec rm -rf {} +
