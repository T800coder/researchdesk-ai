"""Cross-source reconciliation (DESIGN.md section 6): Screener export vs Yahoo.

Rules
  * A field is compared only when both sources report it in the same currency.
  * Differences above 1% are listed as MISMATCH and block the S mark for that field.
  * Some differences are definitional (for example Yahoo's 'Total Debt' includes leases);
    the report says which, it never adjusts a number to make it agree.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from researchdesk.data import screener, yahoo
from researchdesk.data.store import Store

TOLERANCE_PCT = 1.0

# Screener field (or a sum of fields) -> Yahoo statement and line items, first found wins.
PAIRS: list[tuple[str, tuple[str, ...], str, tuple[str, ...]]] = [
    ("net_profit", ("net_profit",), "income",
     ("Net Income Common Stockholders", "Net Income")),
    ("shareholders_equity", ("equity_share_capital", "reserves"), "balance",
     ("Common Stock Equity", "Stockholders Equity")),
    ("total_assets", ("total_assets",), "balance", ("Total Assets",)),
    ("shares_outstanding", ("shares_outstanding",), "balance",
     ("Ordinary Shares Number", "Share Issued")),
]


@dataclass(frozen=True)
class Comparison:
    entity: str
    field: str
    period: str
    screener_value: float | None
    other_source: str
    other_item: str | None
    other_value: float | None
    diff_pct: float | None
    status: str  # MATCH, MISMATCH, SKIPPED_CURRENCY, MISSING


def _pct(a: float, b: float) -> float:
    base = max(abs(a), abs(b))
    return 0.0 if base == 0 else abs(a - b) / base * 100


def reconcile_statements(store: Store, entity: str, stmts: dict[str, Any]) -> list[Comparison]:
    out: list[Comparison] = []
    fin_ccy = (stmts.get("meta") or {}).get("financialCurrency")
    for name, parts, stmt, items in PAIRS:
        for period, lines in sorted((stmts.get(stmt) or {}).items()):
            vals = [store.value(entity, p, period, screener.SOURCE) for p in parts]
            sv = None if any(v is None for v in vals) else sum(v for v in vals if v is not None)
            item = next((i for i in items if lines.get(i) is not None), None)
            yv = None if item is None else lines[item]
            if yv is not None and name != "shares_outstanding":
                yv = yv / 1e7  # rupees -> crore
            if fin_ccy != "INR" and name != "shares_outstanding":
                out.append(Comparison(entity, name, period, sv, "yahoo", item, None, None,
                                      f"SKIPPED_CURRENCY({fin_ccy})"))
                continue
            if sv is None or yv is None:
                out.append(Comparison(entity, name, period, sv, "yahoo", item, yv, None,
                                      "MISSING"))
                continue
            d = _pct(sv, yv)
            out.append(Comparison(entity, name, period, sv, "yahoo", item, round(yv, 2),
                                  round(d, 3), "MATCH" if d <= TOLERANCE_PCT else "MISMATCH"))
    return out


def reconcile_year_end_prices(store: Store, entity: str, prices_csv: Path) -> list[Comparison]:
    """Screener's year-end price vs Yahoo's unadjusted close on or before the year end."""
    prices = yahoo.load_prices(prices_csv)
    out: list[Comparison] = []
    for d in store.get(entity, "price_at_year_end", screener.SOURCE):
        hit = yahoo.close_on_or_before(prices, d.period_end)
        if hit is None:
            out.append(Comparison(entity, "price_at_year_end", d.period_end, d.value, "yahoo",
                                  None, None, None, "MISSING"))
            continue
        day, close = hit
        diff = _pct(d.value, close)
        out.append(Comparison(entity, "price_at_year_end", d.period_end, d.value, "yahoo",
                              f"Close on {day}", round(close, 2), round(diff, 3),
                              "MATCH" if diff <= TOLERANCE_PCT else "MISMATCH"))
    return out
