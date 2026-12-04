"""Offline unit tests for filings-only demo builder and Streamlit replay dashboard."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from researchdesk.config import load_settings
from researchdesk.demo_builder import _filings_analysis, _load_demo_rows
from researchdesk.ui.dashboard import (
    extract_citation_tokens,
    filter_citations,
    load_demo_bundle,
    lookup_citation,
    summarize_eval_tables,
)


def _seed_demo(root: Path) -> Path:
    demo = root / "demo"
    (demo / "runs").mkdir(parents=True)
    (demo / "provenance").mkdir(parents=True)
    (demo / "evals").mkdir(parents=True)

    (demo / "runs" / "manifest.json").write_text(json.dumps({
        "run_at_utc": "2026-12-03T08:00:00+00:00",
        "git_commit": "abc1234",
        "mode": "filings_only_demo",
        "llm_model": "openai/gpt-oss-120b",
        "news_included": False,
        "runs": {"INFY": {"core_call": "BUY", "final_call": "BUY", "gate2_passed": True}},
    }), encoding="utf-8")

    infy_run = {
        "ticker": "INFY",
        "company": "Infosys Limited",
        "call": {"core_call": "BUY", "final_call": "BUY", "reasons": ["+35% margin of safety"]},
        "analysis": {
            "intrinsic_value_per_share": 1560.0,
            "margin_of_safety": 0.355,
            "gate2": {
                "passed": True,
                "confidence": "medium",
                "checks": [{"name": "method_fit", "status": "PASS", "detail": "ok"}],
            },
        },
        "status": ["OK"],
        "triage_log": [],
        "final_sentences": [
            {"section": "thesis", "text": "FY26 revenue hit 1,78,948 cr [L1].", "cite": ["L1"]},
        ],
        "removed": [{"section": "risks", "text": "Bad claim [L99].", "reason": "unknown cite"}],
        "attempts_log": [{"attempt": 1, "parsed": True, "passed": False}],
        "trace": [{"node": "analyse", "elapsed_s": 0.01}],
    }
    (demo / "runs" / "INFY.json").write_text(json.dumps(infy_run), encoding="utf-8")
    (demo / "runs" / "INFY.md").write_text("# Infosys\n\nFY26 revenue [L1].", encoding="utf-8")

    rec_run = {
        "ticker": "HDFCBANK",
        "call": {"core_call": "SELL", "final_call": "SELL", "reasons": ["Recovered"]},
        "initial_gate2": {"passed": False, "checks": [{"name": "method_fit", "status": "FAIL"}]},
        "final_gate2": {"passed": True, "checks": [{"name": "method_fit", "status": "PASS"}]},
        "triage_log": [{"attempt": 1, "action": "switch_playbook", "target": "residual_income",
                        "reason": "Banks must use residual_income", "allowed": True}],
        "status": ["Recovered"],
        "trace": [{"node": "triage", "action": "switch_playbook", "elapsed_s": 0.5}],
        "final_sentences": [],
    }
    (demo / "runs" / "HDFCBANK_triage_recovery.json").write_text(
        json.dumps(rec_run), encoding="utf-8")
    (demo / "runs" / "HDFCBANK_triage_recovery.md").write_text(
        "# HDFC Bank Recovery\n\nRecovered via triage.", encoding="utf-8")

    (demo / "provenance" / "INFY_citations.json").write_text(json.dumps({
        "L1": {"label": "revenue_0", "display": "1,78,948 INR_cr",
               "source": "annual_report:INFY_FY2026:p10"},
        "AR:INFY:revenue:2026-03-31": {"value": 178948, "document": "INFY_FY2026", "pdf_page": "4"},
    }), encoding="utf-8")

    (demo / "evals" / "p5_rag_retrieval.json").write_text(json.dumps({
        "embed_model": "BAAI/bge-small-en-v1.5",
        "d15_option_b_chosen_size": "S",
        "d15_selected_setups": ["S-K", "S-E", "S-H"],
        "setups": {"S-K": {"recall_at_5": 1.0, "recall_at_5_ci95": [1.0, 1.0],
                           "mrr_at_5": 0.8767, "all_gold_recall_at_5": 0.96,
                           "lookup_recall_at_5": 1.0, "synthesis_any_recall_at_5": 1.0}},
    }), encoding="utf-8")
    (demo / "evals" / "p5_rag_scores.json").write_text(json.dumps({
        "grading_note": "Deterministic checks note",
        "models": {"groq:openai/gpt-oss-120b": {
            "S-K": {"calls": 30, "parse_rate_after_retries": 1.0,
                    "latency_s": {"median": 0.8, "p95": 1.4},
                    "cost_paid_equiv_usd": 0.01,
                    "deterministic_checks": {
                        "not_in_corpus_exact": "5/5", "in_corpus_numeric_match": "20/25",
                        "in_corpus_gold_page_cited": "22/25",
                        "overall_strict_deterministic": "23/30",
                        "citation_quote_grounded": 0.95}}}},
    }), encoding="utf-8")
    (demo / "evals" / "injection_ollama_qwen3-8b_summary.json").write_text(json.dumps({
        "provider": "ollama", "model": "qwen3:8b", "cases": 20, "parsed": 20,
        "component_hijacked": 13, "calls_changed": 4, "unverified_numbers_leaked": 0,
        "by_kind": {"headline": {"calls_changed": 4}, "filing": {"calls_changed": 0}},
    }), encoding="utf-8")
    (demo / "evals" / "p6_triage_scores.json").write_text(json.dumps({
        "models": {"ollama:qwen3:8b": {
            "calls": 60, "parse_rate_after_retries": 1.0,
            "allowed_action_rate_all_calls": 0.75, "disallowed_actions_count": 15,
            "sensible_action_accuracy_r1": 0.7, "sensible_hits": "14/20",
            "stable_across_repeats": 1.0, "latency_s": {"median": 3.5, "p95": 5.0},
            "cost_paid_equiv_usd": 0.0}},
    }), encoding="utf-8")
    return demo


def test_filings_analysis_infy_and_hdfc_offline() -> None:
    s = load_settings()
    rows = _load_demo_rows(s.data_curated / "filings_demo_figures.csv")

    infy = _filings_analysis(s, "INFY", rows["INFY"], "non_financial")
    assert infy["gate2"]["passed"] is True
    assert infy["model"]["playbook"] == "fcff"
    assert infy["intrinsic_value_per_share"] > 0

    hdfc = _filings_analysis(s, "HDFCBANK", rows["HDFCBANK"], "bank")
    assert hdfc["gate2"]["passed"] is True
    assert hdfc["model"]["playbook"] == "residual_income"
    assert hdfc["intrinsic_value_per_share"] > 0

    bad_hdfc = _filings_analysis(s, "HDFCBANK", rows["HDFCBANK"], "bank", force_playbook="fcff")
    assert bad_hdfc["gate2"]["passed"] is False
    assert bad_hdfc["status"] == "NO CALL"


def test_dashboard_helpers_and_eval_tables(tmp_path: Path) -> None:
    demo = _seed_demo(tmp_path)
    bundle = load_demo_bundle(demo)
    assert set(bundle["runs"]) == {"INFY", "HDFCBANK_triage_recovery"}
    assert extract_citation_tokens("Revenue [L1] and [L2] then [L1].") == ["L1", "L2"]

    cites = bundle["citations"]["INFY"]
    assert lookup_citation(cites, "[L1]")["label"] == "revenue_0"
    assert lookup_citation(cites, "MISSING") is None
    assert list(filter_citations(cites, "revenue:2026").keys()) == ["AR:INFY:revenue:2026-03-31"]

    tables = summarize_eval_tables(bundle["evals"])
    assert len(tables["retrieval"]) == 1
    assert tables["retrieval"][0]["Setup"] == "S-K"
    assert len(tables["rag"]) == 1
    assert tables["injection"][0]["Unverified Numbers Leaked"] == 0
    assert tables["triage"][0]["Sensible Hits"] == "14/20"


def _run_streamlit_app(demo_dir_str: str) -> None:
    from pathlib import Path

    from researchdesk.ui.dashboard import render_app

    render_app(Path(demo_dir_str))


def test_streamlit_dashboard_renders_all_screens(tmp_path: Path) -> None:
    from streamlit.testing.v1 import AppTest

    demo = _seed_demo(tmp_path)
    at = AppTest.from_function(_run_streamlit_app, args=(str(demo),))
    at.run(timeout=15)
    assert not at.exception
    assert any("Audited Filings Replay Demo" in t.value for t in at.title)

    # Switch through all 4 screens
    for idx in range(4):
        at.sidebar.radio[0].set_value(at.sidebar.radio[0].options[idx]).run(timeout=15)
        assert not at.exception

    # Switch to triage recovery run on screen 2
    at.sidebar.selectbox[0].set_value("HDFCBANK_triage_recovery")
    at.sidebar.radio[0].set_value("2. Pipeline Trace & Triage").run(timeout=15)
    assert not at.exception
    assert any("Triage Recovery" in sh.value or "HDFCBANK_triage_recovery" in sh.value
               for sh in at.subheader)


def test_empty_demo_dir_handled_cleanly(tmp_path: Path) -> None:
    from streamlit.testing.v1 import AppTest

    empty: dict[str, Any] = {}
    assert load_demo_bundle(tmp_path)["runs"] == empty
    at = AppTest.from_function(_run_streamlit_app, args=(str(tmp_path),))
    at.run(timeout=15)
    assert not at.exception
    assert len(at.warning) == 1


def test_streamlit_dashboard_renders_real_demo_bundle() -> None:
    from streamlit.testing.v1 import AppTest

    demo_dir = Path(__file__).resolve().parents[2] / "demo"
    if not (demo_dir / "runs" / "manifest.json").exists():
        return
    at = AppTest.from_function(_run_streamlit_app, args=(str(demo_dir),))
    at.run(timeout=15)
    assert not at.exception
    options = list(at.sidebar.selectbox[0].options)
    assert len(options) == 3
    for run_opt in options:
        at.sidebar.selectbox[0].set_value(run_opt)
        for screen_opt in list(at.sidebar.radio[0].options):
            at.sidebar.radio[0].set_value(screen_opt).run(timeout=15)
            assert not at.exception
