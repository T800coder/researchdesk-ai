"""Batch layer: value every company in the covered universe, then compute the signals
table and the core calls (DESIGN.md 5, 8). Deterministic: no network, no LLM.

The universe is every ticker in data/curated/peers.csv. Results with numbers go to
runs/p3/private/ (derived from licensed data); a public summary lists only calls, ranks,
gate results and data completeness.
"""

from __future__ import annotations

import csv
import json
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from researchdesk.analytics import momentum
from researchdesk.analytics.run import git_commit, value_company
from researchdesk.config import Settings
from researchdesk.decision import engine
from researchdesk.decision.signals import Signals, from_analysis


def universe(settings: Settings) -> list[str]:
    with (settings.data_curated / "peers.csv").open(newline="") as f:
        return [r["ticker"] for r in csv.DictReader(f)]


def run_batch(settings: Settings) -> dict[str, Any]:
    analyses: dict[str, dict[str, Any]] = {}
    errors: dict[str, str] = {}
    for t in universe(settings):
        try:
            analyses[t] = value_company(settings, t)
        except Exception as e:  # noqa: BLE001 - recorded per company, never hidden
            errors[t] = f"{type(e).__name__}: {e}"
    raw = {t: a["momentum_raw"] for t, a in analyses.items()
           if a.get("momentum_raw") is not None}
    m = momentum.m_signals(raw) if len(raw) >= 3 else {}
    sig: dict[str, Signals] = {t: from_analysis(a, m.get(t)) for t, a in analyses.items()}
    calls = engine.core_calls(sig)
    dates = sorted({a["valuation_date"] for a in analyses.values()})
    return {
        "run_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "git_commit": git_commit(settings.root),
        "valuation_dates": dates,
        "universe": universe(settings),
        "errors": errors,
        "momentum_raw": raw,
        "signals": {t: asdict(s) for t, s in sig.items()},
        "calls": {t: asdict(c) for t, c in calls.items()},
        "analyses": analyses,
    }


def write_batch(settings: Settings, b: dict[str, Any]) -> tuple[Path, Path]:
    stamp = b["run_at_utc"].replace(":", "").replace("-", "")[:15]
    priv = settings.runs_dir / "p3" / "private"
    priv.mkdir(parents=True, exist_ok=True)
    full = priv / f"batch_{stamp}.json"
    full.write_text(json.dumps(b, indent=1, default=str), encoding="utf-8")
    public = settings.runs_dir / "p3" / "batch_summary.json"
    public.write_text(json.dumps({
        "run_at_utc": b["run_at_utc"], "git_commit": b["git_commit"],
        "valuation_dates": b["valuation_dates"], "errors": b["errors"],
        "companies": {t: {"core_call": c["core"], "rank": c["rank"],
                          "universe_size": c["universe_size"],
                          "gate2_passed": b["signals"][t]["gate_passed"],
                          "data_completeness": round(b["signals"][t]["completeness"], 2),
                          "missing": b["signals"][t]["missing"],
                          "reasons_without_numbers": [r for r in c["reasons"]
                                                      if not any(ch.isdigit() for ch in r)]}
                      for t, c in b["calls"].items()},
        "note": "Values, prices and signal levels are in runs/p3/private (derived from "
                "licensed data, not committed). Calls and ranks are this system's output.",
    }, indent=1), encoding="utf-8")
    return full, public
