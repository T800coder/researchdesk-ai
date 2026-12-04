"""Risk metrics (DESIGN.md 7.4). This module holds the market pillar's measurements.

    daily return      r_t = ln(P_t / P_(t-1))
    volatility        sample standard deviation of r over the last 252 days * sqrt(252)
    max drawdown      min over t of P_t / max(P_0..P_t) - 1, over the last 5 years
    EWMA variance     s2_t = lambda * s2_(t-1) + (1 - lambda) * r_(t-1)^2, lambda = 0.94,
                      seeded with the sample variance of the first 30 returns
    EWMA VaR (95%)    1.645 * s_T, one day, as a positive loss fraction

Pillar scores run from 0 (low risk) to 100 (high risk). Each measure maps linearly between
a "safe" and a "risky" anchor and is clipped; a pillar is the mean of its available
measures. The anchors are priors fixed before any result was seen (decision D33):

  pillar             measure                  safe -> risky
  1 market           volatility (1y)          15%  -> 45%
                     beta                     0.5  -> 1.5
                     max drawdown (5y)        10%  -> 60%
                     EWMA VaR 95% 1-day       1%   -> 5%
  2 balance sheet    net debt / EBITDA        0x   -> 4x        (non-financials)
                     interest cover           10x  -> 1.5x
                     CFO / PAT                1.2  -> 0.5
                     GNPA                     1%   -> 6%        (banks)
                     NNPA                     0.3% -> 3%
                     provision coverage       85%  -> 50%
                     capital buffer           6 pp -> 0 pp     above the regulatory minimum
                     CASA                     45%  -> 25%
                     credit-deposit ratio     80%  -> 100%
  3 earnings quality accruals ratio           -5%  -> +10%     (non-financials)
                     F-score (scaled)         9    -> 0
                     ROA volatility           0    -> 0.5 pp   (banks)
  4 governance       promoter pledge, holding change, auditor change: no source on file,
                     so the pillar is reported as unavailable
  5 event            decayed news score from the News agent (P3); -1 maps to 100

R = mean of the available pillar scores / 100.
Veto flags (DESIGN 7.4): negative equity; capital ratio below the regulatory minimum;
auditor resignation and pledge above 50% cannot be checked without a source and are listed
as unchecked.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from researchdesk.analytics.cost_of_capital import InsufficientData

TRADING_DAYS = 252
EWMA_LAMBDA = 0.94
EWMA_SEED = 30
Z_95 = 1.6448536269514722  # standard normal 95% quantile


def log_returns(prices: Sequence[float]) -> list[float]:
    return [math.log(b / a) for a, b in zip(prices, prices[1:], strict=False)]


def sample_std(xs: Sequence[float]) -> float:
    if len(xs) < 2:
        raise InsufficientData("need at least 2 observations")
    m = sum(xs) / len(xs)
    return math.sqrt(sum((x - m) ** 2 for x in xs) / (len(xs) - 1))


def annual_volatility(prices: Sequence[float], days: int = TRADING_DAYS) -> float:
    r = log_returns(prices)[-days:]
    if len(r) < days:
        raise InsufficientData(f"need {days} daily returns, have {len(r)}")
    return sample_std(r) * math.sqrt(TRADING_DAYS)


def max_drawdown(prices: Sequence[float]) -> float:
    peak, worst = prices[0], 0.0
    for p in prices:
        peak = max(peak, p)
        worst = min(worst, p / peak - 1.0)
    return worst


def ewma_var(prices: Sequence[float], lam: float = EWMA_LAMBDA, seed: int = EWMA_SEED,
             z: float = Z_95) -> float:
    r = log_returns(prices)
    if len(r) <= seed:
        raise InsufficientData(f"need more than {seed} returns")
    s2 = sum(x * x for x in r[:seed]) / seed - (sum(r[:seed]) / seed) ** 2
    s2 = s2 * seed / (seed - 1)
    for x in r[seed:]:
        s2 = lam * s2 + (1.0 - lam) * x * x
    return z * math.sqrt(s2)


@dataclass(frozen=True)
class MarketRisk:
    volatility_1y: float
    max_drawdown_5y: float
    ewma_var_95_1d: float
    beta: float | None
    as_of: str


def market_risk(closes: Sequence[tuple[date, float]], as_of: date,
                beta: float | None) -> MarketRisk:
    window = [p for d, p in closes if d <= as_of]
    five_years = window[-(5 * TRADING_DAYS + 1):]
    two_years = window[-(2 * TRADING_DAYS + 1):]
    return MarketRisk(annual_volatility(window), max_drawdown(five_years),
                      ewma_var(two_years), beta, as_of.isoformat())


# ------------------------------------------------------------------ pillar scores

def scale(x: float | None, safe: float, risky: float) -> float | None:
    """0 at ``safe``, 100 at ``risky``, linear and clipped. Works in either direction."""
    if x is None:
        return None
    t = (x - safe) / (risky - safe)
    return 100.0 * max(0.0, min(1.0, t))


def pillar(scores: dict[str, float | None]) -> dict[str, object]:
    have = {k: v for k, v in scores.items() if v is not None}
    return {"score": (sum(have.values()) / len(have)) if have else None,
            "measures": scores}


def market_pillar(m: MarketRisk) -> dict[str, object]:
    return pillar({"volatility_1y": scale(m.volatility_1y, 0.15, 0.45),
                   "beta": scale(m.beta, 0.5, 1.5),
                   "max_drawdown_5y": scale(-m.max_drawdown_5y, 0.10, 0.60),
                   "ewma_var_95_1d": scale(m.ewma_var_95_1d, 0.01, 0.05)})


def balance_sheet_non_financial(net_debt: float, ebitda: float | None,
                                ebit: float | None, interest: float | None,
                                cfo: float | None, pat: float | None) -> dict[str, object]:
    nd_e = None if not ebitda or ebitda <= 0 else max(net_debt, 0.0) / ebitda
    cover = None
    if ebit is not None and interest is not None:
        cover = 1e9 if interest <= 0 else ebit / interest
    cfo_pat = None if cfo is None or not pat or pat <= 0 else cfo / pat
    return pillar({"net_debt_to_ebitda": scale(nd_e, 0.0, 4.0),
                   "interest_cover": scale(cover, 10.0, 1.5),
                   "cfo_to_pat": scale(cfo_pat, 1.2, 0.5)})


def balance_sheet_bank(gnpa: float | None, nnpa: float | None, pcr: float | None,
                       buffer: float | None, casa: float | None,
                       cd_ratio: float | None) -> dict[str, object]:
    return pillar({"gnpa": scale(gnpa, 0.01, 0.06), "nnpa": scale(nnpa, 0.003, 0.03),
                   "provision_coverage": scale(pcr, 0.85, 0.50),
                   "capital_buffer": scale(buffer, 0.06, 0.0),
                   "casa": scale(casa, 0.45, 0.25),
                   "credit_deposit": scale(cd_ratio, 0.80, 1.00)})


def earnings_quality_non_financial(accruals: float | None,
                                   f_scaled: float | None) -> dict[str, object]:
    return pillar({"accruals_ratio": scale(accruals, -0.05, 0.10),
                   "f_score": scale(f_scaled, 9.0, 0.0)})


def earnings_quality_bank(roa_sd: float | None) -> dict[str, object]:
    return pillar({"roa_volatility": scale(roa_sd, 0.0, 0.005)})


def event_pillar(news_score: float | None) -> dict[str, object]:
    """news_score in -1..+1 (negative = bad news). Only bad news adds risk."""
    return pillar({"decayed_news": None if news_score is None
                   else scale(-news_score, 0.0, 1.0)})


def combine(pillars: dict[str, dict[str, object]]) -> tuple[float | None, list[str]]:
    """R in 0..1 and the list of pillars that could not be scored."""
    have = [p["score"] for p in pillars.values() if p["score"] is not None]
    missing = [k for k, p in pillars.items() if p["score"] is None]
    return ((sum(have) / len(have) / 100.0) if have else None), missing  # type: ignore[arg-type]
