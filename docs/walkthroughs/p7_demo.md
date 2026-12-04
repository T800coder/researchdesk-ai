# P7 Walkthrough — Public Filings-Only Replay Demo & Dashboard

## 1. Public Data Boundary (`DESIGN.md` 14.2)

To publish an interactive demo without committing licensed or restricted data (`Screener` exports, `Yahoo` 260-week price histories, or `Google News` headlines), `demo/` runs strictly in **filings-only mode** with zero API keys required at runtime:

- **Inputs (`data/curated/`):**
  - [`data/curated/filings_demo_figures.csv`](../../data/curated/filings_demo_figures.csv): audited consolidated statement figures and HDFCBANK 10-Year Financial Highlights (all tied to `consolidated_FY2026.pdf`, `annual_report_FY2026.pdf`, `annual_report_FY2025.pdf` with SHA-256, PDF page, printed page, and verbatim quotes).
  - [`data/curated/bank_metrics.csv`](../../data/curated/bank_metrics.csv): CAR, CET1, GNPA, NNPA, PCR, CASA, deposits, and advances with PDF page citations.
  - [`data/curated/risk_free_rate.csv`](../../data/curated/risk_free_rate.csv) & [`data/curated/business_model.csv`](../../data/curated/business_model.csv).
  - Single cited NSE closing price on `2026-11-27` (`INFY` Rs 1,151.30, `HDFCBANK` Rs 857.25) and neutral beta prior `1.0`.
- **Builder (`src/researchdesk/demo_builder.py`):**
  - `.venv/bin/researchdesk demo-build groq` executes the deterministic valuation engine, Gate 2, ledger, thesis writer, and Gate 3 fact-checker in filings-only mode for `INFY` (HOLD, 39 ledger entries) and `HDFCBANK` (SELL, 60 ledger entries), plus the recorded `HDFCBANK_triage_recovery` trace (`runs/p6/triage_recovery_trace.json`).
  - `sync_evals()` copies public evaluation summaries into `demo/evals/` while stripping internal `"note"` strings referencing `runs/*/private`.
- **Automated Build Guard (`tests/test_public_data_guard.py`):**
  - Scans every file in `demo/` for forbidden substrings (`screener_export`, `screener.in`, `yahoo:`, `yfinance`, `news.google.com`, `google news`, `google_news`, `headline_set_v1.jsonl`, `runs/*/private`) and checks every JSON `"source"` field recursively.

---

## 2. Four-Screen Replay Dashboard

Implemented in [`src/researchdesk/ui/dashboard.py`](file:///Users/ishitvayadav/CODE/researchdesk-ai/src/researchdesk/ui/dashboard.py) with root entrypoint [`app.py`](file:///Users/ishitvayadav/CODE/researchdesk-ai/app.py):

1. **1. Report**: Displays `Core Call`, `Final Call`, `Intrinsic Value (INR)`, `Margin of Safety`, Gate-2 status/confidence, and the verified Markdown report with ledger table.
2. **2. Pipeline Trace & Triage**: Displays step-by-step LangGraph node execution timings/outcomes, Gate-2 check results, thesis retry/fact-check logs, and—for `HDFCBANK_triage_recovery`—side-by-side initial `FAIL` vs. recovered `PASS` Gate-2 JSON and Supervisor `triage_log`.
3. **3. Provenance Explorer**: Lets reviewers pick any verified sentence in `final_sentences`, view Gate-3 removed sentences, click/expand each `[C:...]` / `[S:...]` / `[D:...]` / `[V:...]` / `[M:...]` citation against `demo/provenance/<TICKER>_citations.json`, and search annual-report line items with PDF page & SHA-256 checksums.
4. **4. Evaluation Results**: Displays formatted comparison tables for P5 Retrieval (`S-K..L-H`), P5 RAG Generation, P5 Prompt Injection Resistance, P6 Gate-2 Triage, and P1b/P3 baseline metrics.

### Launch Locally (No API Keys Required)

```bash
.venv/bin/streamlit run app.py
```

---

## 3. Two-Minute Replay Walkthrough Script

1. Open the app (`streamlit run app.py`) — confirm the top banner indicates **Public Replay Mode (Zero API Keys)**.
2. Start on **Infosys (`INFY`) -> `1. Report`**: note `HOLD` (`Core HOLD -> Final HOLD`, Intrinsic Rs 1,080.69 vs Price Rs 1,151.30, MoS `-6.1%`, `K = 0.59` below `0.60` BUY bar).
3. Switch to **`3. Provenance Explorer`**: select the Valuation sentence (`Rs 1,151.30` / `Rs 1,080.69`) and inspect `[M:INFY:price]` and `[V:INFY:intrinsic]`; search `revenue` to see `AR:INFY:revenue:2026-03-31` pointing to `consolidated_FY2026.pdf` PDF p.13 (printed p.318) with SHA-256.
4. Switch sidebar Run Selector to **`HDFC Bank — P6 Gate-2 Triage Recovery Trace`** and select **`2. Pipeline Trace & Triage`**: observe initial `fcff` `FAIL` -> Attempt 1 `switch_playbook` (`residual_income`) -> Attempt 2 `accept_with_lower_confidence` (`method_dispersion WARN`) -> recovered `SELL`.
5. Switch to **`4. Evaluation Results`**: review the 6-setup retrieval table (`S-K` 1.00 Recall@5 vs `L-E` 0.52), Groq vs. Ollama prompt injection (`0` leaked numbers on both models), and P6 Gate-2 triage (`85%` vs `70%` sensible action accuracy, 100% effective guardrail compliance).
