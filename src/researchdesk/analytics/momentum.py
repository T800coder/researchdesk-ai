"""Momentum, the M signal (DESIGN.md 8.1).

    raw momentum  = P(t - 21 trading days) / P(t - 252 trading days) - 1
                    (12-month return skipping the most recent month, which tends to reverse)
    z             = (raw - mean over the covered universe) / sample standard deviation
    M             = clip(z, -2, 2) / 2          in -1..+1
"""

from __future__ import annotations

import statistics
from collections.abc import Sequence
from datetime import date

from researchdesk.analytics.cost_of_capital import InsufficientData

LOOKBACK = 252
SKIP = 21


def raw_momentum(closes: Sequence[tuple[date, float]], as_of: date) -> float:
    px = [p for d, p in closes if d <= as_of]
    if len(px) < LOOKBACK + 1:
        raise InsufficientData(f"need {LOOKBACK + 1} daily closes, have {len(px)}")
    return px[-1 - SKIP] / px[-1 - LOOKBACK] - 1.0


def m_signals(raw: dict[str, float]) -> dict[str, float]:
    """Cross-sectional z-scores clipped at +/-2 and halved. Needs 3 or more names."""
    if len(raw) < 3:
        raise InsufficientData("momentum z-scores need at least 3 companies")
    mu, sd = statistics.mean(raw.values()), statistics.stdev(raw.values())
    if sd == 0:
        return {k: 0.0 for k in raw}
    return {k: max(-2.0, min(2.0, (v - mu) / sd)) / 2.0 for k, v in raw.items()}
