"""Equity-side valuation for banks and NBFCs (DESIGN.md section 7.3).

A bank's debt is its raw material, so it is never valued with WACC or enterprise value.
Two models, both discounting at the cost of equity Ke:

Residual income (primary):
    ROE_t  = ROE_0 + (ROE_long - ROE_0) * t / N        (linear fade, reaches ROE_long in year N)
    RI_t   = (ROE_t - Ke) * BV_(t-1)
    BV_t   = BV_(t-1) * (1 + ROE_t * (1 - payout))
    TV     = RI_(N+1) / (Ke - g),   RI_(N+1) = (ROE_long - Ke) * BV_N
    Value  = BV_0 + sum RI_t / (1 + Ke)^t + TV / (1 + Ke)^N

Justified P/B (cross-check):
    P/B    = (ROE - g) / (Ke - g)

Amounts in Rs Cr, rates as decimals, flows at year end.
"""

from __future__ import annotations

from dataclasses import dataclass

from researchdesk.analytics.dcf import ConstraintError, discount_factor


@dataclass(frozen=True)
class ResidualIncomeInputs:
    book_value_0: float      # shareholders' equity at the valuation date (Rs Cr)
    roe_0: float             # current return on equity
    roe_long: float          # long-run ROE reached in year ``years``
    payout: float            # dividend payout ratio, 0 to 1
    ke: float                # cost of equity
    g_terminal: float        # growth of residual income after year ``years``
    shares: float            # shares outstanding (Cr)
    years: int = 10


@dataclass(frozen=True)
class RiRow:
    year: int
    roe: float
    book_value_open: float
    residual_income: float
    book_value_close: float
    discount_factor: float
    pv_residual_income: float


@dataclass(frozen=True)
class ResidualIncomeResult:
    rows: list[RiRow]
    terminal_ri: float
    terminal_value: float
    pv_terminal_value: float
    equity_value: float
    value_per_share: float
    terminal_share_of_value: float
    implied_pb: float


def residual_income(inp: ResidualIncomeInputs) -> ResidualIncomeResult:
    """Residual income valuation, as in the module docstring."""
    if inp.ke <= inp.g_terminal:
        raise ConstraintError("Ke must exceed terminal growth")
    if not 0.0 <= inp.payout <= 1.0:
        raise ConstraintError("payout must be between 0 and 1")
    if inp.book_value_0 <= 0:
        raise ConstraintError("negative or zero book value (veto flag)")
    if inp.shares <= 0:
        raise ConstraintError("share count must be positive")
    rows: list[RiRow] = []
    bv = inp.book_value_0
    for t in range(1, inp.years + 1):
        roe = inp.roe_0 + (inp.roe_long - inp.roe_0) * t / inp.years
        ri = (roe - inp.ke) * bv
        bv_close = bv * (1.0 + roe * (1.0 - inp.payout))
        df = discount_factor(inp.ke, t)
        rows.append(RiRow(t, roe, bv, ri, bv_close, df, ri * df))
        bv = bv_close
    ri_next = (inp.roe_long - inp.ke) * bv
    tv = ri_next / (inp.ke - inp.g_terminal)
    pv_tv = tv * rows[-1].discount_factor
    value = inp.book_value_0 + sum(r.pv_residual_income for r in rows) + pv_tv
    share = pv_tv / value if value else 0.0
    return ResidualIncomeResult(rows, ri_next, tv, pv_tv, value, value / inp.shares, share,
                                value / inp.book_value_0)


def justified_pb(roe: float, ke: float, g: float) -> float:
    """Gordon-growth justified price-to-book: (ROE - g) / (Ke - g)."""
    if ke <= g:
        raise ConstraintError("Ke must exceed g")
    return (roe - g) / (ke - g)
