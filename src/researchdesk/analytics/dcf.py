"""Discounted cash flow valuation for non-financial companies (DESIGN.md section 7.2).

Two modes:

1. ``explicit_path_dcf``: a short, explicit free-cash-flow path. This is the simple mode
   used for the regression against the Financial Modelling project (DESIGN.md section 4).
2. ``fcff_model``: the 10-year FCFF model with fading growth, converging margin and tax,
   sales-to-capital reinvestment and a terminal value whose reinvestment is tied to ROIC.

Conventions used everywhere in this module:

- Amounts in Rs Cr, per-share values in Rs, rates as decimals (0.13 means 13%).
- Cash flows arrive at the END of each year; year t is discounted by (1 + r)^t.
- The terminal value sits at the end of the last explicit year and is discounted with it.

Every formula is written out here. No finance library is used.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace

STATUTORY_TAX_RATE = 0.2517  # 22% base + 10% surcharge + 4% cess (section 115BAA)


class ConstraintError(ValueError):
    """A model constraint failed. Gate 2 treats this as a math-validity FAIL."""


def discount_factor(rate: float, t: int) -> float:
    """1 / (1 + rate)^t."""
    return 1.0 / (1.0 + rate) ** t


# --------------------------------------------------------------------------------------
# 1. Explicit-path DCF
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class ExplicitResult:
    cash_flows: list[float]
    pv_cash_flows: list[float]
    terminal_value: float
    pv_terminal_value: float
    enterprise_value: float
    equity_value: float
    value_per_share: float
    terminal_share_of_ev: float


def explicit_path_dcf(base_cash_flow: float, growth_path: Sequence[float],
                      discount_rate: float, terminal_growth: float, net_cash: float,
                      shares: float) -> ExplicitResult:
    """Value a company from an explicit growth path for its free cash flow.

    CF_t   = CF_(t-1) * (1 + g_t), t = 1..T, with CF_0 = base_cash_flow
    PV_t   = CF_t / (1 + r)^t
    TV     = CF_T * (1 + g_terminal) / (r - g_terminal)          (Gordon growth)
    EV     = sum(PV_t) + TV / (1 + r)^T
    Equity = EV + net_cash
    Value  = Equity / shares

    Worked example (the regression): CF_0 = 23,009, g = 10/9/8/7/6.5%, r = 13%,
    g_terminal = 5.5%, net cash 10,056, 415.8 Cr shares gives Rs 894.45 a share.
    """
    if not growth_path:
        raise ConstraintError("growth path is empty")
    if discount_rate <= terminal_growth:
        raise ConstraintError("discount rate must exceed terminal growth")
    if shares <= 0:
        raise ConstraintError("share count must be positive")
    cfs: list[float] = []
    cf = base_cash_flow
    for g in growth_path:
        cf = cf * (1.0 + g)
        cfs.append(cf)
    pvs = [c * discount_factor(discount_rate, t) for t, c in enumerate(cfs, start=1)]
    tv = cfs[-1] * (1.0 + terminal_growth) / (discount_rate - terminal_growth)
    pv_tv = tv * discount_factor(discount_rate, len(cfs))
    ev = sum(pvs) + pv_tv
    equity = ev + net_cash
    return ExplicitResult(cfs, pvs, tv, pv_tv, ev, equity, equity / shares, pv_tv / ev)


# --------------------------------------------------------------------------------------
# 2. 10-year FCFF model
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class FcffInputs:
    """Inputs for the 10-year FCFF model. All rates are decimals.

    revenue_0         last reported annual revenue (Rs Cr)
    g_start           revenue growth in year 1
    g_terminal        revenue growth in year 10 and forever after
    margin_0          current EBIT margin
    margin_target     margin reached in year ``margin_converge_year`` (5-year median)
    tax_0             current effective tax rate; converges linearly to the statutory rate
                      by year ``years``
    sales_to_capital  revenue added per rupee of reinvestment (5-year median)
    roic_terminal     return on new capital in the terminal period
    wacc              discount rate
    rf                risk-free rate, used only for the g_terminal <= rf constraint
    debt, cash, minority_interest, diluted_shares   for the equity bridge
    """

    revenue_0: float
    g_start: float
    g_terminal: float
    margin_0: float
    margin_target: float
    tax_0: float
    sales_to_capital: float
    roic_terminal: float
    wacc: float
    rf: float
    debt: float
    cash: float
    minority_interest: float
    diluted_shares: float
    years: int = 10
    margin_converge_year: int = 5
    tax_terminal: float = STATUTORY_TAX_RATE


@dataclass(frozen=True)
class YearRow:
    year: int
    growth: float
    revenue: float
    margin: float
    ebit: float
    tax_rate: float
    nopat: float
    reinvestment: float
    fcff: float
    discount_factor: float
    pv_fcff: float


@dataclass(frozen=True)
class FcffResult:
    rows: list[YearRow]
    terminal_fcff: float
    terminal_value: float
    pv_terminal_value: float
    enterprise_value: float
    equity_value: float
    value_per_share: float
    terminal_share_of_ev: float
    checks: dict[str, bool] = field(default_factory=dict)


def growth_for_year(t: int, g_start: float, g_terminal: float, years: int) -> float:
    """Linear fade: year 1 grows at g_start, year ``years`` at g_terminal.

    g_t = g_start + (g_terminal - g_start) * (t - 1) / (years - 1)
    """
    if years == 1:
        return g_terminal
    return g_start + (g_terminal - g_start) * (t - 1) / (years - 1)


def margin_for_year(t: int, margin_0: float, margin_target: float, converge_year: int) -> float:
    """Linear convergence from the current margin to the target, reached in converge_year.

    m_t = m_0 + (m_target - m_0) * min(t, converge_year) / converge_year
    """
    return margin_0 + (margin_target - margin_0) * min(t, converge_year) / converge_year


def tax_for_year(t: int, tax_0: float, tax_terminal: float, years: int) -> float:
    """Linear convergence from the effective rate to the statutory rate by the last year.

    tax_t = tax_0 + (tax_terminal - tax_0) * t / years
    """
    return tax_0 + (tax_terminal - tax_0) * t / years


def check_constraints(inp: FcffInputs) -> dict[str, bool]:
    """DESIGN.md 7.2 constraints, plus basic sanity. All must be True to value."""
    return {
        "g_terminal_le_rf": inp.g_terminal <= inp.rf + 1e-12,
        "wacc_ge_g_terminal_plus_1pp": inp.wacc >= inp.g_terminal + 0.01 - 1e-12,
        "roic_terminal_gt_g_terminal": inp.roic_terminal > inp.g_terminal,
        "sales_to_capital_positive": inp.sales_to_capital > 0,
        "shares_positive": inp.diluted_shares > 0,
    }


def fcff_model(inp: FcffInputs) -> FcffResult:
    """10-year FCFF valuation.

    For t = 1..N (N = 10):
      g_t         = growth_for_year(t)
      Revenue_t   = Revenue_(t-1) * (1 + g_t)
      EBIT_t      = Revenue_t * margin_t
      NOPAT_t     = EBIT_t * (1 - tax_t)
      Reinvest_t  = (Revenue_t - Revenue_(t-1)) / sales_to_capital
      FCFF_t      = NOPAT_t - Reinvest_t
    Terminal (year N + 1, at the terminal tax rate and the year-N margin):
      NOPAT_(N+1) = Revenue_N * (1 + g_terminal) * margin_N * (1 - tax_terminal)
      FCFF_(N+1)  = NOPAT_(N+1) * (1 - g_terminal / ROIC_terminal)
      TV          = FCFF_(N+1) / (WACC - g_terminal)
    EV     = sum PV(FCFF_t) + TV / (1 + WACC)^N
    Equity = EV - debt + cash - minority interest
    Value  = Equity / diluted shares

    Raises ConstraintError if any constraint in ``check_constraints`` fails or the
    terminal value is negative.
    """
    checks = check_constraints(inp)
    failed = [k for k, ok in checks.items() if not ok]
    if failed:
        raise ConstraintError("constraints failed: " + ", ".join(failed))
    rows: list[YearRow] = []
    prev_rev = inp.revenue_0
    for t in range(1, inp.years + 1):
        g = growth_for_year(t, inp.g_start, inp.g_terminal, inp.years)
        rev = prev_rev * (1.0 + g)
        m = margin_for_year(t, inp.margin_0, inp.margin_target, inp.margin_converge_year)
        ebit = rev * m
        tax = tax_for_year(t, inp.tax_0, inp.tax_terminal, inp.years)
        nopat = ebit * (1.0 - tax)
        reinvest = (rev - prev_rev) / inp.sales_to_capital
        fcff = nopat - reinvest
        df = discount_factor(inp.wacc, t)
        rows.append(YearRow(t, g, rev, m, ebit, tax, nopat, reinvest, fcff, df, fcff * df))
        prev_rev = rev
    last = rows[-1]
    nopat_next = last.revenue * (1.0 + inp.g_terminal) * last.margin * (1.0 - inp.tax_terminal)
    fcff_next = nopat_next * (1.0 - inp.g_terminal / inp.roic_terminal)
    tv = fcff_next / (inp.wacc - inp.g_terminal)
    if tv < 0:
        raise ConstraintError("negative terminal value")
    pv_tv = tv * last.discount_factor
    ev = sum(r.pv_fcff for r in rows) + pv_tv
    equity = ev - inp.debt + inp.cash - inp.minority_interest
    checks["terminal_value_non_negative"] = True
    return FcffResult(rows, fcff_next, tv, pv_tv, ev, equity, equity / inp.diluted_shares,
                      pv_tv / ev, checks)


# --------------------------------------------------------------------------------------
# 3. Scenarios, sensitivity and reverse DCF
# --------------------------------------------------------------------------------------

# Documented scenario shifts (DESIGN.md 7.2). Applied to the base inputs; nothing else moves.
SCENARIO_SHIFTS: dict[str, dict[str, float]] = {
    "bear": {"g_start": -0.03, "margin_target": -0.02, "wacc": +0.01},
    "base": {},
    "bull": {"g_start": +0.03, "margin_target": +0.02, "wacc": -0.01},
}


def shifted(inp: FcffInputs, shifts: dict[str, float]) -> FcffInputs:
    """Return a copy of the inputs with additive shifts applied to the named fields."""
    return replace(inp, **{k: getattr(inp, k) + v for k, v in shifts.items()})


def scenarios(inp: FcffInputs,
              shifts: dict[str, dict[str, float]] | None = None) -> dict[str, FcffResult]:
    """Value the bear, base and bull cases. Raises ConstraintError if any case is invalid."""
    return {name: fcff_model(shifted(inp, s))
            for name, s in (shifts or SCENARIO_SHIFTS).items()}


def sensitivity(inp: FcffInputs, waccs: Sequence[float],
                g_terminals: Sequence[float]) -> list[list[float | None]]:
    """Value per share on a WACC x terminal-growth grid (rows = WACC, columns = g).

    A cell is None where the constraints make the combination invalid. The rf constraint
    is relaxed here (rf is set to at least g) because the grid explores g on purpose.
    """
    grid: list[list[float | None]] = []
    for w in waccs:
        row: list[float | None] = []
        for g in g_terminals:
            case = replace(inp, wacc=w, g_terminal=g, rf=max(inp.rf, g))
            try:
                row.append(fcff_model(case).value_per_share)
            except ConstraintError:
                row.append(None)
        grid.append(row)
    return grid


def solve_bisection(f: Callable[[float], float], lo: float, hi: float,
                    tol: float = 1e-7, max_iter: int = 200) -> float:
    """Find x in [lo, hi] with f(x) = 0 by bisection. f(lo) and f(hi) must differ in sign."""
    f_lo, f_hi = f(lo), f(hi)
    if f_lo == 0:
        return lo
    if f_hi == 0:
        return hi
    if (f_lo > 0) == (f_hi > 0):
        raise ConstraintError("no sign change: the target is outside the search range")
    for _ in range(max_iter):
        mid = (lo + hi) / 2.0
        f_mid = f(mid)
        if abs(f_mid) < tol or (hi - lo) / 2.0 < tol:
            return mid
        if (f_mid > 0) == (f_lo > 0):
            lo, f_lo = mid, f_mid
        else:
            hi = mid
    return (lo + hi) / 2.0


def reverse_dcf(inp: FcffInputs, price: float, lo: float = -0.10, hi: float = 0.60) -> float:
    """The year-1 revenue growth (g_start) at which the model value equals the market price.

    Everything else is held at the base inputs. Solved by bisection on
    value_per_share(g_start) - price, which rises with g_start when the business earns
    more than it reinvests.
    """
    def gap(g: float) -> float:
        return fcff_model(replace(inp, g_start=g)).value_per_share - price
    return solve_bisection(gap, lo, hi)


def reverse_explicit_rate(base_cash_flow: float, growth_path: Sequence[float],
                          terminal_growth: float, net_cash: float, shares: float,
                          price: float, hi: float = 0.50) -> float:
    """The discount rate at which the explicit-path DCF equals the market price."""
    def gap(r: float) -> float:
        return explicit_path_dcf(base_cash_flow, growth_path, r, terminal_growth, net_cash,
                                 shares).value_per_share - price
    return solve_bisection(gap, terminal_growth + 1e-4, hi)
