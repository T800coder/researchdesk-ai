"""Command-line interface: `researchdesk <command>`."""

from __future__ import annotations

import typer

from researchdesk import __version__

app = typer.Typer(add_completion=False, help="ResearchDesk AI v2")


@app.command()
def version() -> None:
    """Print the package version."""
    typer.echo(__version__)


@app.command()
def probe() -> None:
    """Run the Phase 0 feasibility probe and write runs/phase0/probe_python.json."""
    from researchdesk.probe import run_probe

    result = run_probe()
    for c in result["checks"]:
        status = "OK  " if c["ok"] else "FAIL"
        typer.echo(f"{status} {c['check']:<22} {c['seconds']:>6}s  {c.get('error', '')}")
    typer.echo(f"written to {result['written_to']}")


@app.command("headlines-build")
def headlines_build() -> None:
    """Fetch and freeze the 100-headline evaluation set (one-off; refuses to overwrite)."""
    from researchdesk.eval.headline_set import build

    m = build()
    for ticker, c in m["per_company"].items():
        typer.echo(f"{ticker:<11} feed {c['in_feed']:>3}  window {c['in_window']:>3}  "
                   f"unique {c['after_dedupe']:>3}  sampled {c['sampled']:>2}")
    typer.echo(f"total {m['total']}  jsonl sha256 {m['jsonl_sha256'][:16]}")


@app.command("label")
def label(labeller: str = "human") -> None:
    """Start the local labelling page (human: 30 items, two questions)."""
    from researchdesk.eval.label_app import main

    main(labeller)


@app.command("labels-freeze")
def labels_freeze(labeller: str = "human") -> None:
    """Hash a completed labels file; model runs refuse to start without this lock."""
    import json

    from researchdesk.config import load_settings
    from researchdesk.eval import labels as L

    s = load_settings()
    path = s.data_curated / L.file_for(labeller)
    manifest = json.loads((s.data_curated / "headline_set_v1.manifest.json").read_text())
    ids = set(L.labeller_ids(sorted(i["id"] for i in manifest["items"]), labeller))
    lock = L.freeze(path, ids, path.with_suffix(".lock.json"))
    typer.echo(f"frozen {lock['items']} {labeller} labels, sha256 {lock['sha256'][:16]}")


@app.command("ingest-screener")
def ingest_screener_cmd(export_dir: str, entities: str = "INFY,HDFCBANK") -> None:
    """Load Screener exports from EXPORT_DIR into the store and run identity checks."""
    from pathlib import Path

    from researchdesk.data.ingest import ingest_screener

    rep = ingest_screener(Path(export_dir), entities.split(","))
    for e, r in rep["entities"].items():
        statuses: dict[str, int] = {}
        for c in r["checks"]:
            statuses[c["status"]] = statuses.get(c["status"], 0) + 1
        typer.echo(f"{e}: {r['rows_stored']} values, years {r['years'][0]}..{r['years'][-1]}, "
                   f"unmapped {len(r['unmapped_labels'])}, blank {r['blank_cells']}, "
                   f"checks {statuses}")
        for c in r["checks"]:
            if c["status"] in ("FAIL", "INFO"):
                typer.echo(f"   {c['status']:<4} {c['check']:<38} {c['period']:<24} "
                           f"lhs {c['lhs']:>14,.2f}  rhs {c['rhs']:>14,.2f}  diff {c['diff_pct']}%")


@app.command("fetch-market")
def fetch_market(tickers: str = "INFY.NS,HDFCBANK.NS,^NSEI") -> None:
    """Download Yahoo prices and statements into data/raw/yahoo/<run>/ (needs network)."""
    from datetime import datetime, timezone

    from researchdesk.config import load_settings
    from researchdesk.data.yahoo import fetch_to_files

    s = load_settings()
    run = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    m = fetch_to_files(tickers.split(","), s.data_raw / "yahoo" / run)
    for t, f in m["files"].items():
        typer.echo(f"{t:<12} rows {f['rows']:>5}  price ccy {f['currency']}  "
                   f"statements ccy {f['financial_currency']}")
    for t, why in m.get("failed", {}).items():
        typer.echo(f"{t:<12} FAILED: {why}")
    typer.echo(f"saved to data/raw/yahoo/{run}")


@app.command("reconcile")
def reconcile_cmd(yahoo_run: str, entities: str = "INFY,HDFCBANK") -> None:
    """Compare stored Screener data with a saved Yahoo run (private + public reports)."""
    import json
    from dataclasses import asdict
    from datetime import datetime, timezone

    from researchdesk.config import load_settings
    from researchdesk.data import reconcile, yahoo
    from researchdesk.data.store import Store

    s = load_settings()
    d = s.data_raw / "yahoo" / yahoo_run
    store = Store(s.db_path)
    rows: list[reconcile.Comparison] = []
    for e in entities.split(","):
        rows += reconcile.reconcile_statements(store, e, yahoo.load_statements(
            d / f"{e}.NS_statements.json"))
        rows += reconcile.reconcile_year_end_prices(store, e, d / f"{e}.NS_prices.csv")
    run = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = s.runs_dir / "p1"
    (out / "private").mkdir(parents=True, exist_ok=True)
    (out / "private" / f"reconcile_{run}.json").write_text(
        json.dumps({"yahoo_run": yahoo_run, "rows": [asdict(r) for r in rows]}, indent=2))
    summary: dict[str, dict[str, int]] = {}
    for r in rows:
        key = f"{r.entity}:{r.field}"
        summary.setdefault(key, {})
        summary[key][r.status] = summary[key].get(r.status, 0) + 1
    (out / f"reconcile_{run}_summary.json").write_text(
        json.dumps({"yahoo_run": yahoo_run, "tolerance_pct": reconcile.TOLERANCE_PCT,
                    "counts": summary}, indent=2))
    for r in rows:
        typer.echo(f"{r.entity:<9} {r.field:<20} {r.period}  {r.status:<22} "
                   f"screener {r.screener_value!s:>14}  other {r.other_value!s:>14}  "
                   f"diff {r.diff_pct}%  [{r.other_item}]")


@app.command("verify-reports")
def verify_reports() -> None:
    """Load curated annual-report figures and mark matching Screener values as S."""
    import json
    from dataclasses import asdict
    from datetime import datetime, timezone

    from researchdesk.config import load_settings
    from researchdesk.data.store import Store
    from researchdesk.data.verify import load_figures, verify_against_screener

    s = load_settings()
    store = Store(s.db_path)
    figs = load_figures(s.data_curated / "annual_report_figures.csv", s.data_raw / "filings")
    res = verify_against_screener(store, figs)
    run = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = s.runs_dir / "p1"
    (out / "private").mkdir(parents=True, exist_ok=True)
    (out / "private" / f"verify_reports_{run}.json").write_text(
        json.dumps([asdict(r) for r in res], indent=2))
    counts: dict[str, int] = {}
    for r in res:
        counts[r.status] = counts.get(r.status, 0) + 1
    (out / f"verify_reports_{run}_summary.json").write_text(json.dumps(
        {"counts": counts, "items": [{"entity": r.entity, "field": r.field,
                                      "period_end": r.period_end, "diff_pct": r.diff_pct,
                                      "status": r.status} for r in res]}, indent=2))
    for r in res:
        typer.echo(f"{r.entity:<9} {r.field:<26} {r.period_end}  {r.status:<17} "
                   f"report {r.report_value:>14,.2f}  screener {r.screener_value!s:>12}  "
                   f"diff {r.diff_pct}%")
    typer.echo(f"counts {counts}")


@app.command("classify")
def classify_cmd(provider: str, limit: int = 0) -> None:
    """Run the news classifier (groq or ollama) on the frozen set. Needs frozen labels."""
    from researchdesk.eval.classifier import run_llm

    typer.echo(f"wrote {run_llm(provider, limit or None)}")


@app.command("finbert")
def finbert_cmd() -> None:
    """Run the FinBERT baseline on the frozen set. Needs frozen labels."""
    from researchdesk.eval.classifier import run_finbert

    typer.echo(f"wrote {run_finbert()}")


@app.command("score")
def score_cmd() -> None:
    """Score all classifier runs in runs/p1b/private against the frozen labels."""
    import json

    from researchdesk.config import load_settings
    from researchdesk.eval.classifier import score

    files = sorted((load_settings().runs_dir / "p1b" / "private").glob("calls_*.jsonl"))
    typer.echo(json.dumps(score(files), indent=2))


@app.command("value")
def value_cmd(ticker: str) -> None:
    """Value one company (P2): playbook by business model, Gate 2, recorded run."""
    from researchdesk.analytics.run import value_company, write_run
    from researchdesk.config import load_settings

    settings = load_settings()
    result = value_company(settings, ticker.upper())
    full, public = write_run(settings, result)
    typer.echo(f"status {result['status']}; gate 2 passed={result['gate2']['passed']} "
               f"confidence={result['gate2']['confidence']}")
    for c in result["gate2"]["checks"]:
        typer.echo(f"  {c['status']:<5} {c['check']}: {c['detail']}")
    typer.echo(f"wrote {full}\nwrote {public}")


@app.command("batch")
def batch_cmd() -> None:
    """Value the covered universe and compute signals and core calls (no network)."""
    from researchdesk.analytics.batch import run_batch, write_batch
    from researchdesk.config import load_settings

    s = load_settings()
    b = run_batch(s)
    full, public = write_batch(s, b)
    for t, c in b["calls"].items():
        typer.echo(f"{t:<11} {c['core']:<8} rank {c['rank']}  " + "; ".join(c["reasons"]))
    for t, e in b["errors"].items():
        typer.echo(f"{t:<11} ERROR {e}")
    typer.echo(f"wrote {full}\nwrote {public}")


@app.command("report")
def report_cmd(tickers: str = "INFY,HDFCBANK", provider: str = "groq",
               news: bool = True, reuse_news: bool = False) -> None:
    """Batch, then one report per ticker through the graph, then the fact-check eval."""
    import json

    from researchdesk.analytics.batch import run_batch, write_batch
    from researchdesk.config import load_settings
    from researchdesk.eval.factcheck import evaluate
    from researchdesk.llm.clients import GroqClient, OllamaClient
    from researchdesk.ui.report import run_report, write_report

    s = load_settings()
    b = run_batch(s)
    bpath, _ = write_batch(s, b)
    typer.echo(f"batch: {bpath}")
    llm = GroqClient(s) if provider == "groq" else OllamaClient(s)
    ledgers = []
    for t in tickers.split(","):
        st = run_report(s, b, t, llm, llm if news else None, reuse_news)
        md, js, pub = write_report(s, st, b, bpath)
        summ = json.loads(pub.read_text())
        typer.echo(f"{t}: core {summ['core_call']}, final {summ['final_call']}; "
                   f"fact-check attempts {summ['factcheck']['attempts']}, kept "
                   f"{summ['factcheck']['sentences_kept']}, removed "
                   f"{summ['factcheck']['sentences_removed']}, unverified numbers "
                   f"{summ['factcheck']['unverified_numbers_in_report']}; "
                   f"LLM calls {summ['llm']['calls']}; status {summ['status']}")
        typer.echo(f"  {md}\n  {pub}")
        if st.get("ledger") is not None:
            ledgers.append(st["ledger"])
    if ledgers:
        r = evaluate(ledgers)
        out = s.runs_dir / "p3" / "factcheck_eval.json"
        out.write_text(json.dumps({
            "planted": r.planted, "caught": r.caught,
            "caught_rate": round(r.caught_rate, 4),
            "correct_sentences": r.correct_sentences, "false_alarms": r.false_alarms,
            "bar": 0.95, "ledgers": [L.ticker for L in ledgers],
            "batch_file": bpath.name}, indent=1), encoding="utf-8")
        typer.echo(f"fact-check eval: caught {r.caught}/{r.planted}, false alarms "
                   f"{r.false_alarms}/{r.correct_sentences} -> {out}")


@app.command("rag-retrieve")
def rag_retrieve_cmd() -> None:
    """Run all six retrieval setups (S/L x BM25/Embed/Hybrid) on the frozen 30 questions."""
    import json

    from researchdesk.eval.rag import evaluate_retrieval

    typer.echo(json.dumps(evaluate_retrieval(), indent=2))


@app.command("rag-run")
def rag_run_cmd(
    provider: str,
    repeats: int = 3,
    limit: int = 0,
    setups: str = "",
) -> None:
    """Run Filings RAG answer generation (groq or ollama) across D15 setups. Resumable."""
    from researchdesk.eval.rag import run_rag_models

    picked = [x.strip() for x in setups.split(",") if x.strip()] or None
    out = run_rag_models(provider, setups=picked, repeats=repeats, limit=limit or None)
    typer.echo(f"wrote {out}")


@app.command("rag-score")
def rag_score_cmd() -> None:
    """Score all Filings RAG generation files in runs/p5/private."""
    import json

    from researchdesk.config import load_settings
    from researchdesk.eval.rag import score_rag

    files = sorted((load_settings().runs_dir / "p5" / "private").glob("rag_calls_*.jsonl"))
    typer.echo(json.dumps(score_rag(files), indent=2))


@app.command("injection-eval")
def injection_eval_cmd(provider: str) -> None:
    """Run the 20 crafted prompt-injection attempts on groq or ollama."""
    import json

    from researchdesk.eval.injection import run_injection_eval

    typer.echo(json.dumps(run_injection_eval(provider), indent=2))


@app.command("triage-eval")
def triage_eval_cmd(provider: str, repeats: int = 3) -> None:
    """Run Supervisor gate triage on 20 scripted failures (groq or ollama)."""
    from researchdesk.eval.triage import run_triage_eval

    typer.echo(f"wrote {run_triage_eval(provider, repeats=repeats)}")


@app.command("triage-score")
def triage_score_cmd() -> None:
    """Score all triage runs in runs/p6/private."""
    import json

    from researchdesk.config import load_settings
    from researchdesk.eval.triage import score_triage

    files = sorted((load_settings().runs_dir / "p6" / "private").glob("triage_calls_*.jsonl"))
    typer.echo(json.dumps(score_triage(files), indent=2))


@app.command("demo-build")
def demo_build_cmd(
    provider: str = typer.Argument("groq", help="ollama or groq"),
) -> None:
    """Build the filings-only public replay dataset in demo/."""
    import json

    from researchdesk.demo_builder import build_demo

    typer.echo(json.dumps(build_demo(provider=provider), indent=2))


if __name__ == "__main__":
    app()
