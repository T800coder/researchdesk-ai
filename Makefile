# Run these from the repository root on the Mac, inside the project venv.
PY ?= .venv/bin/python

.PHONY: setup test lint typecheck probe

setup:
	/opt/homebrew/bin/python3 -m venv .venv
	$(PY) -m pip install --upgrade pip
	$(PY) -m pip install -e ".[data,llm,dev]"
	$(PY) -m pip freeze --exclude-editable > requirements-lock.txt

test:
	$(PY) -m pytest -m "not live"

lint:
	$(PY) -m ruff check src tests

typecheck:
	$(PY) -m mypy src

probe:
	$(PY) -m researchdesk.probe
