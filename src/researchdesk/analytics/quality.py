"""Quality measures (DESIGN.md 7.4 pillar 3 and the Q signal in 8.1).

Non-financials
    Piotroski F-score, the nine yes/no tests, each computed only when its inputs exist:
      1 ROA > 0                     ROA = net profit / opening total assets
      2 CFO > 0
      3 ROA rose
      4 CFO > net profit             (earnings backed by cash)
      5 leverage fell                borrowings / total assets
      6 current ratio rose           NOT AVAILABLE: the export has no current-asset split
      7 no dilution                  adjusted shares did not rise
      8 margin rose                  EBITDA margin, a proxy: services firms report no
                                     gross margin
      9 asset turnover rose          revenue / opening total assets
    The score is scaled to nine: passed / available * 9.
    Accruals ratio = (net profit - CFO) / average total assets.
    ROIC minus WACC.

Banks and NBFCs
    ROA = net profit / average total assets; GNPA trend (change in the GNPA ratio);
    capital buffer = total capital ratio - regulatory minimum (from the curated file).
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass, field


def clip(x: float, lo: float = -1.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, x))


@dataclass
class FScore:
    tests: dict[str, bool | None] = field(default_factory=dict)

    @property
    def available(self) -> int:
        return sum(1 for v in self.tests.values() if v is not None)

    @property
    def passed(self) -> int:
        return sum(1 for v in self.tests.values() if v)

    @property
    def scaled(self) -> float | None:
        return None if self.available == 0 else self.passed / self.available * 9


def _get(h: dict[str, dict[str, float]], f: str, p: str) -> float | None:
    return h.get(f, {}).get(p)


def piotroski(h: dict[str, dict[str, float]], prev2: str, prev: str, cur: str) -> FScore:
    """F-score for year ``cur`` against ``prev``; ``prev2`` gives the opening assets of prev."""
    s = FScore()

    def roa(p_open: str, p: str) -> float | None:
        np_, ta = _get(h, "net_profit", p), _get(h, "total_assets", p_open)
        return None if np_ is None or not ta else np_ / ta

    def ebitda_margin(p: str) -> float | None:
        pbt, i = _get(h, "profit_before_tax", p), _get(h, "interest_expense", p)
        oi, d = _get(h, "other_income", p), _get(h, "depreciation", p)
        rev = _get(h, "revenue", p)
        if pbt is None or i is None or oi is None or d is None or not rev:
            return None
        return (pbt + i - oi + d) / rev

    def lev(p: str) -> float | None:
        b, ta = _get(h, "borrowings", p), _get(h, "total_assets", p)
        return None if b is None or not ta else b / ta

    def turnover(p_open: str, p: str) -> float | None:
        r, ta = _get(h, "revenue", p), _get(h, "total_assets", p_open)
        return None if r is None or not ta else r / ta

    r_cur, r_prev = roa(prev, cur), roa(prev2, prev)
    cfo, np_ = _get(h, "cash_from_operations", cur), _get(h, "net_profit", cur)
    s.tests["roa_positive"] = None if r_cur is None else r_cur > 0
    s.tests["cfo_positive"] = None if cfo is None else cfo > 0
    s.tests["roa_up"] = None if r_cur is None or r_prev is None else r_cur > r_prev
    s.tests["cfo_above_profit"] = None if cfo is None or np_ is None else cfo > np_
    lc, lp = lev(cur), lev(prev)
    s.tests["leverage_down"] = None if lc is None or lp is None else lc <= lp
    s.tests["current_ratio_up"] = None
    sc, sp = _get(h, "adjusted_shares", cur), _get(h, "adjusted_shares", prev)
    s.tests["no_dilution"] = None if sc is None or sp is None else sc <= sp * 1.001
    mc, mp = ebitda_margin(cur), ebitda_margin(prev)
    s.tests["margin_up"] = None if mc is None or mp is None else mc > mp
    tc, tp = turnover(prev, cur), turnover(prev2, prev)
    s.tests["turnover_up"] = None if tc is None or tp is None else tc > tp
    return s


def accruals_ratio(h: dict[str, dict[str, float]], prev: str, cur: str) -> float | None:
    np_, cfo = _get(h, "net_profit", cur), _get(h, "cash_from_operations", cur)
    a0, a1 = _get(h, "total_assets", prev), _get(h, "total_assets", cur)
    if None in (np_, cfo, a0, a1):
        return None
    return (np_ - cfo) / ((a0 + a1) / 2)  # type: ignore[operator]


def bank_roa(h: dict[str, dict[str, float]], prev: str, cur: str) -> float | None:
    np_, a0, a1 = (_get(h, "net_profit", cur), _get(h, "total_assets", prev),
                   _get(h, "total_assets", cur))
    if None in (np_, a0, a1):
        return None
    return np_ / ((a0 + a1) / 2)  # type: ignore[operator]


def roa_stability(h: dict[str, dict[str, float]], years: list[str]) -> float | None:
    """Standard deviation of bank ROA across the window (needs 3 or more values)."""
    vals = [v for a, b in zip(years, years[1:], strict=False)
            if (v := bank_roa(h, a, b)) is not None]
    return statistics.stdev(vals) if len(vals) >= 3 else None


# ------------------------------------------------------------------ Q signal (8.1)
# Priors, fixed before any result was seen (decision D32). Each sub-signal is in -1..+1.
Q_ROIC_SPREAD_SCALE = 0.10     # ROIC - WACC of +10 pp maps to +1
Q_BANK_ROA_NEUTRAL = 0.010     # 1.0% ROA is neutral, 2.0% maps to +1
Q_BANK_ROA_SCALE = 0.010
Q_GNPA_SCALE = 0.005           # a 0.5 pp fall in GNPA maps to +1
Q_BUFFER_NEUTRAL = 0.03        # 3 pp above the minimum is neutral
Q_BUFFER_SCALE = 0.03


def q_non_financial(f: FScore, roic: float | None, wacc: float | None
                    ) -> tuple[float | None, dict[str, float]]:
    parts: dict[str, float] = {}
    if f.scaled is not None:
        parts["f_score"] = clip((f.scaled - 4.5) / 4.5)
    if roic is not None and wacc is not None:
        parts["roic_minus_wacc"] = clip((roic - wacc) / Q_ROIC_SPREAD_SCALE)
    return (statistics.mean(parts.values()) if parts else None), parts


def q_bank(roa: float | None, gnpa_change: float | None, buffer: float | None
           ) -> tuple[float | None, dict[str, float]]:
    parts: dict[str, float] = {}
    if roa is not None:
        parts["roa"] = clip((roa - Q_BANK_ROA_NEUTRAL) / Q_BANK_ROA_SCALE)
    if gnpa_change is not None:
        parts["gnpa_trend"] = clip(-gnpa_change / Q_GNPA_SCALE)
    if buffer is not None:
        parts["capital_buffer"] = clip((buffer - Q_BUFFER_NEUTRAL) / Q_BUFFER_SCALE)
    return (statistics.mean(parts.values()) if parts else None), parts
