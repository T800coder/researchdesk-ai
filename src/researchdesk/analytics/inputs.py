"""Build model inputs from stored, provenance-tagged data (DESIGN.md 7.1 to 7.3).

Every input the models use is returned as an ``Input``: its value, the formula that
produced it and the exact stored fields (entity, field, period, source) it came from. A
value that cannot be derived is listed under ``missing``; the run is then DEGRADED and the
report says what is missing. Nothing is filled in silently.

Definitions (all from the consolidated Screener export, Rs Cr):

    EBIT              = profit before tax + interest - other income
                        (operating; other income is excluded because cash and investments
                        are added back in the equity bridge, so counting their income too
                        would double count)
    tax rate          = tax / profit before tax
    equity (book)     = equity share capital + reserves
    cash-like         = cash and bank + investments
    invested capital  = equity + borrowings - cash-like            (year end)
    ROIC              = EBIT * (1 - tax rate) / invested capital
    sales to capital  = revenue / invested capital
    EPS               = net profit / adjusted shares
    ROE               = net profit / average of opening and closing equity
    payout            = dividend amount / net profit
"""

from __future__ import annotations

import csv
import statistics
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from researchdesk.analytics import cost_of_capital as cc
from researchdesk.analytics.bank import ResidualIncomeInputs
from researchdesk.analytics.dcf import FcffInputs
from researchdesk.data.store import Store

SOURCE = "screener_export"
HISTORY_YEARS = 5
G_START_CAP = 0.20
G_TERMINAL = 0.055        # decision D26 (DESIGN.md 16): same as the Financial Modelling DCF
ERP_FALLBACK = 0.055      # D12
RF_FALLBACK = 0.0691      # D12
MAX_DATA_AGE_DAYS = 456   # 15 months (Gate 2 input sanity)


@dataclass(frozen=True)
class Input:
    name: str
    value: float
    unit: str
    formula: str
    sources: list[str]


@dataclass
class InputSet:
    entity: str
    valuation_date: str
    items: dict[str, Input] = field(default_factory=dict)
    missing: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    latest_period: str = ""

    def add(self, name: str, value: float, unit: str, formula: str,
            sources: list[str]) -> float:
        self.items[name] = Input(name, value, unit, formula, sources)
        return value

    def v(self, name: str) -> float:
        return self.items[name].value


# ------------------------------------------------------------------ helpers

def series(store: Store, entity: str, fld: str) -> dict[str, float]:
    return {d.period_end: d.value for d in store.get(entity, fld, SOURCE)}


def ref(entity: str, fld: str, period: str) -> str:
    return f"{SOURCE}:{entity}:{fld}:{period}"


def fiscal_years(store: Store, entity: str, valuation_date: str) -> list[str]:
    """Fiscal year ends whose results were public by the valuation date (point in time)."""
    rows = store.get(entity, "revenue", SOURCE)
    return sorted(d.period_end for d in rows if d.available_from <= valuation_date)


def load_closes(csv_path: Path, column: str = "Close") -> list[tuple[date, float]]:
    """Daily closes from a yfinance CSV. 'Close' is split- and bonus-adjusted, not
    dividend-adjusted; the same column is used for stocks and the index."""
    out: list[tuple[date, float]] = []
    with csv_path.open(newline="") as f:
        for row in csv.DictReader(f):
            if row.get(column):
                out.append((date.fromisoformat(row["Date"][:10]), float(row[column])))
    return out


def complete_sessions(closes: list[tuple[date, float]], fetched_at_utc: str
                      ) -> list[tuple[date, float]]:
    """Drop a row for a trading session that had not closed when the file was fetched.

    NSE closes at 15:30 IST (10:00 UTC). A fetch before that time on a trading day returns
    an intraday price as that day's "close"; it is not final, so it is removed.
    """
    ts = datetime.fromisoformat(fetched_at_utc)
    ist = ts + timedelta(hours=5, minutes=30)
    if closes and closes[-1][0] == ist.date() and (ist.hour, ist.minute) < (15, 30):
        return closes[:-1]
    return closes


def history(store: Store, entity: str, years: list[str]) -> dict[str, dict[str, float]]:
    """Statement history for the given fiscal years (the fields the analytics use)."""
    return _hist(InputSet(entity, ""), store, years)


def close_on_or_before(closes: list[tuple[date, float]], day: date) -> tuple[date, float]:
    eligible = [c for c in closes if c[0] <= day]
    if not eligible:
        raise ValueError(f"no close on or before {day}")
    return max(eligible, key=lambda c: c[0])


def load_risk_free(path: Path, day: date) -> tuple[float, str] | None:
    """Latest curated 10-year G-sec yield on or before ``day``: (rate, source note)."""
    if not path.exists():
        return None
    best: tuple[date, float, str] | None = None
    with path.open(newline="") as f:
        for row in csv.DictReader(f):
            d = date.fromisoformat(row["date"])
            if d <= day and (best is None or d > best[0]):
                best = (d, float(row["rate"]), f"{row['source']} {row['url']} ({row['date']})")
    return None if best is None else (best[1], best[2])


# ------------------------------------------------------------------ common pieces

@dataclass(frozen=True)
class MarketContext:
    valuation_date: date
    stock_closes: list[tuple[date, float]]
    index_closes: list[tuple[date, float]]
    price_source: str
    rf_path: Path


def add_market(inp: InputSet, ctx: MarketContext) -> None:
    """Price, risk-free rate, ERP and Blume-adjusted beta."""
    d, px = close_on_or_before(ctx.stock_closes, ctx.valuation_date)
    inp.add("price", px, "INR", "last close on or before the valuation date",
            [f"{ctx.price_source}:{d.isoformat()}"])
    rf = load_risk_free(ctx.rf_path, ctx.valuation_date)
    if rf is None:
        inp.add("rf", RF_FALLBACK, "ratio", "D12 fallback (no curated yield on file)",
                ["DESIGN.md D12"])
        inp.notes.append("rf: D12 fallback 6.91% used; no point-in-time yield on file")
    else:
        inp.add("rf", rf[0], "ratio", "10-year G-sec yield, latest on or before valuation "
                "date", [rf[1]])
    inp.add("erp", ERP_FALLBACK, "ratio", "D12: 5.5% as in the Financial Modelling project",
            ["DESIGN.md D12"])
    inp.notes.append("ERP 5.5% is the D12 assumption carried from the Financial Modelling "
                     "project; it has no independent source (audit M17)")
    window = [c for c in ctx.stock_closes if c[0] <= ctx.valuation_date]
    iwindow = [c for c in ctx.index_closes if c[0] <= ctx.valuation_date]
    try:
        b = cc.beta_from_prices(window, iwindow, inp.v("rf"))
    except cc.InsufficientData as e:
        inp.missing.append(f"beta: {e}")
        return
    srcs = [ctx.price_source, "yahoo:^NSEI Close"]
    inp.add("beta_raw", b.raw, "ratio", "OLS slope, weekly excess returns vs Nifty 50, "
            f"{b.weeks} weeks to ISO week {b.last_week}", srcs)
    inp.add("beta_r_squared", b.r_squared, "ratio", "R^2 of the same regression", srcs)
    inp.add("beta", b.adjusted, "ratio", "Blume: 0.67 * raw + 0.33", ["beta_raw"])
    inp.add("ke", cc.cost_of_equity(inp.v("rf"), b.adjusted, inp.v("erp")), "ratio",
            "rf + beta * ERP", ["rf", "beta", "erp"])


def _hist(inp: InputSet, store: Store, years: list[str]) -> dict[str, dict[str, float]]:
    flds = ("revenue", "profit_before_tax", "interest_expense", "other_income", "tax",
            "net_profit", "equity_share_capital", "reserves", "borrowings", "cash_and_bank",
            "investments", "adjusted_shares", "depreciation", "dividend_amount",
            "price_at_year_end", "cash_from_operations", "total_assets")
    return {f: {p: v for p, v in series(store, inp.entity, f).items() if p in years}
            for f in flds}


def _need(inp: InputSet, h: dict[str, dict[str, float]], flds: list[str],
          periods: list[str]) -> bool:
    ok = True
    for f in flds:
        for p in periods:
            if p not in h[f]:
                inp.missing.append(f"{f} for {p}")
                ok = False
    return ok


def _median_input(inp: InputSet, name: str, values: dict[str, float], unit: str,
                  formula: str, flds: list[str]) -> float:
    srcs = [ref(inp.entity, f, p) for p in sorted(values) for f in flds]
    return inp.add(name, statistics.median(values.values()), unit,
                   f"median over {', '.join(sorted(values))} of {formula}", srcs)


# ------------------------------------------------------------------ non-financials

def fcff_inputs(store: Store, entity: str, ctx: MarketContext) -> tuple[FcffInputs | None,
                                                                           InputSet]:
    vd = ctx.valuation_date.isoformat()
    inp = InputSet(entity, vd)
    years = fiscal_years(store, entity, vd)
    if len(years) < HISTORY_YEARS + 1:
        inp.missing.append(f"need {HISTORY_YEARS + 1} fiscal years, have {len(years)}")
        return None, inp
    last, first = years[-1], years[-1 - HISTORY_YEARS]
    window = years[-HISTORY_YEARS:]
    h = _hist(inp, store, years)
    need = ["revenue", "profit_before_tax", "interest_expense", "other_income", "tax",
            "equity_share_capital", "reserves", "borrowings", "cash_and_bank", "investments",
            "adjusted_shares"]
    if not _need(inp, h, need, window) or not _need(inp, h, ["revenue"], [first]):
        return None, inp
    add_market(inp, ctx)
    if "ke" not in inp.items:
        return None, inp

    def ebit(p: str) -> float:
        return (h["profit_before_tax"][p] + h["interest_expense"][p]
                - h["other_income"][p])

    def tax_rate(p: str) -> float:
        return h["tax"][p] / h["profit_before_tax"][p]

    def cash_like(p: str) -> float:
        return h["cash_and_bank"][p] + h["investments"][p]

    def invested(p: str) -> float:
        return (h["equity_share_capital"][p] + h["reserves"][p] + h["borrowings"][p]
                - cash_like(p))

    cagr = (h["revenue"][last] / h["revenue"][first]) ** (1 / HISTORY_YEARS) - 1
    inp.add("revenue_cagr_5y", cagr, "ratio", f"(revenue {last} / revenue {first})^(1/5) - 1",
            [ref(entity, "revenue", last), ref(entity, "revenue", first)])
    g_start = inp.add("g_start", min(cagr, G_START_CAP), "ratio",
                      "5-year revenue CAGR capped at 20% (no cited guidance yet)",
                      ["revenue_cagr_5y"])
    inp.notes.append("g_start uses the 5-year CAGR; management guidance enters only when "
                     "the Filings agent cites it (P3)")
    inp.add("revenue_0", h["revenue"][last], "INR_cr", f"revenue {last}",
            [ref(entity, "revenue", last)])
    m0 = inp.add("margin_0", ebit(last) / h["revenue"][last], "ratio",
                 f"EBIT / revenue, {last}",
                 [ref(entity, f, last) for f in ("profit_before_tax", "interest_expense",
                                                 "other_income", "revenue")])
    mt = _median_input(inp, "margin_target", {p: ebit(p) / h["revenue"][p] for p in window},
                       "ratio", "EBIT / revenue",
                       ["profit_before_tax", "interest_expense", "other_income", "revenue"])
    t0 = inp.add("tax_0", tax_rate(last), "ratio", f"tax / PBT, {last}",
                 [ref(entity, "tax", last), ref(entity, "profit_before_tax", last)])
    ics = {p: invested(p) for p in window}
    if min(ics.values()) <= 0:
        inp.missing.append("invested capital not positive in every year; sales-to-capital "
                           "and ROIC undefined")
        return None, inp
    s2c = _median_input(inp, "sales_to_capital", {p: h["revenue"][p] / ics[p] for p in window},
                        "ratio", "revenue / invested capital",
                        ["revenue", "equity_share_capital", "reserves", "borrowings",
                         "cash_and_bank", "investments"])
    roic = _median_input(inp, "roic_terminal",
                         {p: ebit(p) * (1 - tax_rate(p)) / ics[p] for p in window}, "ratio",
                         "EBIT * (1 - tax rate) / invested capital",
                         ["profit_before_tax", "interest_expense", "other_income", "tax",
                          "equity_share_capital", "reserves", "borrowings", "cash_and_bank",
                          "investments"])
    inp.notes.append("ROIC_terminal = 5-year median ROIC (decision D27); the reinvestment "
                     "needed for terminal growth is g / ROIC")
    shares = inp.add("diluted_shares", h["adjusted_shares"][last], "shares_cr",
                     f"adjusted shares {last} (basic; diluted count not in source)",
                     [ref(entity, "adjusted_shares", last)])
    inp.notes.append("share count is basic, not diluted: the source has no diluted count")
    debt = inp.add("debt", h["borrowings"][last], "INR_cr", f"borrowings {last} (includes "
                   "lease liabilities)", [ref(entity, "borrowings", last)])
    cash = inp.add("cash", cash_like(last), "INR_cr", f"cash and bank + investments {last}",
                   [ref(entity, "cash_and_bank", last), ref(entity, "investments", last)])
    inp.add("minority_interest", 0.0, "INR_cr", "not in source", [])
    inp.missing.append("minority_interest: not in the Screener export; 0 used, stated")
    rf, ke = inp.v("rf"), inp.v("ke")
    debt_prev = h["borrowings"].get(years[-2], debt)
    kd = inp.add("kd", cc.cost_of_debt(h["interest_expense"][last], debt_prev, debt, rf),
                 "ratio", "interest / average borrowings, floored at rf",
                 [ref(entity, "interest_expense", last), ref(entity, "borrowings", last),
                  ref(entity, "borrowings", years[-2])])
    mcap = inp.add("market_equity", inp.v("price") * shares, "INR_cr", "price * shares",
                   ["price", "diluted_shares"])
    w = cc.wacc(mcap, debt, ke, kd, t0)
    inp.add("wacc", w.wacc, "ratio", "E/(D+E) Ke + D/(D+E) Kd (1 - t)",
            ["market_equity", "debt", "ke", "kd", "tax_0"])
    model = FcffInputs(revenue_0=inp.v("revenue_0"), g_start=g_start, g_terminal=G_TERMINAL,
                       margin_0=m0, margin_target=mt, tax_0=t0, sales_to_capital=s2c,
                       roic_terminal=roic, wacc=w.wacc, rf=rf, debt=debt, cash=cash,
                       minority_interest=0.0, diluted_shares=shares)
    inp.add("g_terminal", G_TERMINAL, "ratio", "decision D26: 5.5%, must not exceed rf",
            ["DESIGN.md D26"])
    _add_history_for_relative(inp, h, window, entity, ebitda=True)
    return model, inp


# ------------------------------------------------------------------ banks and NBFCs

def bank_inputs(store: Store, entity: str, ctx: MarketContext) -> tuple[
        ResidualIncomeInputs | None, InputSet]:
    vd = ctx.valuation_date.isoformat()
    inp = InputSet(entity, vd)
    years = fiscal_years(store, entity, vd)
    if len(years) < HISTORY_YEARS + 1:
        inp.missing.append(f"need {HISTORY_YEARS + 1} fiscal years, have {len(years)}")
        return None, inp
    last = years[-1]
    window = years[-HISTORY_YEARS:]
    h = _hist(inp, store, years)
    need = ["net_profit", "equity_share_capital", "reserves", "adjusted_shares"]
    # The payout uses only the latest year's dividend, so only that year is required. A
    # blank dividend in an earlier year (a bank that skipped its dividend) is not a gap.
    if (not _need(inp, h, need, window)
            or not _need(inp, h, need[1:3], [years[-1 - HISTORY_YEARS]])
            or not _need(inp, h, ["dividend_amount"], [last])):
        return None, inp
    add_market(inp, ctx)
    if "ke" not in inp.items:
        return None, inp

    def equity(p: str) -> float:
        return h["equity_share_capital"][p] + h["reserves"][p]

    def roe(p: str) -> float:
        prev = years[years.index(p) - 1]
        return h["net_profit"][p] / ((equity(prev) + equity(p)) / 2)

    bv0 = inp.add("book_value_0", equity(last), "INR_cr",
                  f"equity share capital + reserves, {last} (reserves include the ESOP "
                  "outstanding account)",
                  [ref(entity, "equity_share_capital", last), ref(entity, "reserves", last)])
    r0 = inp.add("roe_0", roe(last), "ratio", f"net profit / average equity, {last}",
                 [ref(entity, f, p) for f in ("net_profit", "equity_share_capital",
                                              "reserves") for p in (years[-2], last)])
    rl = _median_input(inp, "roe_long", {p: roe(p) for p in window}, "ratio",
                       "net profit / average equity",
                       ["net_profit", "equity_share_capital", "reserves"])
    payout = inp.add("payout", h["dividend_amount"][last] / h["net_profit"][last], "ratio",
                     f"dividend amount / net profit, {last}",
                     [ref(entity, "dividend_amount", last), ref(entity, "net_profit", last)])
    shares = inp.add("shares", h["adjusted_shares"][last], "shares_cr",
                     f"adjusted shares {last}", [ref(entity, "adjusted_shares", last)])
    inp.add("g_terminal", G_TERMINAL, "ratio", "decision D26: 5.5%, must not exceed rf",
            ["DESIGN.md D26"])
    model = ResidualIncomeInputs(book_value_0=bv0, roe_0=r0, roe_long=rl, payout=payout,
                                 ke=inp.v("ke"), g_terminal=G_TERMINAL, shares=shares)
    _add_history_for_relative(inp, h, window, entity, ebitda=False)
    return model, inp


# ------------------------------------------------------------------ history for relative

def _add_history_for_relative(inp: InputSet, h: dict[str, dict[str, float]],
                              window: list[str], entity: str, ebitda: bool) -> None:
    """Year-end multiples over the window, for the own-history relative cross-check."""
    last = window[-1]
    pe, pb, eve = {}, {}, {}
    for p in window:
        px, sh = h["price_at_year_end"].get(p), h["adjusted_shares"].get(p)
        if px is None or not sh:
            inp.missing.append(f"price or shares at year end {p}")
            continue
        eps = h["net_profit"][p] / sh
        bvps = (h["equity_share_capital"][p] + h["reserves"][p]) / sh
        if eps > 0:
            pe[p] = px / eps
        if bvps > 0:
            pb[p] = px / bvps
        if ebitda:
            e = (h["profit_before_tax"][p] + h["interest_expense"][p] - h["other_income"][p]
                 + h["depreciation"][p])
            ev = px * sh + h["borrowings"][p] - h["cash_and_bank"][p] - h["investments"][p]
            if e > 0:
                eve[p] = ev / e
    if pe:
        _median_input(inp, "pe_median_5y", pe, "ratio", "year-end price / EPS",
                      ["price_at_year_end", "net_profit", "adjusted_shares"])
    if pb:
        _median_input(inp, "pb_median_5y", pb, "ratio", "year-end price / book value per "
                      "share", ["price_at_year_end", "equity_share_capital", "reserves",
                                "adjusted_shares"])
    if eve:
        _median_input(inp, "ev_ebitda_median_5y", eve, "ratio", "year-end EV / EBITDA",
                      ["price_at_year_end", "adjusted_shares", "borrowings", "cash_and_bank",
                       "investments", "profit_before_tax", "interest_expense", "other_income",
                       "depreciation"])
        inp.add("ebitda_0", h["profit_before_tax"][last] + h["interest_expense"][last]
                - h["other_income"][last] + h["depreciation"][last], "INR_cr",
                f"EBIT + depreciation, {last}",
                [ref(entity, f, last) for f in ("profit_before_tax", "interest_expense",
                                                "other_income", "depreciation")])
    sh = h["adjusted_shares"][last]
    inp.add("eps_0", h["net_profit"][last] / sh, "INR", f"net profit / adjusted shares, {last}",
            [ref(entity, "net_profit", last), ref(entity, "adjusted_shares", last)])
    inp.add("bvps_0", (h["equity_share_capital"][last] + h["reserves"][last]) / sh, "INR",
            f"book value / adjusted shares, {last}",
            [ref(entity, f, last) for f in ("equity_share_capital", "reserves",
                                            "adjusted_shares")])
    inp.latest_period = last


def as_dict(inp: InputSet) -> dict[str, Any]:
    return {"entity": inp.entity, "valuation_date": inp.valuation_date,
            "latest_period": inp.latest_period,
            "items": {k: vars(v) for k, v in inp.items.items()},
            "missing": inp.missing, "notes": inp.notes}


def peer_group(path: Path, ticker: str) -> list[str]:
    """Peers sharing the ticker's group in data/curated/peers.csv, excluding itself."""
    if not path.exists():
        return []
    with path.open(newline="") as f:
        rows = list(csv.DictReader(f))
    group = next((r["peer_group"] for r in rows if r["ticker"] == ticker), None)
    return [r["ticker"] for r in rows if r["peer_group"] == group and r["ticker"] != ticker]


def peer_multiples(store: Store, peers: list[str], period: str,
                   ebitda: bool) -> tuple[dict[str, dict[str, float]], list[str]]:
    """Year-end P/E, P/B and (non-financials) EV/EBITDA for each peer at ``period``.

    Same definitions as the own-history multiples. A peer missing a field is skipped for
    that multiple and listed in the returned notes.
    """
    out: dict[str, dict[str, float]] = {}
    notes: list[str] = []
    for t in peers:
        g = {f: store.value(t, f, period, SOURCE) for f in (
            "price_at_year_end", "adjusted_shares", "net_profit", "equity_share_capital",
            "reserves", "profit_before_tax", "interest_expense", "other_income",
            "depreciation", "borrowings", "cash_and_bank", "investments")}
        px, sh = g["price_at_year_end"], g["adjusted_shares"]
        if px is None or not sh:
            notes.append(f"{t}: no price or shares at {period}")
            continue
        m: dict[str, float] = {}
        if g["net_profit"] and g["net_profit"] > 0:
            m["pe"] = px / (g["net_profit"] / sh)
        if g["equity_share_capital"] is not None and g["reserves"] is not None:
            bv = g["equity_share_capital"] + g["reserves"]
            if bv > 0:
                m["pb"] = px / (bv / sh)
        if ebitda:
            parts = [g[k] for k in ("profit_before_tax", "interest_expense", "other_income",
                                    "depreciation", "borrowings", "cash_and_bank",
                                    "investments")]
            if all(v is not None for v in parts):
                e = (g["profit_before_tax"] + g["interest_expense"] - g["other_income"]  # type: ignore[operator]
                     + g["depreciation"])
                ev = px * sh + g["borrowings"] - g["cash_and_bank"] - g["investments"]  # type: ignore[operator]
                if e > 0:
                    m["ev_ebitda"] = ev / e
            else:
                notes.append(f"{t}: EV/EBITDA fields missing at {period}")
        out[t] = m
    return out, notes


def peer_medians(multiples: dict[str, dict[str, float]]) -> dict[str, float]:
    keys = {k for m in multiples.values() for k in m}
    return {k: statistics.median([m[k] for m in multiples.values() if k in m]) for k in keys}
