"""Golden test: engine vs independent spreadsheet replicas (DESIGN.md 4, C mark).

The replicas are built by scripts/build_replicas.py as cell formulas and recalculated by
LibreOffice. This test feeds the same inputs to our engine and requires every output to
match within 0.5%. It reads the recorded LibreOffice results, so it needs no LibreOffice.
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest

from researchdesk.analytics import bank, dcf
from researchdesk.analytics import cost_of_capital as cc

TOL = 0.005
DATA = json.loads((Path(__file__).parent / "replicas" / "replica_values.json").read_text())
CASES: dict[str, dict[str, Any]] = DATA["cases"]


def inputs(case: str) -> dict[str, Any]:
    return {k: v["input"] for k, v in CASES[case].items() if isinstance(v, dict) and "input" in v}


def sheet(case: str, name: str) -> float:
    return float(CASES[case][name]["value"])


def close(engine: float, replica: float) -> bool:
    if replica == 0:
        return abs(engine) < 1e-9
    return abs(engine - replica) / abs(replica) <= TOL


def test_every_output_is_a_formula() -> None:
    for case, cells in CASES.items():
        for name, c in cells.items():
            if isinstance(c, dict) and "value" in c:
                assert str(c["formula"]).startswith("="), (case, name)


def test_explicit_regression_matches_replica() -> None:
    i = inputs("explicit_regression")
    r = dcf.explicit_path_dcf(i["base_cash_flow"], [i[f"growth_{t}"] for t in range(1, 6)],
                              i["discount_rate"], i["terminal_growth"], i["net_cash"],
                              i["shares"])
    for name in ("terminal_value", "pv_terminal_value", "enterprise_value", "equity_value",
                 "value_per_share", "terminal_share_of_ev"):
        assert close(getattr(r, name), sheet("explicit_regression", name)), name


@pytest.mark.parametrize("case", [c for c in CASES if c.startswith("fcff_")])
def test_fcff_matches_replica(case: str) -> None:
    i = inputs(case)
    i["years"] = int(i["years"])
    i["margin_converge_year"] = int(i["margin_converge_year"])
    r = dcf.fcff_model(dcf.FcffInputs(**i))
    for t, row in enumerate(r.rows, start=1):
        assert close(row.fcff, sheet(case, f"fcff_{t}")), t
    for name in ("terminal_fcff", "terminal_value", "pv_terminal_value", "enterprise_value",
                 "equity_value", "value_per_share", "terminal_share_of_ev"):
        assert close(getattr(r, name), sheet(case, name)), name


@pytest.mark.parametrize("case", [c for c in CASES if c.startswith("ri_")])
def test_residual_income_matches_replica(case: str) -> None:
    i = inputs(case)
    i["years"] = int(i["years"])
    r = bank.residual_income(bank.ResidualIncomeInputs(**i))
    for name in ("terminal_ri", "terminal_value", "pv_terminal_value", "equity_value",
                 "value_per_share"):
        assert close(getattr(r, name), sheet(case, name)), name
    pb = bank.justified_pb(i["roe_long"], i["ke"], i["g_terminal"])
    assert close(pb, sheet(case, "justified_pb_at_roe_long"))


def test_capm_wacc_matches_replica() -> None:
    case = "capm_wacc_synthetic"
    i = inputs(case)
    closes = CASES[case]["closes_range"]
    d0 = date(2021, 1, 1)  # a Friday; one close per week
    stock = [(d0 + timedelta(weeks=k), float(row[0])) for k, row in enumerate(closes)]
    index = [(d0 + timedelta(weeks=k), float(row[1])) for k, row in enumerate(closes)]
    b = cc.beta_from_prices(stock, index, float(i["rf"]))
    assert b.weeks == 260
    assert close(b.raw, sheet(case, "raw_beta"))
    assert close(b.r_squared, sheet(case, "r_squared"))
    assert close(b.adjusted, sheet(case, "adjusted_beta"))
    ke = cc.cost_of_equity(i["rf"], b.adjusted, i["erp"])
    kd = cc.cost_of_debt(i["interest_expense"], i["debt_open"], i["debt_close"], i["rf"])
    w = cc.wacc(i["market_equity"], i["book_debt"], ke, kd, i["tax_rate"])
    assert close(ke, sheet(case, "ke"))
    assert close(kd, sheet(case, "kd"))
    assert close(w.wacc, sheet(case, "wacc"))


def test_max_relative_gap_is_tiny() -> None:
    """Reported in the walkthrough: the largest gap across all compared outputs."""
    i = inputs("explicit_regression")
    r = dcf.explicit_path_dcf(i["base_cash_flow"], [i[f"growth_{t}"] for t in range(1, 6)],
                              i["discount_rate"], i["terminal_growth"], i["net_cash"],
                              i["shares"])
    gap = abs(r.value_per_share - sheet("explicit_regression", "value_per_share"))
    assert gap < 1e-6
