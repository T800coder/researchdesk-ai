"""Identity checks run on load (DESIGN.md section 6). Each check is a plain comparison.

PASS/FAIL checks use stated tolerances. INFO checks are reported, never failed, because
the identity is not exact by construction (for example minority interest sits between
profit after tax and the net profit attributable to shareholders).
"""

from __future__ import annotations

from dataclasses import dataclass

from researchdesk.data.store import Store


@dataclass(frozen=True)
class CheckResult:
    check: str
    period: str
    lhs: float
    rhs: float
    diff_pct: float
    tolerance_pct: float | None  # None for INFO checks
    status: str                  # PASS, FAIL, INFO, SKIP


def _diff_pct(a: float, b: float) -> float:
    base = max(abs(a), abs(b))
    return 0.0 if base == 0 else abs(a - b) / base * 100


def _series(store: Store, entity: str, field: str, source: str) -> dict[str, float]:
    return {d.period_end: d.value for d in store.get(entity, field, source)}


def run_identity_checks(store: Store, entity: str, source: str) -> list[CheckResult]:
    S = {f: _series(store, entity, f, source) for f in (
        "equity_share_capital", "reserves", "borrowings", "other_liabilities",
        "total_liabilities_and_equity", "net_block", "capital_work_in_progress", "investments",
        "other_assets", "total_assets", "cash_from_operations", "cash_from_investing",
        "cash_from_financing", "net_cash_flow", "profit_before_tax", "tax", "net_profit",
        "shares_outstanding", "face_value")}
    out: list[CheckResult] = []

    def add(name: str, period: str, lhs: float, rhs: float, tol: float | None) -> None:
        d = _diff_pct(lhs, rhs)
        status = "INFO" if tol is None else ("PASS" if d <= tol else "FAIL")
        out.append(CheckResult(name, period, round(lhs, 4), round(rhs, 4), round(d, 4), tol,
                               status))

    for p in sorted(S["total_assets"]):
        g = {k: v.get(p, 0.0) for k, v in S.items()}
        add("balance_sheet_totals_equal", p, g["total_assets"],
            g["total_liabilities_and_equity"], 0.01)
        add("liabilities_side_sums_to_total", p,
            g["equity_share_capital"] + g["reserves"] + g["borrowings"]
            + g["other_liabilities"], g["total_liabilities_and_equity"], 0.1)
        add("asset_side_sums_to_total", p,
            g["net_block"] + g["capital_work_in_progress"] + g["investments"]
            + g["other_assets"], g["total_assets"], 0.1)
    for p in sorted(S["net_cash_flow"]):
        cf = [S[k].get(p, 0.0) for k in ("cash_from_operations", "cash_from_investing",
                                          "cash_from_financing")]
        add("cash_flows_sum_to_net", p, sum(cf), S["net_cash_flow"][p], 0.5)
    for p in sorted(S["shares_outstanding"]):
        if p in S["equity_share_capital"] and S["face_value"].get(p):
            implied = S["equity_share_capital"][p] * 1e7 / S["face_value"][p]
            add("shares_equal_capital_over_face_value", p, S["shares_outstanding"][p],
                implied, 0.5)
    for p in sorted(S["net_profit"]):
        if p in S["profit_before_tax"] and p in S["tax"]:
            add("pbt_minus_tax_vs_net_profit", p, S["profit_before_tax"][p] - S["tax"][p],
                S["net_profit"][p], None)
    return out


def market_cap_check(price: float, shares: float, reported_market_cap_cr: float,
                     period: str) -> CheckResult:
    """shares x price must be within 2% of the reported market cap (DESIGN.md section 6)."""
    implied = price * shares / 1e7
    d = _diff_pct(implied, reported_market_cap_cr)
    return CheckResult("market_cap_equals_price_times_shares", period, round(implied, 2),
                       reported_market_cap_cr, round(d, 4), 2.0, "PASS" if d <= 2.0 else "FAIL")
