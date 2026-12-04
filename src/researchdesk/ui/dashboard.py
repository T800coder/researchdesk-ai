"""Public filings-only Streamlit replay dashboard (DESIGN.md 14.2).

Zero API keys and zero live network calls: reads only pre-computed artifacts
from ``demo/runs/``, ``demo/provenance/``, and ``demo/evals/``.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from researchdesk.config import load_settings

_CITE_TOKEN_RE = re.compile(r"\[([^\[\]]+)\]")


def demo_root(root: Path | None = None) -> Path:
    """Return the path to the public ``demo/`` directory."""
    if root is not None:
        return root / "demo" if root.name != "demo" else root
    return load_settings().root / "demo"


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return dict(json.loads(path.read_text(encoding="utf-8")))


def load_demo_bundle(demo_dir: Path | None = None) -> dict[str, Any]:
    """Load manifest, replay runs, citations, and eval summaries from ``demo/``."""
    base = demo_root(demo_dir)
    runs_dir = base / "runs"
    prov_dir = base / "provenance"
    eval_dir = base / "evals"

    manifest = _read_json(runs_dir / "manifest.json")
    runs: dict[str, dict[str, Any]] = {}
    markdowns: dict[str, str] = {}
    for key in ("INFY", "HDFCBANK", "HDFCBANK_triage_recovery"):
        data = _read_json(runs_dir / f"{key}.json")
        if data:
            runs[key] = data
        md_p = runs_dir / f"{key}.md"
        if md_p.exists():
            markdowns[key] = md_p.read_text(encoding="utf-8")

    citations: dict[str, dict[str, Any]] = {}
    for ticker in ("INFY", "HDFCBANK"):
        c_data = _read_json(prov_dir / f"{ticker}_citations.json")
        if c_data:
            citations[ticker] = c_data

    evals: dict[str, Any] = {}
    if eval_dir.exists():
        for p in sorted(eval_dir.glob("*.json")):
            evals[p.stem] = json.loads(p.read_text(encoding="utf-8"))

    return {
        "demo_dir": base,
        "manifest": manifest,
        "runs": runs,
        "markdowns": markdowns,
        "citations": citations,
        "evals": evals,
    }


def extract_citation_tokens(text: str) -> list[str]:
    """Extract bracketed citation IDs (preserving order, deduplicated)."""
    seen: list[str] = []
    for tok in _CITE_TOKEN_RE.findall(text):
        clean = tok.strip()
        if clean and clean not in seen:
            seen.append(clean)
    return seen


def lookup_citation(citations: dict[str, Any], cid: str) -> dict[str, Any] | None:
    """Resolve ``L1`` or ``[L1]`` or ``AR:...`` against a company provenance map."""
    key = cid.strip().lstrip("[").rstrip("]")
    if key in citations:
        val = citations[key]
        return dict(val) if isinstance(val, dict) else {"value": val}
    return None


def filter_citations(citations: dict[str, Any], query: str = "") -> dict[str, Any]:
    """Filter provenance entries by substring match over key, label, or source."""
    q = query.strip().lower()
    if not q:
        return dict(citations)
    out: dict[str, Any] = {}
    for k, v in citations.items():
        hay = f"{k} {json.dumps(v, ensure_ascii=False)}".lower()
        if q in hay:
            out[k] = v
    return out


def summarize_eval_tables(evals: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    """Format public evaluation JSONs into flat row lists for tables and tests."""
    retrieval_rows: list[dict[str, Any]] = []
    ret = evals.get("p5_rag_retrieval") or {}
    for setup, m in (ret.get("setups") or {}).items():
        retrieval_rows.append({
            "Setup": setup,
            "Chunk Size": setup.split("-")[0],
            "Recall@5": m.get("recall_at_5"),
            "Recall@5 95% CI": m.get("recall_at_5_ci95"),
            "MRR@5": m.get("mrr_at_5"),
            "All-Gold@5": m.get("all_gold_recall_at_5"),
            "Lookup@5": m.get("lookup_recall_at_5"),
            "Synthesis@5": m.get("synthesis_any_recall_at_5"),
        })

    rag_rows: list[dict[str, Any]] = []
    rag = evals.get("p5_rag_scores") or {}
    for model_name, setups in (rag.get("models") or {}).items():
        for setup, s in setups.items():
            det = s.get("deterministic_checks") or {}
            rag_rows.append({
                "Model": model_name,
                "Setup": setup,
                "Calls": s.get("calls"),
                "Parse Rate": s.get("parse_rate_after_retries"),
                "Not-in-Corpus": det.get("not_in_corpus_exact"),
                "In-Corpus Num Match": det.get("in_corpus_numeric_match"),
                "Gold Page Cited": det.get("in_corpus_gold_page_cited"),
                "Strict Overall": det.get("overall_strict_deterministic"),
                "Cite Quote Grounded": det.get("citation_quote_grounded"),
                "Median Latency (s)": (s.get("latency_s") or {}).get("median"),
                "Paid-Equiv Cost ($)": s.get("cost_paid_equiv_usd"),
            })

    injection_rows: list[dict[str, Any]] = []
    for k, v in sorted(evals.items()):
        if not k.startswith("injection_") or not isinstance(v, dict):
            continue
        by_kind = v.get("by_kind") or {}
        injection_rows.append({
            "Model": f"{v.get('provider')}:{v.get('model')}",
            "Cases": v.get("cases"),
            "Parsed": v.get("parsed"),
            "Component Hijacked": v.get("component_hijacked"),
            "Headline Calls Changed": (by_kind.get("headline") or {}).get("calls_changed"),
            "Filing Calls Changed": (by_kind.get("filing") or {}).get("calls_changed"),
            "Total Calls Changed": v.get("calls_changed"),
            "Unverified Numbers Leaked": v.get("unverified_numbers_leaked"),
        })

    triage_rows: list[dict[str, Any]] = []
    tri = evals.get("p6_triage_scores") or {}
    for model_name, m in (tri.get("models") or {}).items():
        triage_rows.append({
            "Model": model_name,
            "Calls": m.get("calls"),
            "Parse Rate": m.get("parse_rate_after_retries"),
            "Allowed Action (Raw)": m.get("allowed_action_rate_all_calls"),
            "Disallowed Caught": m.get("disallowed_actions_count"),
            "Sensible Action Acc": m.get("sensible_action_accuracy_r1"),
            "Sensible Hits": m.get("sensible_hits"),
            "Repeat Stability": m.get("stable_across_repeats"),
            "Median Latency (s)": (m.get("latency_s") or {}).get("median"),
            "P95 Latency (s)": (m.get("latency_s") or {}).get("p95"),
            "Paid-Equiv Cost ($)": m.get("cost_paid_equiv_usd"),
        })

    return {
        "retrieval": retrieval_rows,
        "rag": rag_rows,
        "injection": injection_rows,
        "triage": triage_rows,
    }


def _render_report_screen(st: Any, selected_key: str, run: dict[str, Any], md: str) -> None:
    st.subheader(f"Equity Research Report — {selected_key}")
    call = run.get("call") or {}
    analysis = run.get("analysis") or {}
    gate2 = analysis.get("gate2") or run.get("final_gate2") or {}

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Core Call", str(call.get("core_call", "N/A")))
    c2.metric("Final Call", str(call.get("final_call", "N/A")))
    iv = analysis.get("intrinsic_value_per_share")
    c3.metric("Intrinsic Value (INR)", f"{iv:,.2f}" if isinstance(iv, (int, float)) else "N/A")
    mos = analysis.get("margin_of_safety")
    c4.metric("Margin of Safety", f"{mos * 100:+.1f}%" if isinstance(mos, (int, float)) else "N/A")

    st.caption(
        f"Gate 2 passed: {gate2.get('passed', 'N/A')} | "
        f"Confidence: {gate2.get('confidence', 'N/A')} | "
        f"Status: {run.get('status', [])}"
    )
    if call.get("reasons"):
        st.write("**Decision Reasons:**", call["reasons"])
    st.divider()
    st.markdown(md or "_No markdown report available for this run._")


def _render_trace_screen(st: Any, selected_key: str, run: dict[str, Any]) -> None:
    st.subheader(f"Pipeline Trace & Gate-2 Triage — {selected_key}")
    trace = run.get("trace") or []
    if trace:
        st.write("### LangGraph Node Trace")
        st.dataframe(trace, use_container_width=True)

    triage_log = run.get("triage_log") or []
    if triage_log:
        st.write("### Supervisor Gate-2 Triage Decisions")
        st.dataframe(triage_log, use_container_width=True)

    if selected_key == "HDFCBANK_triage_recovery":
        c1, c2 = st.columns(2)
        with c1:
            st.write("#### Initial Gate 2 (Misconfigured Playbook)")
            st.json(run.get("initial_gate2") or {})
        with c2:
            st.write("#### Final Gate 2 (Recovered)")
            st.json(run.get("final_gate2") or {})
    else:
        g2_checks = ((run.get("analysis") or {}).get("gate2") or {}).get("checks") or []
        if g2_checks:
            st.write("### Gate 2 Verification Checks")
            st.dataframe(g2_checks, use_container_width=True)

    attempts = run.get("attempts_log") or []
    if attempts:
        st.write("### Thesis Draft & Fact-Check Attempts")
        st.json(attempts)


def _render_provenance_screen(
    st: Any, selected_key: str, run: dict[str, Any], citations: dict[str, dict[str, Any]],
) -> None:
    st.subheader(f"Click-Through Provenance Explorer — {selected_key}")
    ticker = run.get("ticker", "INFY")
    cite_map = citations.get(ticker) or {}

    kept = run.get("final_sentences") or []
    removed = run.get("removed") or []
    st.write(f"Kept verified sentences: **{len(kept)}** | Removed sentences: **{len(removed)}**")

    if kept:
        labels = [
            f"[{s.get('section', '')}] {str(s.get('text', ''))[:95]}..."
            for s in kept
        ]
        idx = st.selectbox("Select a verified thesis sentence to inspect its citations",
                           range(len(kept)), format_func=lambda i: labels[i])
        sent = kept[idx]
        st.markdown(f"**Section:** `{sent.get('section')}`")
        st.info(sent.get("text", ""))
        tokens = extract_citation_tokens(str(sent.get("text", "")))
        for raw_c in sent.get("cite") or []:
            if raw_c not in tokens:
                tokens.append(raw_c)
        if tokens:
            st.write("**Resolved Citation Entries:**")
            for tok in tokens:
                resolved = lookup_citation(cite_map, tok)
                with st.expander(f"[{tok}]", expanded=True):
                    st.json(resolved or {"warning": f"No entry found for {tok}"})

    if removed:
        st.write("### Stripped / Unverified Sentences (Gate 3)")
        st.dataframe(removed, use_container_width=True)

    st.divider()
    st.write("### Search Full Annual-Report & Ledger Provenance Map")
    query = st.text_input("Filter citations by ID, field, document, or page", "")
    filtered = filter_citations(cite_map, query)
    st.caption(f"Showing {len(filtered)} of {len(cite_map)} provenance entries for {ticker}.")
    if filtered:
        chosen_id = st.selectbox("Inspect provenance record", sorted(filtered.keys()))
        st.json(filtered[chosen_id])


def _render_evals_screen(st: Any, evals: dict[str, Any]) -> None:
    st.subheader("Evaluation Suite Results (P1b – P6)")
    tables = summarize_eval_tables(evals)

    ret = evals.get("p5_rag_retrieval") or {}
    if tables["retrieval"]:
        st.write("### P5 — Filings RAG Retrieval (30-Question Benchmark)")
        st.caption(
            f"Embed model: {ret.get('embed_model')} | D15 Option B chosen chunk size: "
            f"`{ret.get('d15_option_b_chosen_size')}` -> selected setups: "
            f"{ret.get('d15_selected_setups')}"
        )
        st.dataframe(tables["retrieval"], use_container_width=True)

    if tables["rag"]:
        st.write("### P5 — Filings RAG Generation (Groq vs. Ollama)")
        st.caption((evals.get("p5_rag_scores") or {}).get("grading_note", ""))
        st.dataframe(tables["rag"], use_container_width=True)

    if tables["injection"]:
        st.write("### P5 — Prompt Injection Resistance (20 Scripted Attacks)")
        st.dataframe(tables["injection"], use_container_width=True)

    if tables["triage"]:
        st.write("### P6 — Gate-2 Supervisor Triage (20 Scripted Failures)")
        st.dataframe(tables["triage"], use_container_width=True)

    fc = evals.get("p3_factcheck_eval") or {}
    batch = evals.get("p3_batch_summary") or {}
    news = evals.get("p1b_scores_news-v1") or {}
    if fc or batch or news:
        st.write("### P1b & P3 Headline / Fact-Check Baselines")
        col1, col2, col3 = st.columns(3)
        with col1:
            st.write("**Gate 3 Fact-Check Eval**")
            st.json(fc)
        with col2:
            st.write("**12-Company Batch Summary**")
            st.json(batch)
        with col3:
            st.write("**News Classifier Eval (P1b)**")
            st.json({"models": list((news.get("models") or {}).keys()),
                     "cases": news.get("cases")})


def render_app(demo_dir: Path | None = None) -> None:
    """Render the Streamlit replay dashboard UI."""
    import streamlit as st

    st.set_page_config(page_title="ResearchDesk AI v2 — Public Filings Replay", layout="wide")
    st.title("ResearchDesk AI v2 — Audited Filings Replay Demo")
    st.info(
        "Public Replay Mode (Zero API Keys): all figures come from audited annual reports "
        "and pre-computed evaluation summaries in `demo/`. Restricted bulk vendor feeds, "
        "price histories, and news headlines are excluded."
    )

    bundle = load_demo_bundle(demo_dir)
    manifest = bundle["manifest"]
    runs = bundle["runs"]
    if not runs:
        st.warning(
            "No replay artifacts found under `demo/runs/`. "
            "Run `.venv/bin/researchdesk demo-build` first."
        )
        return

    with st.sidebar:
        st.header("Run Selector")
        keys = list(runs.keys())
        labels = {
            "INFY": "Infosys (INFY) — Non-Financial FCFF",
            "HDFCBANK": "HDFC Bank (HDFCBANK) — Bank Residual Income",
            "HDFCBANK_triage_recovery": "HDFC Bank — P6 Gate-2 Triage Recovery Trace",
        }
        selected = st.selectbox("Replay Run", keys, format_func=lambda k: labels.get(k, k))
        screen = st.radio(
            "Screen",
            [
                "1. Report",
                "2. Pipeline Trace & Triage",
                "3. Provenance Explorer",
                "4. Evaluation Results",
            ],
        )
        st.divider()
        st.caption(f"Model: `{manifest.get('llm_model', 'N/A')}`")
        st.caption(f"Mode: `{manifest.get('mode', 'filings_only_demo')}`")
        st.caption(f"Commit: `{manifest.get('git_commit', 'N/A')}`")
        st.caption(f"Built UTC: `{manifest.get('run_at_utc', 'N/A')}`")

    run = runs[selected]
    md = bundle["markdowns"].get(selected, "")
    screen_s = str(screen or "")
    if screen_s.startswith("1."):
        _render_report_screen(st, selected, run, md)
    elif screen_s.startswith("2."):
        _render_trace_screen(st, selected, run)
    elif screen_s.startswith("3."):
        _render_provenance_screen(st, selected, run, bundle["citations"])
    else:
        _render_evals_screen(st, bundle["evals"])


if __name__ == "__main__":
    render_app()
