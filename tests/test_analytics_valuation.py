"""Unit, regression and property tests for the valuation formulas (DESIGN.md 7.1 to 7.3)."""

from __future__ import annotations

from dataclasses import replace
from datetime import date, timedelta

import pytest

from researchdesk.analytics import bank, dcf
from researchdesk.analytics import cost_of_capital as cc

# Financial Modelling project, Infosys DCF (report v13), inputs as recorded in DESIGN.md 4.
REG = dict(base_cash_flow=23009.0, growth_path=[0.10, 0.09, 0.08, 0.07, 0.065],
           discount_rate=0.13, terminal_growth=0.055, net_cash=10056.0, shares=415.8)


# ---------------------------------------------------------------- regression (golden)

def test_regression_rs_895() -> None:
    r = dcf.explicit_path_dcf(**REG)  # type: ignore[arg-type]
    assert r.value_per_share == pytest.approx(894.45, abs=0.01)
    assert round(r.value_per_share) == 894  # report states Rs 895 (rounded from 894.5)
    assert abs(r.value_per_share - 895) / 895 < 0.005


def test_regression_net_cash_fix_rs_964() -> None:
    # Audit playbook M14: cash and investments Rs 39,005 Cr moves the value to Rs 964.
    r = dcf.explicit_path_dcf(**{**REG, "net_cash": 39005.0})  # type: ignore[arg-type]
    assert r.value_per_share == pytest.approx(964.07, abs=0.01)


def test_regression_reverse_ke_10pct() -> None:
    # Audit playbook I3: on the report's growth path, Rs 1,542.90 implies Ke of 10.0%.
    # The audit used the corrected net cash (Rs 39,005 Cr, M14); with the report's
    # Rs 10,056 Cr the same price implies 9.81%.
    args = (REG["base_cash_flow"], REG["growth_path"], REG["terminal_growth"])
    k_fixed = dcf.reverse_explicit_rate(*args, 39005.0, 415.8, 1542.90)  # type: ignore[arg-type]
    k_report = dcf.reverse_explicit_rate(*args, 10056.0, 415.8, 1542.90)  # type: ignore[arg-type]
    assert round(k_fixed, 3) == 0.100
    assert round(k_report, 4) == 0.0981


def test_explicit_hand_example() -> None:
    # CF0 100, one year at 10%, r 10%, g 0: CF1 110, PV 100, TV 1100, PV(TV) 1000.
    r = dcf.explicit_path_dcf(100.0, [0.10], 0.10, 0.0, 0.0, 1.0)
    assert r.cash_flows == [pytest.approx(110.0)]
    assert r.pv_cash_flows[0] == pytest.approx(100.0)
    assert r.terminal_value == pytest.approx(1100.0)
    assert r.enterprise_value == pytest.approx(1100.0)


# ---------------------------------------------------------------- FCFF model

BASE = dcf.FcffInputs(revenue_0=1000.0, g_start=0.12, g_terminal=0.05, margin_0=0.20,
                      margin_target=0.22, tax_0=0.24, sales_to_capital=2.0,
                      roic_terminal=0.15, wacc=0.12, rf=0.07, debt=100.0, cash=300.0,
                      minority_interest=10.0, diluted_shares=50.0)


def test_schedules() -> None:
    assert dcf.growth_for_year(1, 0.12, 0.05, 10) == pytest.approx(0.12)
    assert dcf.growth_for_year(10, 0.12, 0.05, 10) == pytest.approx(0.05)
    assert dcf.margin_for_year(5, 0.20, 0.22, 5) == pytest.approx(0.22)
    assert dcf.margin_for_year(8, 0.20, 0.22, 5) == pytest.approx(0.22)
    assert dcf.tax_for_year(10, 0.24, dcf.STATUTORY_TAX_RATE, 10) == pytest.approx(0.2517)


def test_fcff_year_one_by_hand() -> None:
    r = dcf.fcff_model(BASE)
    y1 = r.rows[0]
    assert y1.revenue == pytest.approx(1120.0)
    assert y1.margin == pytest.approx(0.204)
    assert y1.ebit == pytest.approx(1120.0 * 0.204)
    tax1 = 0.24 + (0.2517 - 0.24) / 10
    assert y1.tax_rate == pytest.approx(tax1)
    assert y1.reinvestment == pytest.approx(60.0)
    assert y1.fcff == pytest.approx(1120.0 * 0.204 * (1 - tax1) - 60.0)
    assert y1.pv_fcff == pytest.approx(y1.fcff / 1.12)


def test_fcff_terminal_and_bridge() -> None:
    r = dcf.fcff_model(BASE)
    last = r.rows[-1]
    nopat11 = last.revenue * 1.05 * 0.22 * (1 - 0.2517)
    assert r.terminal_fcff == pytest.approx(nopat11 * (1 - 0.05 / 0.15))
    assert r.terminal_value == pytest.approx(r.terminal_fcff / 0.07)
    ev = sum(x.pv_fcff for x in r.rows) + r.terminal_value / 1.12 ** 10
    assert r.enterprise_value == pytest.approx(ev)
    assert r.equity_value == pytest.approx(ev - 100 + 300 - 10)
    assert r.value_per_share == pytest.approx(r.equity_value / 50)


@pytest.mark.parametrize("change", [
    {"g_terminal": 0.08},                 # above rf
    {"wacc": 0.055},                      # within 1pp of g
    {"roic_terminal": 0.04},              # ROIC below g
    {"sales_to_capital": 0.0},
])
def test_constraints_refuse(change: dict[str, float]) -> None:
    with pytest.raises(dcf.ConstraintError):
        dcf.fcff_model(replace(BASE, **change))


def test_scenarios_ordered() -> None:
    s = dcf.scenarios(BASE)
    assert s["bear"].value_per_share < s["base"].value_per_share < s["bull"].value_per_share


def test_sensitivity_grid_shape_and_invalid_cells() -> None:
    grid = dcf.sensitivity(BASE, [0.06, 0.10, 0.14], [0.04, 0.05, 0.06])
    assert len(grid) == 3 and all(len(r) == 3 for r in grid)
    assert grid[0][2] is None  # WACC 6% vs g 6%: fails the 1pp rule
    assert grid[1][1] is not None


def test_reverse_dcf_round_trip() -> None:
    target = dcf.fcff_model(replace(BASE, g_start=0.18)).value_per_share
    assert dcf.reverse_dcf(BASE, target) == pytest.approx(0.18, abs=1e-5)


# ---------------------------------------------------------------- property tests

def test_property_higher_wacc_never_raises_value() -> None:
    prev = float("inf")
    for w in [0.07 + i * 0.005 for i in range(20)]:
        v = dcf.fcff_model(replace(BASE, wacc=w)).value_per_share
        assert v <= prev
        prev = v


def test_property_explicit_value_falls_with_rate() -> None:
    vals = [dcf.explicit_path_dcf(**{**REG, "discount_rate": r}).value_per_share  # type: ignore[arg-type]
            for r in (0.09, 0.10, 0.11, 0.12, 0.13, 0.14)]
    assert vals == sorted(vals, reverse=True)


def test_property_more_cash_adds_exactly_per_share() -> None:
    a = dcf.fcff_model(BASE).value_per_share
    b = dcf.fcff_model(replace(BASE, cash=BASE.cash + 500)).value_per_share
    assert b - a == pytest.approx(500 / 50)


# ---------------------------------------------------------------- cost of capital

def test_ols_exact_line() -> None:
    slope, icpt, r2 = cc.ols_slope([1, 2, 3, 4], [3, 5, 7, 9])
    assert (slope, icpt, r2) == (pytest.approx(2.0), pytest.approx(1.0), pytest.approx(1.0))


def test_blume() -> None:
    assert cc.blume(1.0) == pytest.approx(1.0)
    assert cc.blume(0.5) == pytest.approx(0.665)


def _series(n: int, step: float, mult: float) -> tuple[list[tuple[date, float]],
                                                         list[tuple[date, float]]]:
    """Daily index and stock where the stock's weekly return is exactly mult x the index's."""
    d0 = date(2020, 1, 3)  # a Friday
    idx, stk = [], []
    m = s = 100.0
    for w in range(n):
        r = step * (1 if w % 3 else -2)
        m *= 1 + r
        s *= 1 + mult * r
        d = d0 + timedelta(weeks=w)
        idx.append((d, m))
        stk.append((d, s))
    return stk, idx


def test_beta_recovers_known_multiple_with_zero_rf() -> None:
    stk, idx = _series(300, 0.01, 1.5)
    b = cc.beta_from_prices(stk, idx, 0.0)
    assert b.raw == pytest.approx(1.5)
    assert b.adjusted == pytest.approx(0.67 * 1.5 + 0.33)
    assert b.weeks == 260


def test_beta_needs_enough_weeks() -> None:
    stk, idx = _series(100, 0.01, 1.0)
    with pytest.raises(cc.InsufficientData):
        cc.beta_from_prices(stk, idx, 0.07)


def test_weekly_closes_takes_last_day() -> None:
    days = [(date(2026, 11, 23), 1.0), (date(2026, 11, 27), 3.0), (date(2026, 11, 25), 2.0)]
    assert list(cc.weekly_closes(days).values()) == [3.0]


def test_ke_kd_wacc() -> None:
    assert cc.cost_of_equity(0.0691, 0.9, 0.055) == pytest.approx(0.0691 + 0.0495)
    assert cc.cost_of_debt(9.0, 100.0, 80.0, 0.07) == pytest.approx(0.10)
    assert cc.cost_of_debt(1.0, 100.0, 100.0, 0.07) == pytest.approx(0.07)   # floored
    assert cc.cost_of_debt(0.0, 0.0, 0.0, 0.07) == pytest.approx(0.07)
    w = cc.wacc(800.0, 200.0, 0.12, 0.09, 0.25)
    assert w.wacc == pytest.approx(0.8 * 0.12 + 0.2 * 0.09 * 0.75)


# ---------------------------------------------------------------- banks

RI = bank.ResidualIncomeInputs(book_value_0=1000.0, roe_0=0.17, roe_long=0.14, payout=0.25,
                               ke=0.13, g_terminal=0.05, shares=10.0)


def test_residual_income_by_hand() -> None:
    r = bank.residual_income(RI)
    y1 = r.rows[0]
    roe1 = 0.17 - 0.03 / 10
    assert y1.roe == pytest.approx(roe1)
    assert y1.residual_income == pytest.approx((roe1 - 0.13) * 1000)
    assert y1.book_value_close == pytest.approx(1000 * (1 + roe1 * 0.75))
    assert r.rows[-1].roe == pytest.approx(0.14)
    assert r.terminal_ri == pytest.approx(0.01 * r.rows[-1].book_value_close)
    total = 1000 + sum(x.pv_residual_income for x in r.rows) + r.terminal_ri / 0.08 / 1.13 ** 10
    assert r.equity_value == pytest.approx(total)


def test_roe_equal_ke_gives_book_value() -> None:
    r = bank.residual_income(replace(RI, roe_0=0.13, roe_long=0.13))
    assert r.equity_value == pytest.approx(1000.0)
    assert r.implied_pb == pytest.approx(1.0)


def test_justified_pb() -> None:
    assert bank.justified_pb(0.165, 0.1359, 0.07) == pytest.approx(0.095 / 0.0659)
    with pytest.raises(dcf.ConstraintError):
        bank.justified_pb(0.15, 0.05, 0.06)


def test_bank_refuses_negative_equity() -> None:
    with pytest.raises(dcf.ConstraintError):
        bank.residual_income(replace(RI, book_value_0=-5.0))
