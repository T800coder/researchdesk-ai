"""Signals for the decision engine (DESIGN.md 8.1). Every signal is computed from the
recorded analytics of one company; no LLM output is read here.

    V  valuation   clip(MoS / 0.30, -1, 1), MoS = blended / price - 1,
                   blended = 0.70 * intrinsic + 0.30 * relative
    Q  quality     from analytics.quality (non-financials: F-score and ROIC - WACC;
                   banks: ROA, GNPA trend, capital buffer)
    M  momentum    cross-sectional z-score of 12-1 month return, clipped at 2, halved
    R  risk        mean of the available risk pillar scores / 100 (pillars 1 to 3: the
                   tested engine uses the same pillars live and in the backtest; the event
                   pillar acts only through the conservative overlay, DESIGN 8.3)
    K  confidence  mean of four parts:
                     data completeness   share of the checklist below that is present
                     method agreement    1 - min(dispersion / 0.40, 1)
                     tester              1 if Gate 2 has no warning, 0.5 if it has one
                     evidence coverage   share of the three risk pillars that are scored
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

W_INTRINSIC = 0.70
V_SCALE = 0.30
DISPERSION_LIMIT = 0.40
CORE_PILLARS = ("market", "balance_sheet", "earnings_quality")

# The data checklist behind "data completeness". Each entry is one expected input.
CHECKLIST = ("price", "beta", "ke", "intrinsic", "relative", "quality", "momentum",
             "pillar:market", "pillar:balance_sheet", "pillar:earnings_quality")


def clip(x: float, lo: float = -1.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, x))


@dataclass
class Signals:
    ticker: str
    covered: bool
    price: float | None = None
    intrinsic: float | None = None
    relative: float | None = None
    blended: float | None = None
    mos: float | None = None
    V: float | None = None
    Q: float | None = None
    M: float | None = None
    R: float | None = None
    K: float | None = None
    k_parts: dict[str, float] = field(default_factory=dict)
    completeness: float = 0.0
    missing: list[str] = field(default_factory=list)
    gate_passed: bool = False
    vetoes: list[str] = field(default_factory=list)


def from_analysis(a: dict[str, Any], m_signal: float | None) -> Signals:
    """Signals for one company from its recorded valuation run (analytics.run output)."""
    bm_ok = a.get("business_model") in ("non_financial", "bank", "nbfc")
    s = Signals(a["ticker"], covered=bm_ok)
    items = {k: v["value"] for k, v in a.get("inputs", {}).get("items", {}).items()}
    s.price = items.get("price")
    s.intrinsic = a.get("intrinsic_value_per_share")
    s.relative = (a.get("relative") or {}).get("value_per_share")
    s.gate_passed = bool(a.get("gate2", {}).get("passed"))
    s.vetoes = list(a.get("veto_flags", []))
    if s.intrinsic is not None and s.price:
        s.blended = (W_INTRINSIC * s.intrinsic + (1 - W_INTRINSIC) * s.relative
                     if s.relative is not None else s.intrinsic)
        s.mos = s.blended / s.price - 1.0
        s.V = clip(s.mos / V_SCALE)
    q = a.get("quality")
    s.Q = None if not q else q.get("q")
    s.M = m_signal
    pillars = a.get("risk_pillars", {})
    scores = [pillars[p]["score"] for p in CORE_PILLARS
              if p in pillars and pillars[p].get("score") is not None]
    s.R = sum(scores) / len(scores) / 100.0 if scores else None

    present = {
        "price": s.price is not None, "beta": "beta" in items, "ke": "ke" in items,
        "intrinsic": s.intrinsic is not None, "relative": s.relative is not None,
        "quality": s.Q is not None, "momentum": s.M is not None,
        **{f"pillar:{p}": p in pillars and pillars[p].get("score") is not None
           for p in CORE_PILLARS},
    }
    s.missing = [k for k in CHECKLIST if not present[k]]
    s.completeness = sum(present.values()) / len(CHECKLIST)
    if s.intrinsic is not None and s.relative is not None:
        disp = abs(s.intrinsic - s.relative) / s.intrinsic
        s.k_parts["method_agreement"] = 1.0 - min(disp / DISPERSION_LIMIT, 1.0)
    else:
        s.k_parts["method_agreement"] = 0.0
    warns = a.get("gate2", {}).get("warnings", [])
    s.k_parts["tester"] = 0.0 if not s.gate_passed else (0.5 if warns else 1.0)
    s.k_parts["data_completeness"] = s.completeness
    s.k_parts["evidence_coverage"] = len(scores) / len(CORE_PILLARS)
    s.K = sum(s.k_parts.values()) / len(s.k_parts)
    return s
