"""Load Screener exports into the store and run identity checks.

Reports that contain Screener numbers are written under runs/<phase>/private/, which git
ignores (DESIGN.md 14.2: Screener-derived data is never published). A public summary with
only check names, counts and statuses is written alongside.
"""

from __future__ import annotations

import json
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from researchdesk import __version__
from researchdesk.config import load_settings
from researchdesk.data import screener
from researchdesk.data.checks import market_cap_check, run_identity_checks
from researchdesk.data.store import Store


def ingest_screener(export_dir: Path, entities: list[str]) -> dict[str, Any]:
    s = load_settings()
    store = Store(s.db_path)
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    private: dict[str, Any] = {"run_id": run_id, "code_version": __version__, "entities": {}}
    public: dict[str, Any] = {"run_id": run_id, "code_version": __version__, "entities": {}}
    for entity in entities:
        res = screener.parse_export(export_dir / f"{entity}.xlsx", entity)
        n = store.put(res.data)
        checks = run_identity_checks(store, entity, screener.SOURCE)
        latest = max(d.period_end for d in res.data if d.field == "shares_outstanding")
        shares = store.value(entity, "shares_outstanding", latest, screener.SOURCE)
        if shares and "current_price" in res.snapshot and "market_cap" in res.snapshot:
            checks.append(market_cap_check(res.snapshot["current_price"], shares,
                                           res.snapshot["market_cap"], f"snapshot vs {latest}"))
        years = sorted({d.period_end for d in res.data})
        private["entities"][entity] = {
            "file_sha256": res.file_sha256, "rows_stored": n, "years": years,
            "unmapped_labels": res.unmapped_labels, "blank_cells": res.blank_cells,
            "snapshot": res.snapshot, "checks": [asdict(c) for c in checks],
        }
        counts: dict[str, int] = {}
        for c in checks:
            counts[c.status] = counts.get(c.status, 0) + 1
        public["entities"][entity] = {
            "rows_stored": n, "first_year": years[0], "last_year": years[-1],
            "unmapped_labels": len(res.unmapped_labels), "blank_cells": res.blank_cells,
            "check_status_counts": counts,
            "failed_checks": sorted({f"{c.check} {c.period}" for c in checks
                                     if c.status == "FAIL"}),
        }
    store.close()
    out = s.runs_dir / "p1"
    (out / "private").mkdir(parents=True, exist_ok=True)
    (out / "private" / f"screener_ingest_{run_id}.json").write_text(
        json.dumps(private, indent=2), encoding="utf-8")
    (out / f"screener_ingest_{run_id}_summary.json").write_text(
        json.dumps(public, indent=2), encoding="utf-8")
    return private
