"""Evidence ledger (DESIGN.md 9.4).

Every number a report may state is an entry with an ID, a label, a value and where it came
from. LLM-written sentences must cite IDs, and Gate 3 checks every number against them.

ID families
    F:<TICKER>:<period>:<field>      a stored statement value (Screener export)
    C:<TICKER>:<name>                a model input computed by our code from stored values
    V:<TICKER>:<name>                a model output (valuation, scenarios, relative)
    S:<TICKER>:<name>                a decision-engine quantity (signals, rank, call)
    M:<TICKER>:<name>                a market quantity (price, risk measurements)
    D:<TICKER>:<metric>:<period>:p<page>   a value from an annual report page
    N:<TICKER>:<date>:<k>            a news headline (classified by the News agent)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class Entry:
    id: str
    label: str
    value: float | None
    unit: str            # INR, INR_cr, ratio, x, count, text
    source: str
    text: str = ""       # for text entries (calls, headlines)

    def display(self) -> str:
        """How the value is shown to the LLM and in the report."""
        if self.value is None:
            return self.text
        v = self.value
        if self.unit == "ratio":
            return f"{v * 100:.1f}%"
        if self.unit == "INR":
            return f"Rs {v:,.2f}"
        if self.unit == "INR_cr":
            return f"Rs {v:,.0f} Cr"
        if self.unit == "x":
            return f"{v:.1f}x"
        if self.unit == "count":
            return f"{v:.0f}"
        if self.unit == "beta":
            return f"{v:.2f}"
        if self.unit == "score":
            return f"{v:.1f}"
        if self.unit == "signal":
            return f"{v:+.2f}"
        return f"{v:.3f}"


@dataclass
class Ledger:
    ticker: str
    entries: dict[str, Entry] = field(default_factory=dict)

    def add(self, e: Entry) -> None:
        self.entries[e.id] = e

    def table(self) -> str:
        """Plain-text table for the prompt: one line per entry."""
        return "\n".join(f"{e.id} | {e.label} | {e.display()}"
                         for e in self.entries.values())


def build(a: dict[str, Any], call: dict[str, Any], news: dict[str, Any] | None,
          cited: dict[str, Any] | None = None) -> Ledger:
    """Ledger for one company from its analysis, its call output and its news summary.

    ``cited`` maps metric -> period -> CitedValue (annual-report values) when on file.
    """
    t = a["ticker"]
    L = Ledger(t)
    items = a.get("inputs", {}).get("items", {})
    lp = a.get("inputs", {}).get("latest_period", "")
    labels = {
        "price": ("Share price (last close)", "INR", "M"),
        "rf": ("Risk-free rate (10-year G-sec)", "ratio", "C"),
        "erp": ("Equity risk premium (D12 assumption)", "ratio", "C"),
        "beta": ("Beta, Blume-adjusted", "beta", "C"),
        "ke": ("Cost of equity", "ratio", "C"),
        "wacc": ("WACC", "ratio", "C"),
        "g_start": ("Revenue growth, year 1 (5-year CAGR)", "ratio", "C"),
        "g_terminal": ("Terminal growth", "ratio", "C"),
        "margin_0": (f"EBIT margin, {lp[:4]}", "ratio", "C"),
        "margin_target": ("EBIT margin, 5-year median", "ratio", "C"),
        "roic_terminal": ("ROIC, 5-year median", "ratio", "C"),
        "revenue_0": (f"Revenue, FY ending {lp}", "INR_cr", "C"),
        "roe_0": (f"Return on equity, FY ending {lp}", "ratio", "C"),
        "roe_long": ("Return on equity, 5-year median", "ratio", "C"),
        "payout": ("Dividend payout", "ratio", "C"),
        "book_value_0": (f"Book value, {lp}", "INR_cr", "C"),
        "eps_0": (f"EPS, FY ending {lp}", "INR", "C"),
        "bvps_0": (f"Book value per share, {lp}", "INR", "C"),
        "pe_median_5y": ("P/E, own 5-year median", "x", "C"),
        "pb_median_5y": ("P/B, own 5-year median", "x", "C"),
        "ev_ebitda_median_5y": ("EV/EBITDA, own 5-year median", "x", "C"),
    }
    for k, (label, unit, fam) in labels.items():
        if k in items:
            src = "; ".join(items[k].get("sources", [])[:3]) or items[k].get("formula", "")
            L.add(Entry(f"{fam}:{t}:{k}", label, items[k]["value"], unit, src))
    if a.get("intrinsic_value_per_share") is not None:
        L.add(Entry(f"V:{t}:intrinsic", "Intrinsic value per share",
                    a["intrinsic_value_per_share"], "INR", a["model"]["playbook"]))
    for k, v in (a.get("scenarios") or {}).items():
        L.add(Entry(f"V:{t}:scenario_{k}", f"Value per share, {k} case", v, "INR",
                    "documented scenario shifts (D29)"))
    rel = a.get("relative") or {}
    if rel.get("value_per_share") is not None:
        L.add(Entry(f"V:{t}:relative", "Relative value per share (median of methods)",
                    rel["value_per_share"], "INR", rel.get("basis", "")))
    for k, v in (rel.get("by_method") or {}).items():
        L.add(Entry(f"V:{t}:relative_{k}", f"Relative value from {k.replace('_', ' ')}", v,
                    "INR", rel.get("basis", "")))
    for k, v in ((a.get("peers") or {}).get("medians") or {}).items():
        L.add(Entry(f"V:{t}:peer_median_{k}", f"Peer median {k.replace('_', '/').upper()}",
                    v, "x", "peers.csv group, same fiscal year end"))
    if isinstance(a.get("reverse_dcf_g_start"), float):
        L.add(Entry(f"V:{t}:reverse_dcf_growth", "Year-1 growth the price implies",
                    a["reverse_dcf_g_start"], "ratio", "reverse DCF (bisection)"))
    if a.get("justified_pb") is not None:
        L.add(Entry(f"V:{t}:justified_pb", "Justified P/B at long-run ROE",
                    a["justified_pb"], "x", "(ROE - g) / (Ke - g)"))
    mr = a.get("market_risk")
    if isinstance(mr, dict):
        L.add(Entry(f"M:{t}:volatility_1y", "Volatility, 1 year", mr["volatility_1y"],
                    "ratio", "daily log returns"))
        L.add(Entry(f"M:{t}:max_drawdown_5y", "Maximum drawdown, 5 years",
                    mr["max_drawdown_5y"], "ratio", "daily closes"))
        L.add(Entry(f"M:{t}:ewma_var_95", "1-day 95% EWMA VaR", mr["ewma_var_95_1d"],
                    "ratio", "lambda 0.94"))
    if a.get("momentum_raw") is not None:
        L.add(Entry(f"M:{t}:momentum_12_1", "12-month return skipping the last month",
                    a["momentum_raw"], "ratio", "daily closes"))
    for name, p in (a.get("risk_pillars") or {}).items():
        if p.get("score") is not None:
            L.add(Entry(f"S:{t}:risk_{name}", f"Risk pillar score, {name.replace('_', ' ')} "
                        "(higher is riskier)", p["score"], "score", "DESIGN 7.4 anchors"))
    q = a.get("quality") or {}
    if q.get("f_score_scaled") is not None:
        L.add(Entry(f"S:{t}:f_score", "Piotroski F-score, scaled to a nine-point scale",
                    q["f_score_scaled"], "score", "available tests only"))
    if q.get("roa") is not None:
        L.add(Entry(f"C:{t}:roa", "Return on assets", q["roa"], "ratio", "net profit / "
                    "average total assets"))
    sig = call.get("signals", {})
    for k in ("V", "Q", "M", "R"):
        if sig.get(k) is not None:
            L.add(Entry(f"S:{t}:{k}", f"Signal {k}", sig[k], "signal", "DESIGN 8.1"))
    if sig.get("MoS") is not None:
        L.add(Entry(f"S:{t}:mos", "Margin of safety on the blended value", sig["MoS"],
                    "ratio", "blended / price - 1"))
    for k, label, unit in (("C", "Composite score C", "signal"), ("K", "Confidence K",
                           "signal"), ("conviction", "Conviction |C| x K", "signal"),
                           ("target_price", "Target price (blended value)", "INR"),
                           ("expected_return_12m", "Expected 12-month return", "ratio"),
                           ("rank", "Rank of C in the covered universe", "count"),
                           ("universe_size", "Covered universe size", "count")):
        if call.get(k) is not None:
            L.add(Entry(f"S:{t}:{k}", label, call[k], unit, "decision engine"))
    for rid, label, v in (("rule_mos_buy", "Design rule: BUY needs a margin of safety of at "
                           "least", 0.10),
                          ("rule_mos_sell", "Design rule: SELL needs a margin of safety of at "
                           "most", -0.10),
                          ("rule_k_buy", "Design rule: BUY needs confidence K of at least",
                           0.60),
                          ("rule_completeness", "Design rule: NO CALL below data "
                           "completeness of", 0.70),
                          ("rule_fifth", "Design rule: top and bottom share of the universe",
                           0.20)):
        unit = "beta" if rid == "rule_k_buy" else "ratio"
        L.add(Entry(f"S:{t}:{rid}", label, v, unit, "DESIGN 8.2 (fixed before any run)"))
    L.add(Entry(f"S:{t}:core_call", "Core call", None, "text", "decision engine",
                call["core_call"]))
    L.add(Entry(f"S:{t}:final_call", "Final call", None, "text", "decision engine + "
                "overlays", call["final_call"]))
    for metric, periods in (cited or {}).items():
        for period, cv in periods.items():
            unit = "ratio" if cv.unit == "ratio" else cv.unit
            L.add(Entry(cv.id, f"{metric.replace('_', ' ')}, {period} (annual report)",
                        cv.value, unit, f"{cv.document}, PDF page {cv.page}"))
    for h in (news or {}).get("items", []):
        if h.get("prediction"):
            p = h["prediction"]
            L.add(Entry(h["id"], f"Headline {h['published'][:10]} ({p['effect']}, "
                        f"materiality {p['materiality']}, {p['event_type']})", None, "text",
                        h.get("source") or "Google News", h["title"]))
    if news and news.get("score") is not None:
        L.add(Entry(f"S:{t}:news_score", "News score, 30-day half-life (positive is good news)",
                    news["score"], "signal", "News agent"))
        L.add(Entry(f"S:{t}:news_count", "Headlines about the company, last 30 days",
                    float(news["subject_count"]), "count", "News agent"))
    return L
