"""Tests for the inputs builder, relative value, market risk and Gate 2 (P2 slice 2).

All data here is synthetic.
"""

from __future__ import annotations

import math
from datetime import date, timedelta
from pathlib import Path

import pytest

from researchdesk.analytics import dcf, relative, risk, tester
from researchdesk.analytics import inputs as I
from researchdesk.data.provenance import Datum, annual_available_from
from researchdesk.data.store import Store

YEARS = [f"{y}-03-31" for y in range(2020, 2027)]


def _company(store: Store, entity: str, bank_like: bool = False,
             drop: tuple[str, str] | None = None) -> None:
    rows = []
    for k, p in enumerate(YEARS):
        rev = 1000.0 * 1.1 ** k
        vals = {
            "revenue": rev, "profit_before_tax": 0.22 * rev, "interest_expense": 0.01 * rev,
            "other_income": 0.03 * rev, "tax": 0.25 * 0.22 * rev,
            "net_profit": 0.75 * 0.22 * rev, "equity_share_capital": 10.0,
            "reserves": 600.0 + 50 * k, "borrowings": 50.0, "cash_and_bank": 100.0,
            "investments": 60.0, "adjusted_shares": 10.0, "depreciation": 0.04 * rev,
            "dividend_amount": 0.5 * 0.75 * 0.22 * rev, "price_at_year_end": 200.0 + 10 * k,
            "cash_from_operations": 0.2 * rev, "total_assets": 900.0 + 50 * k,
        }
        for f, v in vals.items():
            if drop == (f, p):
                continue
            rows.append(Datum(entity, f, p, v, "INR_cr", I.SOURCE, "synthetic", "0" * 64, p,
                              annual_available_from(date.fromisoformat(p)).isoformat(),
                              "2026-11-30T00:00:00Z"))
    store.put(rows)


def _prices(n_days: int = 2400) -> tuple[list[tuple[date, float]], list[tuple[date, float]]]:
    d0 = date(2020, 6, 1)
    stock, index = [], []
    s = m = 100.0
    for i in range(n_days):
        d = d0 + timedelta(days=i)
        if d.weekday() >= 5:
            continue
        r = 0.01 * math.sin(i / 3.0)
        m *= 1 + r
        s *= 1 + 1.2 * r + 0.002 * math.cos(i / 5.0)
        stock.append((d, s))
        index.append((d, m))
    return stock, index


@pytest.fixture()
def ctx(tmp_path: Path) -> I.MarketContext:
    stock, index = _prices()
    rf = tmp_path / "rf.csv"
    rf.write_text("date,rate,source,url,verification,note\n2024-01-01,0.07,test,u,,\n")
    return I.MarketContext(stock[-1][0], stock, index, "test:STK", rf)


@pytest.fixture()
def store(tmp_path: Path) -> Store:
    s = Store(tmp_path / "t.sqlite")
    _company(s, "TST")
    return s


def test_fcff_inputs_by_hand(store: Store, ctx: I.MarketContext) -> None:
    model, inp = I.fcff_inputs(store, "TST", ctx)
    assert model is not None, inp.missing
    assert inp.latest_period == "2026-03-31"
    assert model.revenue_0 == pytest.approx(1000 * 1.1 ** 6)
    assert inp.v("revenue_cagr_5y") == pytest.approx(0.10)
    assert model.g_start == pytest.approx(0.10)
    assert model.margin_0 == pytest.approx(0.20)       # 0.22 + 0.01 - 0.03
    assert model.margin_target == pytest.approx(0.20)
    assert model.tax_0 == pytest.approx(0.25)
    ic = 10 + 900 + 50 - 160                             # FY26: equity + debt - cash-like
    assert model.cash == pytest.approx(160.0)
    assert model.sales_to_capital > 0
    assert inp.items["sales_to_capital"].formula.startswith("median over")
    assert model.roic_terminal == pytest.approx(
        sorted((1000 * 1.1 ** k) * 0.2 * 0.75 / (10 + 600 + 50 * k + 50 - 160)
               for k in range(2, 7))[2])
    assert ic > 0
    assert model.rf == pytest.approx(0.07)
    assert inp.v("ke") == pytest.approx(0.07 + inp.v("beta") * 0.055)
    assert any("minority_interest" in m for m in inp.missing)
    assert all(src for k, it in inp.items.items() if k != "minority_interest"
               for src in [it.sources])


def test_fcff_inputs_report_missing(tmp_path: Path, ctx: I.MarketContext) -> None:
    s = Store(tmp_path / "m.sqlite")
    _company(s, "GAP", drop=("tax", "2025-03-31"))
    model, inp = I.fcff_inputs(s, "GAP", ctx)
    assert model is None
    assert "tax for 2025-03-31" in inp.missing


def test_point_in_time_excludes_unpublished_year(store: Store, ctx: I.MarketContext) -> None:
    early = I.MarketContext(date(2026, 5, 1), ctx.stock_closes, ctx.index_closes,
                            ctx.price_source, ctx.rf_path)
    assert I.fiscal_years(store, "TST", "2026-05-01")[-1] == "2025-03-31"
    _, inp = I.fcff_inputs(store, "TST", early)
    assert inp.latest_period == "2025-03-31"


def test_bank_inputs(store: Store, ctx: I.MarketContext) -> None:
    model, inp = I.bank_inputs(store, "TST", ctx)
    assert model is not None, inp.missing
    eq25, eq26 = 10 + 600 + 250, 10 + 600 + 300
    assert model.book_value_0 == pytest.approx(eq26)
    assert model.roe_0 == pytest.approx(0.165 * 1000 * 1.1 ** 6 / ((eq25 + eq26) / 2))
    assert model.payout == pytest.approx(0.5)


def test_rf_fallback_is_stated(store: Store, ctx: I.MarketContext, tmp_path: Path) -> None:
    no_rf = I.MarketContext(ctx.valuation_date, ctx.stock_closes, ctx.index_closes,
                            ctx.price_source, tmp_path / "none.csv")
    _, inp = I.fcff_inputs(store, "TST", no_rf)
    assert inp.v("rf") == pytest.approx(0.0691)
    assert any("D12 fallback" in n for n in inp.notes)


def test_relative_own_history() -> None:
    items = {"pe_median_5y": 20.0, "eps_0": 10.0, "pb_median_5y": 4.0, "bvps_0": 40.0,
             "ev_ebitda_median_5y": 10.0, "ebitda_0": 30.0, "debt": 50.0, "cash": 150.0,
             "diluted_shares": 2.0}
    r = relative.own_history(items, non_financial=True)
    assert r.by_method == {"pe": 200.0, "pb": 160.0, "ev_ebitda": 200.0}
    assert r.value_per_share == 200.0
    b = relative.own_history(items, non_financial=False)
    assert "ev_ebitda" not in b.by_method and b.value_per_share == 180.0


def test_risk_metrics() -> None:
    assert risk.max_drawdown([100, 120, 90, 130, 65]) == pytest.approx(-0.5)
    flat = [100.0 * 1.001 ** i for i in range(300)]
    assert risk.annual_volatility(flat) == pytest.approx(0.0, abs=1e-9)
    alt = [100.0 * (1.01 if i % 2 else 1.0) for i in range(300)]
    v = risk.ewma_var(alt)
    sigma = abs(math.log(1.01))
    assert 0.5 * risk.Z_95 * sigma < v < 1.5 * risk.Z_95 * sigma
    with pytest.raises(risk.InsufficientData):
        risk.annual_volatility([1.0, 2.0])


def test_gate_rules() -> None:
    g = tester.GateResult()
    tester.method_fit(g, "bank", "fcff")
    tester.method_fit(g, "conglomerate", "none")
    tester.method_fit(g, "non_financial", "fcff")
    assert [c.status for c in g.checks] == ["FAIL", "FAIL", "PASS"]
    assert not g.passed

    g = tester.GateResult()
    tester.terminal_share(g, 0.80)
    tester.implied_multiple(g, 500.0, 10.0, 20.0)       # 50 vs 20 -> 2.5x
    assert tester.extreme_gap(g, 160.0, 100.0)
    tester.method_dispersion(g, 100.0, 150.0)
    assert g.warnings == ["terminal_value_share", "implied_multiple", "extreme_gap",
                          "method_dispersion"]
    assert g.passed and g.confidence == "low"

    g = tester.GateResult()
    tester.input_sanity(g, {"x": "PASS"}, "2024-03-31", "2026-11-27", {"a": "INR_cr"}, [])
    assert g.checks[0].status == "FAIL"                 # older than 15 months
    tester.input_audit(g, {"2024-03-31": 100, "2025-03-31": 200}, set(), "2026-11-27",
                       "2026-11-27", {"a": "INR_cr"})
    assert g.checks[1].status == "WARN"
    tester.input_audit(g, {"2024-03-31": 100, "2025-03-31": 200}, {"2025-03-31"},
                       "2026-11-27", "2026-11-27", {"a": "INR_cr"})
    assert g.checks[2].status == "PASS"


def test_math_validity_from_constraint_error() -> None:
    g = tester.GateResult()
    try:
        dcf.fcff_model(dcf.FcffInputs(1000, 0.1, 0.09, 0.2, 0.2, 0.25, 2, 0.15, 0.12, 0.07,
                                      0, 0, 0, 10))
    except dcf.ConstraintError as e:
        tester.math_validity(g, str(e), {})
    assert g.checks[0].status == "FAIL" and "g_terminal_le_rf" in g.checks[0].detail


def test_peer_multiples_and_relative(tmp_path: Path) -> None:
    s = Store(tmp_path / "p.sqlite")
    _company(s, "AAA")
    _company(s, "BBB")
    peers = tmp_path / "peers.csv"
    peers.write_text("ticker,peer_group,note\nAAA,g,\nBBB,g,\nCCC,h,\n")
    assert I.peer_group(peers, "AAA") == ["BBB"]
    mults, notes = I.peer_multiples(s, ["BBB", "ZZZ"], "2026-03-31", ebitda=True)
    rev = 1000 * 1.1 ** 6
    eps = 0.165 * rev / 10
    assert mults["BBB"]["pe"] == pytest.approx(260.0 / eps)
    assert mults["BBB"]["pb"] == pytest.approx(260.0 / (910 / 10))
    ebitda = 0.20 * rev + 0.04 * rev
    assert mults["BBB"]["ev_ebitda"] == pytest.approx((2600 + 50 - 160) / ebitda)
    assert notes == ["ZZZ: no price or shares at 2026-03-31"]
    med = I.peer_medians({"x": {"pe": 10.0}, "y": {"pe": 30.0, "pb": 2.0}, "z": {"pe": 20.0}})
    assert med == {"pe": 20.0, "pb": 2.0}
    own = relative.own_history({"pe_median_5y": 10.0, "eps_0": 5.0}, non_financial=False)
    both = relative.with_peers(own, {"eps_0": 5.0, "bvps_0": 40.0}, {"pe": 20.0, "pb": 3.0},
                               non_financial=False, peers=["x"])
    assert both.by_method == {"pe": 50.0, "peer_pe": 100.0, "peer_pb": 120.0}
    assert both.value_per_share == 100.0


def test_bank_inputs_tolerate_a_skipped_past_dividend(tmp_path: Path,
                                                      ctx: I.MarketContext) -> None:
    s = Store(tmp_path / "d.sqlite")
    _company(s, "SKIP", drop=("dividend_amount", "2025-03-31"))
    model, inp = I.bank_inputs(s, "SKIP", ctx)
    assert model is not None, inp.missing
    s2 = Store(tmp_path / "e.sqlite")
    _company(s2, "LAST", drop=("dividend_amount", "2026-03-31"))
    model2, inp2 = I.bank_inputs(s2, "LAST", ctx)
    assert model2 is None and "dividend_amount for 2026-03-31" in inp2.missing
