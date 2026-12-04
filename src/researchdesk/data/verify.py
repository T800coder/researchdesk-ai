"""Source verification against annual reports (DESIGN.md section 4, the S mark).

data/curated/annual_report_figures.csv holds figures transcribed from the audited
consolidated statements, each with document, file hash and printed page. They are loaded
into the store as source "annual_report" with mark S. Matching Screener values (within
TOLERANCE_PCT) then receive the S mark too; mismatches are reported and stay unmarked.
"""

from __future__ import annotations

import csv
import hashlib
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path

from researchdesk.data import screener
from researchdesk.data.provenance import SOURCE_VERIFIED, Datum, annual_available_from
from researchdesk.data.store import Store

SOURCE = "annual_report"
TOLERANCE_PCT = 0.1

# Annual-report field -> Screener fields that must sum to it.
SCREENER_EQUIVALENT: dict[str, tuple[str, ...]] = {
    "revenue": ("revenue",),
    "net_profit": ("net_profit",),
    "shareholders_equity": ("equity_share_capital", "reserves"),
    "cash_and_cash_equivalents": ("cash_and_bank",),
    "total_assets": ("total_assets",),
    "equity_share_capital": ("equity_share_capital",),
}


@dataclass(frozen=True)
class Verification:
    entity: str
    field: str
    period_end: str
    report_value: float
    screener_value: float | None
    diff_pct: float | None
    status: str  # VERIFIED, MISMATCH, NO_SCREENER_VALUE


def load_figures(csv_path: Path, filings_dir: Path) -> list[Datum]:
    """Read curated figures; refuse any row whose document hash no longer matches its file."""
    hashes = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
              for p in filings_dir.rglob("*.pdf")}
    known = set(hashes.values())
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    out: list[Datum] = []
    with csv_path.open(encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row["document_sha256"] not in known:
                raise ValueError(f"{row['entity']} {row['field']} {row['period_end']}: "
                                 "cited document not found or changed")
            pe = datetime.fromisoformat(row["period_end"]).date()
            out.append(Datum(
                entity=row["entity"], field=row["field"], period_end=row["period_end"],
                value=float(row["value"]), unit=row["unit"], source=SOURCE,
                source_ref=f"{row['document']}, p.{row['printed_page']}, {row['line_item']}",
                source_sha256=row["document_sha256"], as_of=row["period_end"],
                available_from=annual_available_from(pe).isoformat(), fetched_at=now,
                verification=SOURCE_VERIFIED,
            ))
    return out


def verify_against_screener(store: Store, figures: list[Datum]) -> list[Verification]:
    store.put(figures)
    results: list[Verification] = []
    for fig in figures:
        parts = SCREENER_EQUIVALENT[fig.field]
        vals = [store.value(fig.entity, p, fig.period_end, screener.SOURCE) for p in parts]
        if any(v is None for v in vals):
            results.append(Verification(fig.entity, fig.field, fig.period_end, fig.value,
                                        None, None, "NO_SCREENER_VALUE"))
            continue
        sv = sum(v for v in vals if v is not None)
        diff = abs(sv - fig.value) / abs(fig.value) * 100 if fig.value else 0.0
        ok = diff <= TOLERANCE_PCT
        results.append(Verification(fig.entity, fig.field, fig.period_end, fig.value,
                                    round(sv, 2), round(diff, 4),
                                    "VERIFIED" if ok else "MISMATCH"))
        if ok:
            for p in parts:
                d = store.get(fig.entity, p, screener.SOURCE)
                hit = [x for x in d if x.period_end == fig.period_end]
                store.put([replace(hit[0], verification=SOURCE_VERIFIED)])
    return results
