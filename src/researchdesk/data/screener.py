"""Parse a Screener.in Excel export (the 'Data Sheet' tab) into provenance-tagged data.

The export is downloaded by the owner from their own logged-in account and kept under
data/raw/ (never committed). Every value keeps the file hash and its exact cell.
Blank cells are skipped, never read as zero. Unknown labels are reported, never guessed.
Quarterly rows are not ingested yet (annual data only in P1).
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import openpyxl

from researchdesk.data.provenance import Datum, annual_available_from

SOURCE = "screener_export"
SHEET = "Data Sheet"

# (section, label) -> (canonical field, unit). "Total" appears twice in the balance sheet,
# so the second occurrence is mapped by position (see _BS_TOTALS).
ANNUAL_FIELDS: dict[tuple[str, str], tuple[str, str]] = {
    ("PL", "Sales"): ("revenue", "INR_cr"),
    ("PL", "Raw Material Cost"): ("raw_material_cost", "INR_cr"),
    ("PL", "Change in Inventory"): ("change_in_inventory", "INR_cr"),
    ("PL", "Power and Fuel"): ("power_and_fuel", "INR_cr"),
    ("PL", "Other Mfr. Exp"): ("other_manufacturing_expenses", "INR_cr"),
    ("PL", "Employee Cost"): ("employee_cost", "INR_cr"),
    ("PL", "Selling and admin"): ("selling_and_admin", "INR_cr"),
    ("PL", "Other Expenses"): ("other_expenses", "INR_cr"),
    ("PL", "Other Income"): ("other_income", "INR_cr"),
    ("PL", "Depreciation"): ("depreciation", "INR_cr"),
    ("PL", "Interest"): ("interest_expense", "INR_cr"),
    ("PL", "Profit before tax"): ("profit_before_tax", "INR_cr"),
    ("PL", "Tax"): ("tax", "INR_cr"),
    ("PL", "Net profit"): ("net_profit", "INR_cr"),
    ("PL", "Dividend Amount"): ("dividend_amount", "INR_cr"),
    ("BS", "Equity Share Capital"): ("equity_share_capital", "INR_cr"),
    ("BS", "Reserves"): ("reserves", "INR_cr"),
    ("BS", "Borrowings"): ("borrowings", "INR_cr"),
    ("BS", "Other Liabilities"): ("other_liabilities", "INR_cr"),
    ("BS", "Net Block"): ("net_block", "INR_cr"),
    ("BS", "Capital Work in Progress"): ("capital_work_in_progress", "INR_cr"),
    ("BS", "Investments"): ("investments", "INR_cr"),
    ("BS", "Other Assets"): ("other_assets", "INR_cr"),
    ("BS", "Receivables"): ("receivables", "INR_cr"),
    ("BS", "Inventory"): ("inventory", "INR_cr"),
    ("BS", "Cash & Bank"): ("cash_and_bank", "INR_cr"),
    ("BS", "No. of Equity Shares"): ("shares_outstanding", "shares"),
    ("BS", "New Bonus Shares"): ("new_bonus_shares", "shares"),
    ("BS", "Face value"): ("face_value", "INR"),
    ("CF", "Cash from Operating Activity"): ("cash_from_operations", "INR_cr"),
    ("CF", "Cash from Investing Activity"): ("cash_from_investing", "INR_cr"),
    ("CF", "Cash from Financing Activity"): ("cash_from_financing", "INR_cr"),
    ("CF", "Net Cash Flow"): ("net_cash_flow", "INR_cr"),
}
_BS_TOTALS = ("total_liabilities_and_equity", "total_assets")
_SECTIONS = {"PROFIT & LOSS": "PL", "Quarters": "Q", "BALANCE SHEET": "BS", "CASH FLOW:": "CF"}
# Rows aligned to the annual P&L dates even though they have no 'Report Date' row.
_ALIGNED_ROWS = {"PRICE:": ("price_at_year_end", "INR"),
                 "Adjusted Equity Shares in Cr": ("adjusted_shares", "shares_cr")}
_IGNORED = {"COMPANY NAME", "LATEST VERSION", "CURRENT VERSION", "META", "Number of shares",
            "Face Value", "Current Price", "Market Capitalization", "Report Date", "DERIVED:"}


@dataclass
class ParseResult:
    entity: str
    file_sha256: str
    data: list[Datum] = field(default_factory=list)
    unmapped_labels: list[str] = field(default_factory=list)
    blank_cells: int = 0
    snapshot: dict[str, float] = field(default_factory=dict)


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _as_date(v: Any) -> date | None:
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    return None


def parse_export(path: Path, entity: str, fetched_at: str | None = None) -> ParseResult:
    sha = file_sha256(path)
    if fetched_at is None:
        mtime = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
        fetched_at = mtime.isoformat(timespec="seconds")
    wb = openpyxl.load_workbook(path, data_only=True, read_only=False)
    if SHEET not in wb.sheetnames:
        raise ValueError(f"{path.name}: no '{SHEET}' sheet; not a Screener export?")
    ws = wb[SHEET]
    res = ParseResult(entity=entity, file_sha256=sha)

    section = ""
    dates: dict[str, list[tuple[int, date]]] = {}
    bs_total_seen = 0

    def emit(fname: str, unit: str, row: tuple[Any, ...], cols: list[tuple[int, date]]) -> None:
        for col, d in cols:
            cell = row[col]
            if cell.value is None:
                res.blank_cells += 1
                continue
            res.data.append(Datum(
                entity=entity, field=fname, period_end=d.isoformat(),
                value=float(cell.value), unit=unit, source=SOURCE,
                source_ref=f"{path.name}#{SHEET}!{cell.coordinate}", source_sha256=sha,
                as_of=d.isoformat(), available_from=annual_available_from(d).isoformat(),
                fetched_at=fetched_at,
            ))

    for row in ws.iter_rows():
        label = row[0].value
        if label is None:
            continue
        label = str(label).strip()
        if label in _SECTIONS:
            section = _SECTIONS[label]
            continue
        if label == "Current Price" and row[1].value is not None:
            res.snapshot["current_price"] = float(row[1].value)
        if label == "Market Capitalization" and row[1].value is not None:
            res.snapshot["market_cap"] = float(row[1].value)
        if label == "Report Date":
            dates[section] = [(i, d) for i, c in enumerate(row[1:], 1)
                              if (d := _as_date(c.value)) is not None]
            continue
        if label in _ALIGNED_ROWS:
            emit(*_ALIGNED_ROWS[label], row, dates.get("PL", []))
            continue
        if label in _IGNORED or section == "Q":
            continue
        if section == "BS" and label == "Total":
            emit(_BS_TOTALS[bs_total_seen], "INR_cr", row, dates.get("BS", []))
            bs_total_seen += 1
            continue
        key = (section, label)
        if key in ANNUAL_FIELDS:
            emit(*ANNUAL_FIELDS[key], row, dates.get(section, []))
        else:
            res.unmapped_labels.append(f"{section}:{label}")
    return res
