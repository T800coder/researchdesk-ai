"""Readers for hand-curated, cited files under data/curated/.

Each value keeps its document, page and quote so a report can cite it.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class CitedValue:
    entity: str
    metric: str
    period_end: str
    value: float
    unit: str
    document: str
    page: str
    quote: str
    document_sha256: str

    @property
    def id(self) -> str:
        return f"D:{self.entity}:{self.metric}:{self.period_end}:p{self.page}"


def bank_metrics(path: Path, entity: str) -> dict[str, dict[str, CitedValue]]:
    """metric -> period_end -> CitedValue for one entity. Empty if the file is absent."""
    out: dict[str, dict[str, CitedValue]] = {}
    if not path.exists():
        return out
    with path.open(newline="") as f:
        for r in csv.DictReader(f):
            if r["entity"] != entity:
                continue
            cv = CitedValue(r["entity"], r["metric"], r["period_end"], float(r["value"]),
                            r["unit"], r["document"], r["pdf_page"], r["quote"],
                            r["document_sha256"])
            out.setdefault(cv.metric, {})[cv.period_end] = cv
    return out
