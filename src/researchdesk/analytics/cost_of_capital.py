"""Cost of capital (DESIGN.md section 7.1).

    Ke    = rf + beta * ERP
    beta  = slope of 5-year weekly excess returns on Nifty 50 excess returns,
            Blume-adjusted: 0.67 * raw + 0.33
    Kd    = interest expense / average debt, floored at rf
    WACC  = E/(D+E) * Ke + D/(D+E) * Kd * (1 - t)

E is the market value of equity, D the book value of debt. Rates are decimals.
Every statistic is computed here by hand; no statistics library is used.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

BLUME_WEIGHT = 0.67
BLUME_PRIOR = 0.33
WEEKS_PER_YEAR = 52
BETA_WINDOW_WEEKS = 260   # five years
BETA_MIN_WEEKS = 150      # refuse a beta from fewer weekly observations


class InsufficientData(ValueError):
    """Not enough observations for the statistic. The caller marks the run DEGRADED."""


def mean(xs: Sequence[float]) -> float:
    return sum(xs) / len(xs)


def ols_slope(x: Sequence[float], y: Sequence[float]) -> tuple[float, float, float]:
    """Ordinary least squares of y on x with an intercept.

    slope     = sum((x - x_bar)(y - y_bar)) / sum((x - x_bar)^2)
    intercept = y_bar - slope * x_bar
    R^2       = 1 - SS_res / SS_tot
    Returns (slope, intercept, r_squared).
    """
    if len(x) != len(y) or len(x) < 3:
        raise InsufficientData("need at least 3 paired observations")
    xb, yb = mean(x), mean(y)
    sxx = sum((a - xb) ** 2 for a in x)
    if sxx == 0:
        raise InsufficientData("x has no variation")
    sxy = sum((a - xb) * (b - yb) for a, b in zip(x, y, strict=True))
    slope = sxy / sxx
    intercept = yb - slope * xb
    ss_tot = sum((b - yb) ** 2 for b in y)
    ss_res = sum((b - (intercept + slope * a)) ** 2 for a, b in zip(x, y, strict=True))
    r2 = 1.0 - ss_res / ss_tot if ss_tot else 0.0
    return slope, intercept, r2


def blume(raw_beta: float) -> float:
    """Blume adjustment toward 1: 0.67 * raw + 0.33."""
    return BLUME_WEIGHT * raw_beta + BLUME_PRIOR


def week_key(d: date) -> tuple[int, int]:
    """ISO (year, week) of a date. Weeks run Monday to Sunday."""
    iso = d.isocalendar()
    return iso[0], iso[1]


def weekly_closes(daily: Sequence[tuple[date, float]]) -> dict[tuple[int, int], float]:
    """Last available close of each ISO week (normally Friday's)."""
    out: dict[tuple[int, int], tuple[date, float]] = {}
    for d, px in daily:
        k = week_key(d)
        if k not in out or d > out[k][0]:
            out[k] = (d, px)
    return {k: v for k, (_, v) in out.items()}


def weekly_rf(rf_annual: float) -> float:
    """Weekly compounding equivalent of an annual rate: (1 + rf)^(1/52) - 1."""
    return float((1.0 + rf_annual) ** (1.0 / WEEKS_PER_YEAR)) - 1.0


@dataclass(frozen=True)
class BetaResult:
    raw: float
    adjusted: float
    r_squared: float
    weeks: int
    first_week: tuple[int, int]
    last_week: tuple[int, int]


def beta_from_prices(stock: Sequence[tuple[date, float]], index: Sequence[tuple[date, float]],
                     rf_annual: float | dict[tuple[int, int], float],
                     window_weeks: int = BETA_WINDOW_WEEKS,
                     min_weeks: int = BETA_MIN_WEEKS) -> BetaResult:
    """Weekly excess-return beta of a stock on the index, over the last ``window_weeks``.

    r_t        = P_t / P_(t-1) - 1 on weekly closes, for weeks present in both series
                 and consecutive in the merged calendar
    excess_t   = r_t - rf_week_t, with rf_week = (1 + rf_annual)^(1/52) - 1
    raw beta   = OLS slope of stock excess on index excess
    adjusted   = Blume(raw)

    ``rf_annual`` is either one rate or a map from ISO week to the annual rate that week.
    """
    s, m = weekly_closes(stock), weekly_closes(index)
    weeks = sorted(set(s) & set(m))
    pairs: list[tuple[tuple[int, int], float, float]] = []
    for prev, cur in zip(weeks, weeks[1:], strict=False):
        rs = s[cur] / s[prev] - 1.0
        rm = m[cur] / m[prev] - 1.0
        rate = rf_annual if isinstance(rf_annual, float) else rf_annual[cur]
        rw = weekly_rf(rate)
        pairs.append((cur, rs - rw, rm - rw))
    pairs = pairs[-window_weeks:]
    if len(pairs) < min_weeks:
        raise InsufficientData(f"only {len(pairs)} weekly returns; need {min_weeks}")
    raw, _, r2 = ols_slope([p[2] for p in pairs], [p[1] for p in pairs])
    return BetaResult(raw, blume(raw), r2, len(pairs), pairs[0][0], pairs[-1][0])


def cost_of_equity(rf: float, beta: float, erp: float) -> float:
    """CAPM: Ke = rf + beta * ERP."""
    return rf + beta * erp


def cost_of_debt(interest_expense: float, debt_open: float, debt_close: float,
                 rf: float) -> float:
    """Kd = interest expense / average debt, floored at rf.

    With no debt the floor applies (the weight on debt is then zero anyway).
    """
    avg = (debt_open + debt_close) / 2.0
    if avg <= 0:
        return rf
    return max(interest_expense / avg, rf)


@dataclass(frozen=True)
class WaccResult:
    wacc: float
    weight_equity: float
    weight_debt: float
    ke: float
    kd_after_tax: float


def wacc(market_equity: float, book_debt: float, ke: float, kd: float,
         tax_rate: float) -> WaccResult:
    """WACC = E/(D+E) * Ke + D/(D+E) * Kd * (1 - t)."""
    if market_equity <= 0 or book_debt < 0:
        raise ValueError("equity must be positive and debt non-negative")
    v = market_equity + book_debt
    we, wd = market_equity / v, book_debt / v
    kd_at = kd * (1.0 - tax_rate)
    return WaccResult(we * ke + wd * kd_at, we, wd, ke, kd_at)
