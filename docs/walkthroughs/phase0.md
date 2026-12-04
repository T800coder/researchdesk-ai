# Phase 0 walkthrough: what was built and why

Phase 0 answers one question before any real code is written: can every part of the design actually run on this laptop? Everything in this phase is setup and measurement. No valuation logic exists yet.

## Files added

| File | What it does | Read this to learn |
|---|---|---|
| `DESIGN.md` | The specification. Code is written only against it | The whole system |
| `pyproject.toml` | Declares the package `researchdesk`, its dependencies in groups (`data`, `llm`, `dev`), and settings for pytest, ruff and mypy | How a modern Python project is packaged |
| `requirements-lock.txt` | Exact versions installed on the Mac, frozen by `make setup` | Why reproducibility needs pinned versions |
| `Makefile` | Short commands: `make setup`, `make test`, `make lint`, `make typecheck`, `make probe` | |
| `.gitignore` | Keeps the venv, `.env` (secrets), raw downloads and the database out of git | |
| `.env.example` | Template for `.env`: LLM provider, Groq key, Ollama model | Why secrets never go in code |
| `src/researchdesk/__init__.py` | Package marker and version | |
| `src/researchdesk/config.py` | Reads settings from environment variables and `.env`; finds the repo root; defines standard paths | See below |
| `src/researchdesk/probe.py` | The feasibility probe | See below |
| `src/researchdesk/ui/cli.py` | Command-line entry point: `researchdesk version`, `researchdesk probe` | |
| `tests/unit/test_config.py` | Four tests for `config.py` | |
| `scripts/native/phase0_probe.command` | Shell probe run on the Mac: toolchain, host reachability, finds spreadsheets | |
| `scripts/native/phase0_setup.command` | Builds the venv, installs packages, starts Ollama, runs tests, lint and the Python probe | |
| `docs/feasibility.md` | The findings | What each source really provides |

Empty sub-packages (`data`, `analytics`, `decision`, `agents`, `graph`, `llm`, `eval`) exist so the layout in DESIGN.md section 12 is visible from the start.

## config.py, line by line in plain terms

- `find_repo_root()` walks upward from the file's own location until it finds `pyproject.toml`. This lets any script find the project folder no matter where it is started from.
- `Settings` is a frozen dataclass: once created it cannot be changed, so no part of the program can silently alter configuration halfway through a run.
- `load_settings()` reads `.env` without overriding variables already set in the shell, so a one-off `LLM_PROVIDER=groq` on the command line wins.
- `_blank_to_none()` turns an empty `GROQ_API_KEY=` line into "no key", so the program never sends an empty key and gets a confusing error.
- An unknown provider name raises an error immediately rather than failing later in the middle of a run.

## probe.py, in plain terms

Each check is a small function that returns a dictionary of facts. `_run()` wraps every check so that a failure is recorded with its error message and the remaining checks still run. The probe writes everything to `runs/phase0/probe_python.json`.

Two checks matter most for the next phase:

- `check_yahoo_statements` counts how many years of statements yfinance returns and records the reporting currency. This is how the USD trap for Infosys was found.
- `check_screener` reads `robots.txt` and counts the annual columns on the public page once. It does not store the page.

## Why scripts are double-clicked in Finder

Claude's shells cannot reach finance sites, and computer use cannot type into Terminal. A `.command` file is a shell script that macOS runs in Terminal when opened from Finder, so the commands run natively with the Mac's full network. Every such script is in the repo, so you can read exactly what was run.

## Your hand check for this phase

Open `runs/phase0/probe_python.json` and find `last_close` for INFY.NS. Compare it with the price on any market website for 12 Nov 2026. It should be Rs 1,151.20.
