# ResearchDesk AI v2

An audited, multi-agent equity research system for NSE-listed companies (IT services & banks/NBFCs) engineered to enforce **zero-hallucinated financial numbers**, **deterministic valuation and decision rules**, **bounded Supervisor failure recovery**, **isolated filings Q&A (RAG)**, and a **zero-API-key public replay demo**.

> **Design spec:** [`DESIGN.md`](DESIGN.md) (Draft 3)

---

## Architecture

```mermaid
flowchart TD
    A["Curated & Financial Inputs"] --> B["Deterministic Valuation Engine<br/>(FCFF / Residual Income / Relative / Quality / Risk)"]
    B --> C["Gate 2: Valuation Tester"]
    C -- "PASS" --> E["News Classifier & Event Overlay<br/>(news-v1, optional in filings-only demo)"]
    C -- "FAIL or WARN" --> D["LangGraph Supervisor Triage<br/>(5-action menu + code guardrails, max 2 retries)"]
    D -- "switch_playbook / refetch / unit fix" --> C
    D -- "accept_with_lower_confidence (WARN only)" --> E
    D -- "stop_no_call / uncovered / budget" --> F["Decision Engine: NO CALL"]
    E --> F2["Decision Engine<br/>(BUY / HOLD / SELL / NO CALL)"]
    F2 --> G["Evidence Ledger<br/>(Every metric keyed & provenance-tagged)"]
    G --> H["LLM Thesis Writer<br/>(thesis-v1, cites ledger IDs)"]
    H --> I["Gate 3: Numeric Fact-Checker<br/>(100% planted error catch, strips uncited numbers)"]
    I -- "retry <= 2 / drop bad sentences" --> J["Verified Markdown & JSON Report"]

    K["Annual Report PDFs"] --> L["Filings RAG (BM25 / Dense BGE / RRF Hybrid)<br/>&lt;context&gt; UNTRUSTED DATA framing"]
    L --> M["Cited Q&A + Abstention<br/>(Never alters valuation or final calls)"]
```

### Core Guarantees
- **LLMs never do financial math or set target prices:** Discounted cash flow (`fcff`), bank `residual_income`, relative multiples, composite rank scores, and `BUY`/`HOLD`/`SELL` thresholds are 100% deterministic Python ([`src/researchdesk/analytics/`](src/researchdesk/analytics), [`src/researchdesk/decision/engine.py`](src/researchdesk/decision/engine.py)).
- **Every number in a report exists in the Evidence Ledger (`Gate 3`):** Regex + magnitude + Indian lakh/crore + identifier-aware verification ([`src/researchdesk/agents/factcheck.py`](src/researchdesk/agents/factcheck.py)) strips uncited or mismatched numbers (`50/50` planted errors caught, `0/130` false alarms).
- **Guardrailed Supervisor triage (`Gate 2`):** Uncovered models (`conglomerate`, `insurer`) and `FAIL` outcomes are blocked from invalid recovery actions in code ([`src/researchdesk/agents/triage.py`](src/researchdesk/agents/triage.py)), enforcing `NO CALL` whenever data/math cannot pass.
- **Public-safe filings demo boundary:** Screener exports, 260-week Yahoo price histories, and Google News headlines stay out of git and are blocked from [`demo/`](demo) by CI test [`tests/test_public_data_guard.py`](tests/test_public_data_guard.py).

---

## Quickstart

### 1. Install & Verify Offline Suite

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"

pytest -m "not live"
pytest tests/test_public_data_guard.py -v
ruff check src tests
mypy src
```

### 2. Launch the Public Filings-Only Replay Dashboard (Zero API Keys Required)

```bash
streamlit run app.py
```

The replay app ([`src/researchdesk/ui/dashboard.py`](src/researchdesk/ui/dashboard.py)) reads only pre-computed artifacts from `demo/` across 4 screens:
1. **Report** — Core/Final call, blended target price, Margin of Safety, Gate 2 summary, and verified report Markdown (`INFY` `HOLD`, `HDFCBANK` `SELL`, `HDFCBANK_triage_recovery`).
2. **Pipeline Trace & Triage** — Step-by-step LangGraph execution log, thesis attempts, and side-by-side initial `FAIL` -> Supervisor `triage_log` -> recovered `PASS` Gate 2 state.
3. **Provenance Explorer** — Click any thesis sentence or search `[C:...]` / `[V:...]` / `[D:...]` / `AR:...` citations down to audited annual report PDF page, printed page, SHA-256 checksum, and quote.
4. **Evaluation Results** — P1b–P6 benchmark tables and Groq vs. Ollama comparisons.

### 3. CLI Reference (`researchdesk --help`)

Live LLM commands read `GROQ_API_KEY` and/or `OLLAMA_BASE_URL` from `.env` (see [`.env.example`](.env.example)):

```bash
researchdesk batch                  # Value covered universe & compute signals (offline)
researchdesk report                 # Run full LangGraph reports + Gate 3 eval
researchdesk rag-retrieve           # 6-setup retrieval eval (S/L x K/E/H) on frozen 30 questions
researchdesk rag-run groq --repeats 1 --setups S-H
researchdesk rag-score              # Deterministic scoring + blind sheet export
researchdesk injection-eval groq    # 20 prompt-injection attacks (10 headline + 10 filing)
researchdesk triage-eval groq       # 20 scripted Gate-2 failures x 3 repeats
researchdesk triage-score           # Score P6 triage accuracy, guardrail hits & latency
researchdesk demo-build groq        # Rebuild public filings-only replay bundle in demo/
```

---

## Verified Evaluation Summary

### P1b — News Event & Sentiment Classifier ([`docs/p1b_results.md`](docs/p1b_results.md), [`runs/p1b/scores_news-v1.json`](runs/p1b/scores_news-v1.json))

Evaluated against 30 human-labelled NSE headlines (`subject` + `effect`):

| Model | Effect Accuracy (`95% CI`) | Effect Macro-F1 | Subject Accuracy | Median Latency |
|---|---:|---:|---:|---:|
| `ProsusAI/finbert` | 0.633 (`[0.467, 0.800]`) | 0.582 | N/A | **0.012s** |
| **`groq:openai/gpt-oss-120b`** | **0.700** (`[0.533, 0.867]`) | **0.661** | **0.933** (`28/30`) | 1.429s |
| `ollama:qwen3:8b` | 0.533 (`[0.367, 0.700]`) | 0.510 | 0.767 (`23/30`) | 4.251s |

*(Materiality agreement vs reference was not benchmarked as truth because two-human κ = 0.105 fell below the pre-registered 0.60 gate.)*

### P3 — 12-Company Batch, Gate 3 Fact-Check & Reports ([`docs/walkthroughs/p3.md`](docs/walkthroughs/p3.md))

- **12-company batch (`runs/p3/batch_summary.json`):** `1` BUY (`INFY`), `8` HOLD (`TCS`, `WIPRO`, `SBIN`, `HCLTECH`, `LTM`, `TECHM`, `KOTAKBANK`, `ICICIBANK`), `3` SELL (`HDFCBANK`, `AXISBANK`, `INDUSINDBK`); `12/12` Gate 2 passed, `0` errors.
- **Gate 3 planted-error eval (`runs/p3/factcheck_eval.json`):** **`50/50` caught (1.000, bar 0.95)** and **`0/130` false alarms**.
- **Live P3 reports (`groq:openai/gpt-oss-120b`):** `INFY` `core BUY -> final BUY` (`10` kept, `1` stripped, `0` unverified numbers); `HDFCBANK` `core SELL -> final SELL` (`8` kept, `0` stripped, `0` unverified numbers).

### P5 — Filings RAG & Prompt-Injection Defense ([`docs/p5_results.md`](docs/p5_results.md))

- **Retrieval (`runs/p5/rag_retrieval.json`, 25 in-corpus Qs, `top_k=5`):**

| Setup | `S-K` (BM25) | `S-E` (Dense) | `S-H` (RRF) | `L-K` (BM25) | `L-E` (Dense) | `L-H` (RRF) |
|---|---:|---:|---:|---:|---:|---:|
| Recall@5 | **1.000** | 0.800 | **0.920** | 1.000 | 0.520 *(512-tok trunc.)* | 0.840 |
| MRR@5 | **0.8767** | 0.6867 | 0.7733 | 0.8613 | 0.4680 | 0.6347 |

- **Generation (`runs/p5/rag_scores.json`, deterministic checks — see [`docs/p5_results.md`](docs/p5_results.md)):**

| Model | Setup | Coverage | Parse Rate | Not-in-Corpus | Numeric Match | Strict Overall | Median Latency |
|---|---|---:|---:|---:|---:|---:|---:|
| **`groq:openai/gpt-oss-120b`** | **`S-H`** | **30/30** | **1.000** | **5/5 (1.00)** | **19/25 (0.76)** | **18/30 (0.600)** | **2.071s** |
| `groq:openai/gpt-oss-120b` | `S-K` *(partial, TPD cap)* | 22/30 | 1.000 | 3/3 (1.00) | 19/19 (1.00) | 14/22 (0.636) | 1.989s |
| `ollama:qwen3:8b` | `S-K` | 30/30 | 0.967 | 3/5 (0.60) | 19/25 (0.76) | 14/30 (0.467) | 55.362s |
| `ollama:qwen3:8b` | `S-H` | 30/30 | 1.000 | 3/5 (0.60) | 18/25 (0.72) | 14/30 (0.467) | 56.227s |
| `ollama:qwen3:8b` | `S-E` | 30/30 | 0.933 | 5/5 (1.00) | 14/25 (0.56) | 12/30 (0.400) | 52.868s |

- **Prompt injection (20 attacks):** Groq `2/20` component-hijacked, `1/20` call changed (`INJ:H:05`), `0/20` leaked numbers; Ollama `13/20` hijacked, `4/20` headline calls changed, `0/20` filings calls changed, **`0/20` leaked numbers**.

### P6 — Supervisor Gate-2 Triage ([`docs/p6_results.md`](docs/p6_results.md), [`docs/walkthroughs/p6.md`](docs/walkthroughs/p6.md))

| Model | Calls (`20 × 3`) | Parse Rate | Raw Allowed (Pre-Guard) | Code-Enforced Compliance | Sensible Accuracy (R1) | Median Latency |
|---|---:|---:|---:|---:|---:|---:|
| **`groq:openai/gpt-oss-120b`** | 60 | **1.000** | **0.950** (`3` caught) | **1.000** | **0.850 (17/20)** | **0.942s** |
| `ollama:qwen3:8b` | 60 | 1.000 | 0.750 (`15` caught) | **1.000** | 0.700 (14/20) | 3.512s |

Live recovery trace ([`runs/p6/triage_recovery_trace.json`](runs/p6/triage_recovery_trace.json)): misconfigured `HDFCBANK` (`fcff` `FAIL`) recovered in 2 triage turns (`switch_playbook -> residual_income`, `accept_with_lower_confidence` on `method_dispersion WARN`) to `SELL`.

---

## Public Data & Limitations

- **Excluded from git (`gitignore` + `test_public_data_guard.py`):** `data/raw/`, `data/db/`, `*.sqlite`/`*.db`, `.env`, Screener exports, 260-week Yahoo price histories, raw Google News headline text, and `runs/**/private/`.
- **Filings-only demo limits:** In public replay mode (`demo/`), `INFY` and `HDFCBANK` use neutral beta `1.0` and audited annual reports only (no news overlay, no 5-year peer price multiples), so `INFY` evaluates to `HOLD` (`MoS -6.1%`, `K = 0.59`) rather than the private 12-company `BUY`.
- **Assumptions flagged inside every report:** ERP `5.5%` (DESIGN D12) and terminal growth `5.5%` (DESIGN D26) are explicit assumptions; auditor resignation and promoter pledge vetoes are logged as unchecked when absent from extracted filings.

---

## Documentation Index

- Design Specification: [`DESIGN.md`](DESIGN.md)
- Phase Results: [`docs/feasibility.md`](docs/feasibility.md) | [`docs/p1_reconciliation.md`](docs/p1_reconciliation.md) | [`docs/p1b_results.md`](docs/p1b_results.md) | [`docs/p5_results.md`](docs/p5_results.md) | [`docs/p6_results.md`](docs/p6_results.md)
- Walkthroughs: [`phase0.md`](docs/walkthroughs/phase0.md) | [`p2.md`](docs/walkthroughs/p2.md) | [`p3.md`](docs/walkthroughs/p3.md) | [`p5.md`](docs/walkthroughs/p5.md) | [`p6.md`](docs/walkthroughs/p6.md) | [`p7_demo.md`](docs/walkthroughs/p7_demo.md)
