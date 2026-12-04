"""Parser, store and identity checks, on a SYNTHETIC workbook built here (not real data)."""

from datetime import datetime
from pathlib import Path

import openpyxl
import pytest

from researchdesk.data import screener
from researchdesk.data.checks import market_cap_check, run_identity_checks
from researchdesk.data.store import Store

D1, D2 = datetime(2025, 3, 31), datetime(2026, 3, 31)


def make_export(path: Path, *, break_balance: bool = False, extra_label: bool = False) -> None:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Data Sheet"
    rows: list[list[object]] = [
        ["COMPANY NAME", "SYNTHETIC LTD"], ["META"], ["Current Price", 100.0],
        ["Market Capitalization", 1000.0],
        ["PROFIT & LOSS"], ["Report Date", D1, D2], ["Sales", 500.0, 600.0],
        ["Raw Material Cost", None, None], ["Profit before tax", 100.0, 120.0],
        ["Tax", 25.0, 30.0], ["Net profit", 75.0, 90.0],
        ["Quarters"], ["Report Date", D2], ["Sales", 150.0],
        ["BALANCE SHEET"], ["Report Date", D1, D2],
        ["Equity Share Capital", 100.0, 100.0], ["Reserves", 300.0, 380.0],
        ["Borrowings", 50.0, 40.0], ["Other Liabilities", 50.0, 80.0],
        ["Total", 500.0, 600.0], ["Net Block", 200.0, 220.0],
        ["Capital Work in Progress", None, 10.0], ["Investments", 100.0, 120.0],
        ["Other Assets", 200.0, 250.0 if break_balance else 250.0],
        ["Total", 500.0, 650.0 if break_balance else 600.0],
        ["No. of Equity Shares", 1e9, 1e9], ["Face value", 1.0, 1.0],
        ["CASH FLOW:"], ["Report Date", D1, D2],
        ["Cash from Operating Activity", 80.0, 95.0],
        ["Cash from Investing Activity", -30.0, -40.0],
        ["Cash from Financing Activity", -20.0, -25.0], ["Net Cash Flow", 30.0, 30.0],
        ["PRICE:", 90.0, 100.0], ["DERIVED:"], ["Adjusted Equity Shares in Cr", 100.0, 100.0],
    ]
    if extra_label:
        rows.insert(9, ["Mystery Item", 1.0, 2.0])
    for r in rows:
        ws.append(r)
    wb.save(path)


def test_parse_maps_fields_units_and_provenance(tmp_path: Path) -> None:
    f = tmp_path / "SYN.xlsx"
    make_export(f)
    res = screener.parse_export(f, "SYN", fetched_at="2026-11-29T15:00:00+00:00")
    by = {(d.field, d.period_end): d for d in res.data}
    rev = by[("revenue", "2026-03-31")]
    assert rev.value == 600.0 and rev.unit == "INR_cr"
    assert rev.available_from == "2026-06-29"  # 90 days after year end
    assert rev.source_ref.startswith("SYN.xlsx#Data Sheet!") and len(rev.source_sha256) == 64
    assert by[("total_assets", "2026-03-31")].value == 600.0
    assert by[("total_liabilities_and_equity", "2026-03-31")].value == 600.0
    assert by[("price_at_year_end", "2025-03-31")].value == 90.0
    assert ("raw_material_cost", "2026-03-31") not in by  # blank is skipped, not zero
    assert res.blank_cells == 3
    assert not any(d.period_end == "2026-03-31" and d.value == 150.0 for d in res.data)  # quarters
    assert res.snapshot == {"current_price": 100.0, "market_cap": 1000.0}


def test_unknown_label_is_reported_not_guessed(tmp_path: Path) -> None:
    f = tmp_path / "SYN.xlsx"
    make_export(f, extra_label=True)
    res = screener.parse_export(f, "SYN")
    assert res.unmapped_labels == ["PL:Mystery Item"]


def test_identity_checks_pass_on_consistent_data(tmp_path: Path) -> None:
    f = tmp_path / "SYN.xlsx"
    make_export(f)
    store = Store(tmp_path / "db.sqlite")
    store.put(screener.parse_export(f, "SYN").data)
    results = run_identity_checks(store, "SYN", screener.SOURCE)
    assert {r.status for r in results} == {"PASS", "INFO"}
    assert len([r for r in results if r.check == "balance_sheet_totals_equal"]) == 2


def test_identity_checks_catch_a_broken_balance_sheet(tmp_path: Path) -> None:
    f = tmp_path / "SYN.xlsx"
    make_export(f, break_balance=True)
    store = Store(tmp_path / "db.sqlite")
    store.put(screener.parse_export(f, "SYN").data)
    failed = {(r.check, r.period) for r in run_identity_checks(store, "SYN", screener.SOURCE)
              if r.status == "FAIL"}
    assert ("balance_sheet_totals_equal", "2026-03-31") in failed
    assert ("asset_side_sums_to_total", "2026-03-31") in failed


def test_store_upsert_keeps_one_row_per_key(tmp_path: Path) -> None:
    f = tmp_path / "SYN.xlsx"
    make_export(f)
    store = Store(tmp_path / "db.sqlite")
    data = screener.parse_export(f, "SYN").data
    store.put(data)
    store.put(data)
    assert len(store.get("SYN", "revenue")) == 2
    assert store.value("SYN", "revenue", "2026-03-31", screener.SOURCE) == 600.0


@pytest.mark.parametrize("cap,status", [(10000.0, "PASS"), (10300.0, "FAIL")])
def test_market_cap_check(cap: float, status: str) -> None:
    assert market_cap_check(100.0, 1e9, cap, "x").status == status


def test_rejects_file_without_data_sheet(tmp_path: Path) -> None:
    f = tmp_path / "bad.xlsx"
    openpyxl.Workbook().save(f)
    with pytest.raises(ValueError):
        screener.parse_export(f, "BAD")
