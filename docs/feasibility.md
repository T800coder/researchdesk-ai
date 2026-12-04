# Phase 0 feasibility report

All results below come from real runs on 12 Nov 2026. Raw evidence:

- `runs/phase0/probe_native.txt`: shell probe on the Mac (13:06 UTC)
- `runs/phase0/probe_python.json`: Python probe on the Mac, project venv, Python 3.14.6 (13:10 UTC)
- `runs/phase0/setup_native.log`: environment build, tests, lint

## 1. Where code can run

| Environment | What it is | Network | Verdict |
|---|---|---|---|
| Claude's cloud workspace | Linux container | PyPI only; every finance host blocked | Not used for data or LLM calls |
| Claude's shell on the laptop | Sandboxed Linux VM that sees only `~/CODE` | PyPI only; every finance host blocked | Used for writing code and running offline tests |
| The Mac itself | macOS 27.3, arm64 | Full | Used for everything that touches data or an LLM |

Native runs are started by double-clicking a script in `scripts/native/` in Finder. Each script writes its full output to `runs/`, where it is read and checked.

## 2. Toolchain on the Mac

| Tool | Version | Note |
|---|---|---|
| Python | 3.14.6 (Homebrew) | Project venv at `.venv`; system Python 3.9.6 is not used |
| git | 2.54.0 | |
| Ollama | 0.32.5 | Installed; server was not running; no models pulled |
| Exact packages | `requirements-lock.txt` | Frozen from the Mac venv after install |

Code targets Python 3.10 or newer, so the same code runs on the Mac (3.14) and in the laptop sandbox (3.10).

## 3. Data sources

| Source | Result | Detail | Decision |
|---|---|---|---|
| Yahoo prices (yfinance) | Works | INFY.NS: 7,746 daily rows, 1 Jan 1996 to 12 Nov 2026, 8 splits recorded. HDFCBANK.NS: same span, splits in 2011 (5:1), 2019 (2:1), 2025 (2:1, the 1:1 bonus) | Primary price source |
| Yahoo statements (yfinance) | Works, but thin and with a trap | INFY: 5 annual years (FY2022 to FY2026), **reported in USD** (`financialCurrency: USD`). HDFCBANK: 4 years, in INR | Cross-check only, with currency checked on every load |
| Screener public page | Reachable | 12 annual columns (Mar 2015 to Mar 2026) plus TTM; robots.txt does not disallow company pages | **Not scraped.** Terms allow "personal, non-commercial transitory viewing only" and forbid copying or mirroring |
| Screener Excel export | Not yet tested | Needs a logged-in account | Primary statement source, downloaded from the owner's own account, kept local, never committed |
| Google News RSS | Works | "Infosys": 58 items, dated 23 May 2017 to 12 Nov 2026 | News source; filter by date; feed terms limit use to personal, non-commercial |
| NSE website | Blocked | HTTP 403 to scripts | Not used; NSE CSVs downloaded by hand earlier remain a possible second price source |
| RBI website | Reachable | | Candidate source for G-sec yields |
| Hugging Face | Reachable | | FinBERT can be downloaded when needed |

## 4. LLMs

| Provider | Status | Needed |
|---|---|---|
| Groq | API reachable (HTTP 401 without key) | A free API key, created by the owner |
| Ollama | Installed, now started by the setup script, no models | Pull a model. Candidate: `qwen3:4b`, 2.5 GB, supports tools |

## 5. Financial Modelling regression fixture

The Excel file from the Financial Modelling project was not found on the laptop (Spotlight search of the home folder) or in Google Drive. The regression test therefore uses the inputs recorded in the resume questionnaire answers: FCF Rs 23,009 Cr (FY24), growth 10/9/8/7/6.5%, Ke 13.0%, terminal growth 5.5%, net cash Rs 10,056 Cr, 415.8 Cr shares, reported value Rs 895, sensitivity-grid base Rs 894. Independent recomputation: Rs 894.5.

## 6. Consequences for the design

Recorded in the DESIGN.md change log, 12 Nov 2026 (draft 2).
