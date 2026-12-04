"""Valuation Tester, Gate 2 (DESIGN.md 7.5).

Check                 Rule                                                  Result
Method fit            playbook matches business model                       FAIL
Math validity         model constraints hold; no negative terminal value    FAIL
Input sanity          identity checks pass; data under 15 months old;       FAIL
                      units known; no required input missing
Terminal-value share  above 75% of value                                    WARN
Implied multiple      model P/E outside 0.5x to 2x of the 5-year median     WARN
Extreme gap           margin of safety beyond +/-50%                        WARN + input audit
Method dispersion     intrinsic and relative differ by more than 40%        lowers confidence

The input audit never changes an assumption. It rechecks units, share count, price date
and corporate actions; if they are clean the gap stands and the report says so.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

PLAYBOOK = {"non_financial": "fcff", "bank": "residual_income", "nbfc": "residual_income"}
NOT_COVERED = {"insurer", "conglomerate"}
KNOWN_UNITS = {"INR_cr", "INR", "ratio", "shares_cr"}
TV_SHARE_WARN = 0.75
PE_BAND = (0.5, 2.0)
EXTREME_GAP = 0.50
DISPERSION = 0.40
MAX_AGE_DAYS = 456          # 15 months
SHARE_JUMP = 0.10           # a year-on-year share change above 10% needs a corporate action


@dataclass(frozen=True)
class Check:
    check: str
    status: str     # PASS, FAIL, WARN, INFO
    detail: str


@dataclass
class GateResult:
    checks: list[Check] = field(default_factory=list)
    confidence: str = "high"

    @property
    def passed(self) -> bool:
        return not any(c.status == "FAIL" for c in self.checks)

    @property
    def warnings(self) -> list[str]:
        return [c.check for c in self.checks if c.status == "WARN"]

    def add(self, check: str, status: str, detail: str) -> None:
        self.checks.append(Check(check, status, detail))


def method_fit(g: GateResult, business_model: str | None, playbook: str) -> None:
    if business_model is None:
        g.add("method_fit", "FAIL", "business model not in the reviewed lookup table")
    elif business_model in NOT_COVERED:
        g.add("method_fit", "FAIL", f"{business_model}: NOT COVERED (D2)")
    elif PLAYBOOK.get(business_model) != playbook:
        g.add("method_fit", "FAIL", f"{business_model} needs {PLAYBOOK.get(business_model)}, "
              f"got {playbook}")
    else:
        g.add("method_fit", "PASS", f"{business_model} -> {playbook}")


def math_validity(g: GateResult, error: str | None, checks: dict[str, bool]) -> None:
    if error:
        g.add("math_validity", "FAIL", error)
        return
    bad = [k for k, ok in checks.items() if not ok]
    g.add("math_validity", "FAIL" if bad else "PASS",
          ", ".join(bad) if bad else f"{len(checks)} constraints hold")


def input_sanity(g: GateResult, identity_statuses: dict[str, str], latest_period: str,
                 valuation_date: str, units: dict[str, str], missing_required: list[str]) -> None:
    failed = [k for k, s in identity_statuses.items() if s == "FAIL"]
    age = (date.fromisoformat(valuation_date) - date.fromisoformat(latest_period)).days
    odd_units = sorted({u for u in units.values() if u not in KNOWN_UNITS})
    problems = []
    if failed:
        problems.append("identity checks failed: " + ", ".join(failed))
    if age > MAX_AGE_DAYS:
        problems.append(f"latest statements {age} days old (limit {MAX_AGE_DAYS})")
    if odd_units:
        problems.append("unknown units: " + ", ".join(odd_units))
    if missing_required:
        problems.append("missing: " + "; ".join(missing_required))
    g.add("input_sanity", "FAIL" if problems else "PASS",
          " | ".join(problems) if problems else
          f"{len(identity_statuses)} identity checks pass; statements {age} days old")


def terminal_share(g: GateResult, share: float) -> None:
    g.add("terminal_value_share", "WARN" if share > TV_SHARE_WARN else "PASS",
          f"{share:.1%} of value (warn above {TV_SHARE_WARN:.0%})")


def implied_multiple(g: GateResult, value_per_share: float, eps: float,
                     pe_median: float | None) -> None:
    if pe_median is None or eps <= 0:
        g.add("implied_multiple", "INFO", "no positive EPS or P/E history")
        return
    ratio = (value_per_share / eps) / pe_median
    lo, hi = PE_BAND
    g.add("implied_multiple", "PASS" if lo <= ratio <= hi else "WARN",
          f"model P/E {value_per_share / eps:.1f} is {ratio:.2f}x the 5-year median "
          f"{pe_median:.1f}")


def extreme_gap(g: GateResult, value_per_share: float, price: float) -> bool:
    mos = value_per_share / price - 1.0
    hit = abs(mos) > EXTREME_GAP
    g.add("extreme_gap", "WARN" if hit else "PASS",
          f"intrinsic value vs price {mos:+.1%} (warn beyond +/-{EXTREME_GAP:.0%}; the "
          "call uses the blended value)")
    return hit


def input_audit(g: GateResult, shares_by_year: dict[str, float],
                bonus_or_split_years: set[str], price_date: str, valuation_date: str,
                units: dict[str, str]) -> None:
    """Rechecks inputs after an extreme gap. Never changes an assumption."""
    issues = []
    years = sorted(shares_by_year)
    for a, b in zip(years, years[1:], strict=False):
        jump = shares_by_year[b] / shares_by_year[a] - 1.0
        if abs(jump) > SHARE_JUMP and b not in bonus_or_split_years:
            issues.append(f"shares {jump:+.1%} in {b} with no recorded corporate action")
    lag = (date.fromisoformat(valuation_date) - date.fromisoformat(price_date)).days
    if lag > 7:
        issues.append(f"price is {lag} days older than the valuation date")
    if any(u not in KNOWN_UNITS for u in units.values()):
        issues.append("unknown units")
    g.add("input_audit", "WARN" if issues else "PASS",
          " | ".join(issues) if issues else "units, share count, price date and corporate "
          "actions are clean: the gap stands")


def method_dispersion(g: GateResult, intrinsic: float, relative: float | None) -> None:
    if relative is None:
        g.add("method_dispersion", "INFO", "no relative value available")
        g.confidence = "medium"
        return
    d = abs(intrinsic - relative) / intrinsic
    if d > DISPERSION:
        g.confidence = "low"
    g.add("method_dispersion", "WARN" if d > DISPERSION else "PASS",
          f"intrinsic and relative differ by {d:.1%} (limit {DISPERSION:.0%})")
