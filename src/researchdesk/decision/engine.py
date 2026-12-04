"""Core call (DESIGN.md 8.2), live overlays (8.3) and the call output (8.4).

    C = 0.45 V + 0.25 Q + 0.15 M - 0.15 R          (a missing signal counts as 0)

Rules, applied in order:
  1. Gate 2 FAIL, data completeness below 70%, or business model not covered: NO CALL
  2. Any veto flag: BUY is not allowed; SELL if C < 0, otherwise HOLD
  3. C in the top fifth of the covered universe, MoS >= +10% and K >= 0.6: BUY
  4. C in the bottom fifth and MoS <= -10%: SELL
  5. Otherwise: HOLD

The weights and thresholds are priors fixed in the design before any backtest. Overlays
can only make a call more conservative (BUY -> HOLD); they never create a call.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

from researchdesk.decision.signals import Signals

WEIGHTS = {"V": 0.45, "Q": 0.25, "M": 0.15, "R": -0.15}
MIN_COMPLETENESS = 0.70
FIFTH = 0.20
MOS_BUY = 0.10
MOS_SELL = -0.10
K_BUY = 0.60


@dataclass
class Call:
    ticker: str
    core: str
    final: str
    C: float | None
    rank: int | None = None
    universe_size: int = 0
    reasons: list[str] = field(default_factory=list)
    overlays: list[str] = field(default_factory=list)
    contributions: dict[str, float] = field(default_factory=dict)
    conviction: float | None = None


def composite(s: Signals) -> tuple[float, dict[str, float]]:
    contrib = {k: w * (getattr(s, k) or 0.0) for k, w in WEIGHTS.items()}
    return sum(contrib.values()), contrib


def fifth_size(n: int) -> int:
    """Number of names in a fifth of the universe, at least one."""
    return max(1, math.ceil(FIFTH * n))


def core_calls(universe: dict[str, Signals]) -> dict[str, Call]:
    covered = {t: s for t, s in universe.items()
               if s.covered and s.gate_passed and s.completeness >= MIN_COMPLETENESS}
    scored = {t: composite(s) for t, s in covered.items()}
    order = sorted(scored, key=lambda t: scored[t][0], reverse=True)
    n, k = len(order), fifth_size(len(order))
    calls: dict[str, Call] = {}
    for t, s in universe.items():
        if t not in covered:
            why = []
            if not s.covered:
                why.append("business model not covered")
            if not s.gate_passed:
                why.append("Gate 2 failed")
            if s.completeness < MIN_COMPLETENESS:
                why.append(f"data completeness {s.completeness:.0%} below 70%")
            calls[t] = Call(t, "NO CALL", "NO CALL", None, reasons=why)
            continue
        c, contrib = scored[t]
        rank = order.index(t) + 1
        top, bottom = rank <= k, rank > n - k
        mos = s.mos if s.mos is not None else 0.0
        K = s.K or 0.0
        reasons = [f"C = {c:+.3f}, rank {rank} of {n} (a fifth is {k})"]
        if s.vetoes:
            core = "SELL" if c < 0 else "HOLD"
            reasons.append("veto: " + "; ".join(s.vetoes))
        elif top and mos >= MOS_BUY and K >= K_BUY:
            core = "BUY"
            reasons.append(f"top fifth, MoS {mos:+.1%} >= +10%, K {K:.2f} >= 0.60")
        elif bottom and mos <= MOS_SELL:
            core = "SELL"
            reasons.append(f"bottom fifth, MoS {mos:+.1%} <= -10%")
        else:
            core = "HOLD"
            if top:
                reasons.append(f"top fifth but MoS {mos:+.1%} or K {K:.2f} short of the "
                               "BUY bar")
            elif bottom:
                reasons.append(f"bottom fifth but MoS {mos:+.1%} above -10%")
            else:
                reasons.append("not in the top or bottom fifth")
        calls[t] = Call(t, core, core, c, rank, n, reasons, [], contrib,
                        abs(c) * K)
    return calls


def apply_overlays(call: Call, max_materiality_negative_30d: bool,
                   unresolved_bear_point: bool = False) -> Call:
    """Conservative live overlays (DESIGN 8.3). Only BUY can change, and only to HOLD."""
    if call.core == "BUY" and max_materiality_negative_30d:
        call.final = "HOLD"
        call.overlays.append("event overlay: a company-specific negative event of the "
                             "highest materiality in the last 30 days")
    if call.final == "BUY" and unresolved_bear_point:
        call.final = "HOLD"
        call.overlays.append("unresolved bear point")
    return call


def call_output(call: Call, s: Signals, scenarios: dict[str, float] | None
                ) -> dict[str, Any]:
    """The fields DESIGN 8.4 asks for, plus what would change the call."""
    top3 = sorted(call.contributions.items(), key=lambda kv: abs(kv[1]), reverse=True)[:3]
    out: dict[str, Any] = {
        "ticker": call.ticker, "core_call": call.core, "final_call": call.final,
        "C": call.C, "rank": call.rank, "universe_size": call.universe_size,
        "target_price": s.blended, "price": s.price,
        "expected_return_12m": None if not s.blended or not s.price
        else s.blended / s.price - 1.0,
        "range": scenarios, "conviction": call.conviction, "K": s.K,
        "top_signals": [{"signal": k, "contribution": v} for k, v in top3],
        "signals": {"V": s.V, "Q": s.Q, "M": s.M, "R": s.R, "MoS": s.mos},
        "reasons": call.reasons, "overlays": call.overlays,
    }
    changes: list[str] = []
    if s.blended and s.price:
        buy_px, sell_px = s.blended / (1 + MOS_BUY), s.blended / (1 + MOS_SELL)
        if call.core == "BUY":
            changes.append(f"BUY lapses if the price rises above {buy_px:,.2f} (MoS below "
                           "+10%), if C leaves the top fifth, or if K falls below 0.60")
        if call.core == "SELL":
            changes.append(f"SELL lapses if the price falls below {sell_px:,.2f} (MoS above "
                           "-10%) or if C leaves the bottom fifth")
        if call.core in ("HOLD", "SELL"):
            changes.append(f"BUY needs the price at or below {buy_px:,.2f} (MoS +10% or "
                           "more), C in the top fifth and K of 0.60 or more")
        if call.core in ("HOLD", "BUY"):
            changes.append(f"SELL needs the price at or above {sell_px:,.2f} (MoS -10% or "
                           "less) and C in the bottom fifth")
    if s.K is not None and s.K < K_BUY:
        changes.append(f"BUY is blocked while K is below 0.60 (now {s.K:.2f})")
    if s.vetoes:
        changes.append("BUY is blocked while a veto flag stands: " + "; ".join(s.vetoes))
    out["what_would_change_the_call"] = changes
    return out
