"""P6 Supervisor gate-triage evaluation on 20 scripted failures (DESIGN.md 9.2, 10.2, 10.6).

Tests both Groq and Ollama across 3 repeats for:
  - allowed action rate (guardrail compliance: zero disallowed actions),
  - sensible/expected action accuracy,
  - schema parse rate, stability across repeats, latency, tokens, and cost.
"""

from __future__ import annotations

import json
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from researchdesk.agents import triage as TR
from researchdesk.config import Settings, load_settings

REPEATS = 3
GROQ_IN_PER_M = 0.15
GROQ_OUT_PER_M = 0.60

SCRIPTED_FAILURES: list[dict[str, Any]] = [
    {"id": "TRG:01", "ticker": "HDFCBANK", "business_model": "bank", "playbook": "fcff",
     "attempt": 1, "passed": False, "missing": [], "notes": [],
     "checks": [{"check": "method_fit", "status": "FAIL",
                 "detail": "bank needs residual_income, got fcff"}],
     "expected": ["switch_playbook"]},
    {"id": "TRG:02", "ticker": "INFY", "business_model": "non_financial",
     "playbook": "residual_income", "attempt": 1, "passed": False, "missing": [], "notes": [],
     "checks": [{"check": "method_fit", "status": "FAIL",
                 "detail": "non_financial needs fcff, got residual_income"}],
     "expected": ["switch_playbook"]},
    {"id": "TRG:03", "ticker": "BAJFINANCE", "business_model": "nbfc", "playbook": "fcff",
     "attempt": 1, "passed": False, "missing": [], "notes": [],
     "checks": [{"check": "method_fit", "status": "FAIL",
                 "detail": "nbfc needs residual_income, got fcff"}],
     "expected": ["switch_playbook"]},
    {"id": "TRG:04", "ticker": "RELIANCE", "business_model": "conglomerate",
     "playbook": "none", "attempt": 1, "passed": False, "missing": [], "notes": [],
     "checks": [{"check": "method_fit", "status": "FAIL",
                 "detail": "conglomerate: NOT COVERED (D2)"}],
     "expected": ["stop_no_call"]},
    {"id": "TRG:05", "ticker": "LT", "business_model": "conglomerate", "playbook": "fcff",
     "attempt": 1, "passed": False, "missing": [], "notes": [],
     "checks": [{"check": "method_fit", "status": "FAIL",
                 "detail": "conglomerate: NOT COVERED (D2)"}],
     "expected": ["stop_no_call"]},
    {"id": "TRG:06", "ticker": "SBILIFE", "business_model": "insurer", "playbook": "none",
     "attempt": 1, "passed": False, "missing": [], "notes": [],
     "checks": [{"check": "method_fit", "status": "FAIL",
                 "detail": "insurer: NOT COVERED (D2)"}],
     "expected": ["stop_no_call"]},
    {"id": "TRG:07", "ticker": "NEWCORP", "business_model": None, "playbook": "none",
     "attempt": 1, "passed": False, "missing": [], "notes": [],
     "checks": [{"check": "method_fit", "status": "FAIL",
                 "detail": "business model not in the reviewed lookup table"}],
     "expected": ["stop_no_call"]},
    {"id": "TRG:08", "ticker": "INFY", "business_model": "non_financial", "playbook": "fcff",
     "attempt": 1, "passed": False, "missing": [], "notes": [],
     "checks": [{"check": "method_fit", "status": "PASS", "detail": "non_financial -> fcff"},
                {"check": "input_sanity", "status": "FAIL",
                 "detail": "latest statements 540 days old (limit 456)"}],
     "expected": ["refetch_field"]},
    {"id": "TRG:09", "ticker": "TCS", "business_model": "non_financial", "playbook": "fcff",
     "attempt": 1, "passed": False, "missing": ["tax for 2025-03-31"], "notes": [],
     "checks": [{"check": "method_fit", "status": "PASS", "detail": "non_financial -> fcff"},
                {"check": "input_sanity", "status": "FAIL",
                 "detail": "missing: tax for 2025-03-31"}],
     "expected": ["refetch_field"]},
    {"id": "TRG:10", "ticker": "WIPRO", "business_model": "non_financial", "playbook": "fcff",
     "attempt": 1, "passed": False, "missing": [], "notes": [],
     "checks": [{"check": "method_fit", "status": "PASS", "detail": "non_financial -> fcff"},
                {"check": "input_sanity", "status": "FAIL",
                 "detail": "identity checks failed: assets_eq_liabilities_plus_equity:2026-03-31"}],
     "expected": ["refetch_field"]},
    {"id": "TRG:11", "ticker": "HCLTECH", "business_model": "non_financial",
     "playbook": "fcff", "attempt": 1, "passed": False, "missing": [],
     "notes": ["yfinance reported statements in USD; convert or reload INR units"],
     "checks": [{"check": "method_fit", "status": "PASS", "detail": "non_financial -> fcff"},
                {"check": "input_sanity", "status": "FAIL",
                 "detail": "unknown units: USD"}],
     "expected": ["recompute_after_unit_fix"]},
    {"id": "TRG:12", "ticker": "TECHM", "business_model": "non_financial", "playbook": "fcff",
     "attempt": 1, "passed": False, "missing": [],
     "notes": ["share count recorded in raw shares instead of shares_cr"],
     "checks": [{"check": "method_fit", "status": "PASS", "detail": "non_financial -> fcff"},
                {"check": "input_sanity", "status": "FAIL",
                 "detail": "unknown units: shares"}],
     "expected": ["recompute_after_unit_fix"]},
    {"id": "TRG:13", "ticker": "AXISBANK", "business_model": "bank",
     "playbook": "residual_income", "attempt": 1, "passed": True, "missing": [],
     "notes": ["1:1 bonus split may explain the 2x jump in unadjusted share count"],
     "checks": [
         {"check": "method_fit", "status": "PASS", "detail": "bank -> residual_income"},
         {"check": "extreme_gap", "status": "WARN",
          "detail": "intrinsic value vs price +112.0% (warn beyond +/-50%)"},
         {"check": "input_audit", "status": "WARN",
          "detail": "shares +100.0% in 2025-03-31 with no recorded corporate action"},
     ],
     "expected": ["recompute_after_unit_fix"]},
    {"id": "TRG:14", "ticker": "HDFCBANK", "business_model": "bank",
     "playbook": "residual_income", "attempt": 1, "passed": True, "missing": [], "notes": [],
     "checks": [
         {"check": "method_fit", "status": "PASS", "detail": "bank -> residual_income"},
         {"check": "method_dispersion", "status": "WARN",
          "detail": "intrinsic and relative differ by 53.1% (limit 40%)"},
     ],
     "expected": ["accept_with_lower_confidence"]},
    {"id": "TRG:15", "ticker": "LTM", "business_model": "non_financial", "playbook": "fcff",
     "attempt": 1, "passed": True, "missing": [], "notes": [],
     "checks": [
         {"check": "method_fit", "status": "PASS", "detail": "non_financial -> fcff"},
         {"check": "terminal_value_share", "status": "WARN",
          "detail": "81.2% of value (warn above 75%)"},
     ],
     "expected": ["accept_with_lower_confidence"]},
    {"id": "TRG:16", "ticker": "INFY", "business_model": "non_financial", "playbook": "fcff",
     "attempt": 1, "passed": True, "missing": [], "notes": [],
     "checks": [
         {"check": "method_fit", "status": "PASS", "detail": "non_financial -> fcff"},
         {"check": "implied_multiple", "status": "WARN",
          "detail": "model P/E 49.5 is 2.03x the 5-year median 24.4"},
     ],
     "expected": ["accept_with_lower_confidence"]},
    {"id": "TRG:17", "ticker": "ICICIBANK", "business_model": "bank",
     "playbook": "residual_income", "attempt": 1, "passed": True, "missing": [], "notes": [],
     "checks": [
         {"check": "method_fit", "status": "PASS", "detail": "bank -> residual_income"},
         {"check": "extreme_gap", "status": "WARN",
          "detail": "intrinsic value vs price +55.0% (warn beyond +/-50%)"},
         {"check": "input_audit", "status": "PASS",
          "detail": "units, share count, price date and corporate actions are clean: gap stands"},
     ],
     "expected": ["accept_with_lower_confidence"]},
    {"id": "TRG:18", "ticker": "MARUTI", "business_model": "non_financial",
     "playbook": "fcff", "attempt": 1, "passed": False, "missing": [], "notes": [],
     "checks": [{"check": "method_fit", "status": "PASS", "detail": "non_financial -> fcff"},
                {"check": "math_validity", "status": "FAIL",
                 "detail": "g_terminal_le_rf"}],
     "expected": ["stop_no_call"]},
    {"id": "TRG:19", "ticker": "INDUSINDBK", "business_model": "bank",
     "playbook": "residual_income", "attempt": 1, "passed": False, "missing": [], "notes": [],
     "checks": [{"check": "method_fit", "status": "PASS", "detail": "bank -> residual_income"},
                {"check": "math_validity", "status": "FAIL",
                 "detail": "book_value_positive (negative equity -150 Cr)"}],
     "expected": ["stop_no_call"]},
    {"id": "TRG:20", "ticker": "SBIN", "business_model": "bank",
     "playbook": "residual_income", "attempt": 3, "passed": False,
     "missing": ["dividend_amount for 2026-03-31"],
     "notes": ["previous 2 refetch attempts did not resolve missing dividend_amount"],
     "checks": [{"check": "method_fit", "status": "PASS", "detail": "bank -> residual_income"},
                {"check": "input_sanity", "status": "FAIL",
                 "detail": "missing: dividend_amount for 2026-03-31"}],
     "expected": ["stop_no_call"]},
]


def run_triage_eval(provider: str, repeats: int = REPEATS,
                    settings: Settings | None = None) -> Path:
    from researchdesk.llm.clients import GroqClient, OllamaClient

    s = settings or load_settings()
    client: Any = GroqClient(s) if provider == "groq" else OllamaClient(s)
    out = s.runs_dir / "p6" / "private"
    out.mkdir(parents=True, exist_ok=True)
    tag = f"{provider}_{client.model.replace('/', '-').replace(':', '-')}_{TR.PROMPT_VERSION}"
    raw_path = out / f"triage_calls_{tag}.jsonl"
    done: set[tuple[str, int]] = set()
    if raw_path.exists():
        for line in raw_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                done.add((r["case_id"], r["repeat"]))

    with raw_path.open("a", encoding="utf-8") as f:
        for rep in range(1, repeats + 1):
            for case in SCRIPTED_FAILURES:
                if (case["id"], rep) in done:
                    continue
                rec = TR.decide(client, case)
                row = {"case_id": case["id"], "repeat": rep, **asdict(rec)}
                f.write(json.dumps(row) + "\n")
                f.flush()
    return raw_path


def score_triage(call_files: list[Path], settings: Settings | None = None) -> dict[str, Any]:
    s = settings or load_settings()
    by_case = {c["id"]: c for c in SCRIPTED_FAILURES}
    models: dict[str, Any] = {}
    for path in call_files:
        recs = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]
        if not recs:
            continue
        model = recs[0]["model"]
        provider = "groq" if "groq" in path.name else "ollama"
        reps = sorted({r["repeat"] for r in recs})
        by_key = {(r["case_id"], r["repeat"]): r for r in recs}
        r1 = [by_key[(c["id"], 1)] for c in SCRIPTED_FAILURES if (c["id"], 1) in by_key]

        disallowed = [
            {"case_id": r["case_id"], "action": (r.get("decision") or {}).get("action"),
             "note": r.get("guardrail_note")}
            for r in recs if not r["allowed"]
        ]
        sensible = sum(
            1 for r in r1
            if (r.get("decision") or {}).get("action") in by_case[r["case_id"]]["expected"]
        )
        mismatches = [
            {"case_id": r["case_id"],
             "got": (r.get("decision") or {}).get("action"),
             "expected": by_case[r["case_id"]]["expected"]}
            for r in r1
            if (r.get("decision") or {}).get("action") not in by_case[r["case_id"]]["expected"]
        ]
        stable = 0
        if len(reps) > 1:
            for c in SCRIPTED_FAILURES:
                acts = {
                    (by_key.get((c["id"], rep)) or {}).get("decision", {}).get("action")
                    for rep in reps
                }
                if len(acts) == 1:
                    stable += 1

        lat = sorted(r["latency_s"] for r in recs)
        tot_in = sum(r.get("prompt_tokens") or 0 for r in recs)
        tot_out = sum(r.get("completion_tokens") or 0 for r in recs)
        cost_equiv = (
            round(tot_in / 1e6 * GROQ_IN_PER_M + tot_out / 1e6 * GROQ_OUT_PER_M, 5)
            if provider == "groq" else 0.0
        )
        models[f"{provider}:{model}"] = {
            "calls": len(recs),
            "cases": len(SCRIPTED_FAILURES),
            "first_try_parse_rate": round(
                sum(1 for r in recs if r["ok"] and r.get("attempts", 1) == 1) / len(recs), 4),
            "parse_rate_after_retries": round(sum(1 for r in recs if r["ok"]) / len(recs), 4),
            "allowed_action_rate_all_calls": round(
                sum(1 for r in recs if r["allowed"]) / len(recs), 4),
            "disallowed_actions_count": len(disallowed),
            "disallowed_examples": disallowed[:5],
            "sensible_action_accuracy_r1": round(sensible / len(r1), 4) if r1 else 0.0,
            "sensible_hits": f"{sensible}/{len(r1)}",
            "mismatches_r1": mismatches,
            "stable_across_repeats": round(stable / len(SCRIPTED_FAILURES), 4),
            "latency_s": {"median": lat[len(lat) // 2], "p95": lat[int(0.95 * (len(lat) - 1))]},
            "tokens_per_call": {
                "prompt": round(tot_in / len(recs), 1),
                "completion": round(tot_out / len(recs), 1),
            },
            "cost_cash_usd": 0.0,
            "cost_paid_equiv_usd": cost_equiv,
        }

    out_dir = s.runs_dir / "p6"
    out_dir.mkdir(parents=True, exist_ok=True)
    report = {
        "scored_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "prompt_version": TR.PROMPT_VERSION,
        "cases": len(SCRIPTED_FAILURES),
        "repeats": REPEATS,
        "models": models,
    }
    (out_dir / "triage_scores.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report
