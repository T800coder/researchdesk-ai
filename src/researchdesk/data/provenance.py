"""The provenance record every datum carries (DESIGN.md section 4)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

# Verification marks. "" means not yet verified.
SOURCE_VERIFIED = "S"
COMPUTATION_VERIFIED = "C"
RUN_VERIFIED = "R"

# Annual results become public within 60 days of year end under SEBI's listing rules;
# the design uses a conservative 90 days for point-in-time use (DESIGN.md 10.1).
ANNUAL_AVAILABILITY_LAG_DAYS = 90


@dataclass(frozen=True)
class Datum:
    entity: str          # ticker, e.g. "INFY"
    field: str           # canonical field name, e.g. "revenue"
    period_end: str      # ISO date of the period end
    value: float
    unit: str            # "INR_cr", "INR", "shares", "ratio"
    source: str          # e.g. "screener_export"
    source_ref: str      # where exactly: file, sheet, cell
    source_sha256: str   # hash of the source file
    as_of: str           # date the value describes
    available_from: str  # first date the market could know it
    fetched_at: str      # when we obtained the source (UTC ISO)
    verification: str = ""

    @property
    def id(self) -> str:
        return f"F:{self.entity}:{self.period_end}:{self.field}:{self.source}"


def annual_available_from(period_end: date) -> date:
    return period_end + timedelta(days=ANNUAL_AVAILABILITY_LAG_DAYS)
