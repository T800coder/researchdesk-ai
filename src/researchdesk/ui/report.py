"""Produce one report: run the graph for a company from a recorded batch, then render.

Outputs (per run):
    runs/p3/private/report_<TICKER>_<stamp>.md     the report (numbers derive from
                                                   licensed data: git-ignored)
    runs/p3/private/report_<TICKER>_<stamp>.json   state: call, ledger, thesis, checks
    runs/p3/report_<TICKER>.summary.json           public: call, gates, fact-check
                                                   counts, LLM calls, tokens, trace
                                                   timings, manifest. No values.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from researchdesk.agents import factcheck as FC
from researchdesk.agents import thesis as TH
from researchdesk.agents.ledger import Ledger
from researchdesk.analytics.run import git_commit, sha256
from researchdesk.config import Settings
from researchdesk.data.curated import bank_metrics
from researchdesk.graph.build import LLM_BUDGET, build_graph
from researchdesk.universe import HEADLINE_COMPANIES

SECTION_TITLES = {"summary": "Summary", "valuation": "Valuation",
                  "quality_and_risk": "Quality and risk", "news": "News"}


def initial_state(batch: dict[str, Any], ticker: str, settings: Settings) -> dict[str, Any]:
    a = batch["analyses"][ticker]
    return {"ticker": ticker, "company": HEADLINE_COMPANIES.get(ticker, ticker),
            "analysis": a, "signals": batch["signals"][ticker],
            "core": batch["calls"][ticker], "scenarios": a.get("scenarios"),
            "cited": bank_metrics(settings.data_curated / "bank_metrics.csv", ticker),
            "trace": []}


def cached_news(settings: Settings, ticker: str) -> dict[str, Any] | None:
    """The News agent's result from the latest private report for this ticker, if any.

    Reusing it avoids classifying the same headlines twice within the provider's daily
    token limit. The reused result keeps its own fetch time and is marked as reused.
    """
    for p in sorted((settings.runs_dir / "p3" / "private").glob(f"report_{ticker}_*.json"),
                    reverse=True):
        n = json.loads(p.read_text()).get("news")
        if n:
            return {**n, "llm_calls": 0, "tokens": 0,
                    "meta": {**n["meta"], "reused_from": p.name}}
    return None


def run_report(settings: Settings, batch: dict[str, Any], ticker: str, llm: Any,
               news_client: Any | None, reuse_news: bool = False) -> dict[str, Any]:
    cached = cached_news(settings, ticker) if reuse_news else None
    fetcher = (lambda c, t, q, d: cached) if cached else None
    graph = build_graph(llm, news_client, fetcher)
    final: dict[str, Any] = graph.invoke(initial_state(batch, ticker, settings))
    return final


_PAREN = re.compile(r"\s*\(([^()]*)\)")


def clean(text: str, L: Ledger | None) -> str:
    """Remove parentheses that hold only evidence IDs (or their key names): the IDs are
    shown in brackets after the sentence. Display only; the gate checked the raw text."""
    if L is None:
        return text
    ids = list(L.entries)

    def is_ref(tok: str) -> bool:
        tok = re.sub(r"^cite\s+", "", tok.strip(), flags=re.I)
        return bool(tok) and (tok in ids or any(i.endswith(":" + tok) for i in ids))

    def sub(m: re.Match[str]) -> str:
        toks = [t for t in m.group(1).split(",") if t.strip()]
        return "" if toks and all(is_ref(t) for t in toks) else m.group(0)
    return _PAREN.sub(sub, text)


def fmt_pct(v: float | None) -> str:
    return "n/a" if v is None else f"{v * 100:+.1f}%"


def render_markdown(st: dict[str, Any], batch: dict[str, Any]) -> str:
    t = st["ticker"]
    call = st.get("call") or {}
    a = st["analysis"]
    L: Ledger | None = st.get("ledger")
    lines = [f"# {st['company']} ({t}): {call.get('final_call', 'NO CALL')}", ""]
    lines += [f"Valuation date {a['valuation_date']}. Report run "
              f"{datetime.now(timezone.utc).date().isoformat()}. "
              "Every number below is from the evidence ledger at the end; the thesis "
              "sentences passed the fact-check gate.", ""]
    if st.get("status"):
        lines += ["**Run status:** " + "; ".join(st["status"]), ""]
    lines += ["## The call", "", "| | |", "|---|---|",
              f"| Core call (deterministic engine) | {call.get('core_call')} |",
              f"| Final call (after overlays) | {call.get('final_call')} |"]
    if call.get("final_call") != "NO CALL" and call.get("price"):
        rng = call.get("range") or {}
        lines += [f"| Price | Rs {call['price']:,.2f} |",
                  f"| Target price (70% intrinsic, 30% relative) | Rs "
                  f"{call['target_price']:,.2f} |",
                  f"| Expected 12-month return | {fmt_pct(call['expected_return_12m'])} |",
                  "| Bear / base / bull value | " + " / ".join(
                      f"Rs {rng[k]:,.0f}" for k in ("bear", "base", "bull") if k in rng)
                  + " |",
                  f"| Composite C, rank | {call['C']:+.3f}, {call['rank']} of "
                  f"{call['universe_size']} |",
                  f"| Confidence K, conviction | {call['K']:.2f}, {call['conviction']:.3f} |"]
    lines += ["", "**Why:** " + " ".join(call.get("reasons", []) or
                                        st["core"].get("reasons", []))]
    if call.get("overlays"):
        lines += ["", "**Overlays applied:** " + "; ".join(call["overlays"])]
    if call.get("top_signals"):
        lines += ["", "**Largest contributions to C:** " + ", ".join(
            f"{x['signal']} {x['contribution']:+.3f}" for x in call["top_signals"])]
    sentences = st.get("final_sentences") or []
    if sentences:
        lines += ["", "## Thesis", ""]
        for sec in TH.SECTIONS:
            rows = [r for r in sentences if r["section"] == sec]
            if rows:
                lines += [f"### {SECTION_TITLES[sec]}", ""]
                lines += [" ".join(f"{clean(r['text'], L)} [{'; '.join(r['cite'])}]"
                                   for r in rows), ""]
    if st.get("removed"):
        lines += ["**Removed by the fact-check gate:** "
                  f"{len(st['removed'])} sentence(s); listed in the run JSON.", ""]
    if st.get("triage_log"):
        lines += ["## Supervisor triage (Gate 2)", "",
                  "| Attempt | Action | Target | Allowed | Reason |", "|---|---|---|---|---|"]
        lines += [
            f"| {x['attempt']} | {x['action']} | {x.get('target', '')} | "
            f"{x.get('allowed')} | {x.get('reason', '')} |"
            for x in st["triage_log"]
        ] + [""]
    if call.get("what_would_change_the_call"):
        lines += ["## What would change the call (computed)", ""]
        lines += [f"- {x}" for x in call["what_would_change_the_call"]] + [""]
    gate = a.get("gate2", {})
    lines += ["## Gate 2, Valuation Tester", "", "| Check | Result | Detail |",
              "|---|---|---|"]
    lines += [f"| {c['check']} | {c['status']} | {c['detail']} |"
              for c in gate.get("checks", [])]
    pillars = a.get("risk_pillars", {})
    lines += ["", "## Risk pillars (0 low to 100 high)", "", "| Pillar | Score |", "|---|---|"]
    for k, p in pillars.items():
        sc = p.get("score")
        lines.append(f"| {k.replace('_', ' ')} | "
                     f"{'not available' if sc is None else f'{sc:.1f}'} |")
    lines += ["", "Veto flags: " + (", ".join(a.get("veto_flags", [])) or "none") +
              ". Unchecked: " + "; ".join(a.get("unchecked_vetoes", [])) + ".", ""]
    missing = a.get("inputs", {}).get("missing", [])
    notes = a.get("inputs", {}).get("notes", [])
    if missing or notes:
        lines += ["## Limitations stated by the run", ""]
        lines += [f"- Missing: {m}" for m in missing] + [f"- {n}" for n in notes] + [""]
    if L is not None:
        lines += ["## Evidence ledger", "", "| ID | Item | Value | Source |",
                  "|---|---|---|---|"]
        lines += [f"| {e.id} | {e.label} | {e.display()} | {e.source} |"
                  for e in L.entries.values()]
    lines += ["", f"_Batch run {batch['run_at_utc']} at commit {batch['git_commit']}._", ""]
    return "\n".join(lines)


def write_report(settings: Settings, st: dict[str, Any], batch: dict[str, Any],
                 batch_path: Path) -> tuple[Path, Path, Path]:
    t = st["ticker"]
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    priv = settings.runs_dir / "p3" / "private"
    priv.mkdir(parents=True, exist_ok=True)
    md = priv / f"report_{t}_{stamp}.md"
    md.write_text(render_markdown(st, batch), encoding="utf-8")
    L: Ledger | None = st.get("ledger")
    js = priv / f"report_{t}_{stamp}.json"
    js.write_text(json.dumps({k: v for k, v in st.items() if k not in ("ledger", "analysis")}
                             | {"ledger": [asdict(e) for e in L.entries.values()] if L else []},
                             indent=1, default=str), encoding="utf-8")
    chk = st.get("check") or {}
    rows = chk.get("sentences", [])
    kept = st.get("final_sentences") or []
    recheck = FC.check([(r["text"], r["cite"]) for r in kept], L) if L and kept else None
    unverified = 0 if recheck is None else sum(len(x.problems) for x in recheck.sentences)
    llm_names = {"thesis_model": (st.get("draft") or {}).get("model"),
                 "thesis_prompt": TH.PROMPT_VERSION,
                 "news_prompt": (st.get("news") or {}).get("prompt_version")}
    summary = {
        "ticker": t, "core_call": (st.get("call") or {}).get("core_call"),
        "final_call": (st.get("call") or {}).get("final_call"),
        "overlays": (st.get("call") or {}).get("overlays", []),
        "status": st.get("status", []),
        "gate2_passed": st["analysis"].get("gate2", {}).get("passed"),
        "gate2_checks": {c["check"]: c["status"]
                         for c in st["analysis"].get("gate2", {}).get("checks", [])},
        "factcheck": {"attempts": st.get("thesis_attempts", 0),
                      "per_attempt": [{"attempt": x["attempt"], "parsed": x["parsed"],
                                       "passed": x.get("passed"),
                                       "sentences": x.get("sentences"),
                                       "missing_sections": x.get("missing_sections", []),
                                       "failed": len(x.get("failed", []))}
                                      for x in st.get("attempts_log", [])],
                      "last_draft_passed": chk.get("passed"),
                      "sentences_in_last_draft": len(rows),
                      "numbers_checked_last_draft": chk.get("numbers_checked", 0),
                      "sentences_kept": len(st.get("final_sentences") or []),
                      "sentences_removed": len(st.get("removed") or []),
                      "missing_sections_final": (st.get("best_check") or {}).get(
                          "missing_sections", []),
                      "numbers_in_report_thesis": 0 if recheck is None
                      else recheck.numbers_checked(),
                      "unverified_numbers_in_report": unverified},
        "ledger_entries": len(L.entries) if L else 0,
        "triage_log": st.get("triage_log", []),
        "news": None if not st.get("news") else {
            "reused_from": st["news"]["meta"].get("reused_from"),
            "headlines": len(st["news"]["items"]),
            "about_company": st["news"]["subject_count"],
            "unclassified": st["news"]["unclassified"],
            "overlay_triggered": st["news"]["overlay_triggered"]},
        "llm": {"calls": st.get("llm_calls", 0), "budget": LLM_BUDGET,
                "tokens": st.get("tokens", 0), **llm_names},
        "trace": [{"node": x["node"], "seconds": x["seconds"]} for x in st.get("trace", [])],
        "manifest": {"run_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                     "git_commit": git_commit(settings.root),
                     "batch_file": batch_path.name, "batch_sha256": sha256(batch_path)},
    }
    pub = settings.runs_dir / "p3" / f"report_{t}.summary.json"
    pub.write_text(json.dumps(summary, indent=1), encoding="utf-8")
    return md, js, pub
