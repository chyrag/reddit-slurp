.PHONY: all setup run test clean install dependabot

all: setup

setup:
	uv sync

run:
	uv run slurp $(ARGS)

install:
	uv tool install --reinstall .

test:
	uv run python -m pytest

# Local stand-in for Dependabot security alerts: audit locked deps with pip-audit
dependabot:
	uv export --frozen --format requirements-txt --no-emit-project > .audit-requirements.txt
	uvx pip-audit --disable-pip -r .audit-requirements.txt; \
		status=$$?; rm -f .audit-requirements.txt; exit $$status

clean:
	rm -rf .pytest_cache dist build *.egg-info
	find . -name __pycache__ -not -path './.venv/*' -exec rm -rf {} +
