"""Build the frozen 100-headline evaluation set (DESIGN.md section 10.5).

One recorded run fetches Google News RSS for each of the 10 companies, keeps headlines from
the last 365 days, removes duplicates, and samples 10 per company with a fixed seed.
Headlines are NOT filtered for relevance: "company is the subject" is one of the labels.

Outputs
  data/raw/news/<run_id>/<TICKER>.xml          raw feeds, untouched      (git-ignored)
  data/raw/news/headline_set_v1.jsonl          full records with text    (git-ignored)
  data/curated/headline_set_v1.manifest.json   ids, links, dates, hashes (committed, no text)

The set is frozen: building again refuses to overwrite an existing set.
"""

from __future__ import annotations

import json
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from researchdesk import __version__
from researchdesk.config import load_settings
from researchdesk.data import news
from researchdesk.universe import HEADLINE_COMPANIES

SET_NAME = "headline_set_v1"
PER_COMPANY = 10
WINDOW_DAYS = 365
SEED = 20261129


def build(root: Path | None = None) -> dict[str, Any]:
    settings = load_settings(root)
    raw_dir = settings.data_raw / "news"
    jsonl_path = raw_dir / f"{SET_NAME}.jsonl"
    manifest_path = settings.data_curated / f"{SET_NAME}.manifest.json"
    if jsonl_path.exists() or manifest_path.exists():
        raise FileExistsError(f"{SET_NAME} already exists; the set is frozen.")

    now = datetime.now(timezone.utc).replace(microsecond=0)
    run_id = now.strftime("%Y%m%dT%H%M%SZ")
    run_dir = raw_dir / run_id
    run_dir.mkdir(parents=True, exist_ok=True)

    chosen: list[news.Headline] = []
    per_company: dict[str, dict[str, Any]] = {}
    raw_files: dict[str, str] = {}
    for ticker, query in HEADLINE_COMPANIES.items():
        xml = news.fetch_feed(query)
        (run_dir / f"{ticker}.xml").write_bytes(xml)
        raw_files[f"{run_id}/{ticker}.xml"] = news.sha256(xml)
        parsed = news.parse_feed(xml, ticker, query, now.isoformat())
        recent = news.within_window(parsed, now, WINDOW_DAYS)
        unique = news.dedupe(recent)
        picked = news.sample(unique, PER_COMPANY, SEED)
        per_company[ticker] = {
            "query": query,
            "in_feed": len(parsed),
            "in_window": len(recent),
            "after_dedupe": len(unique),
            "sampled": len(picked),
        }
        chosen.extend(picked)

    chosen = news.assign_ids(chosen)
    body = "".join(json.dumps(asdict(h), ensure_ascii=False) + "\n" for h in chosen)
    jsonl_path.write_text(body, encoding="utf-8")

    manifest = {
        "set": SET_NAME,
        "built_at_utc": now.isoformat(),
        "code_version": __version__,
        "rules": {
            "window_days": WINDOW_DAYS,
            "per_company": PER_COMPANY,
            "seed": SEED,
            "relevance_filter": "none",
            "dedupe": "normalised title, earliest kept",
        },
        "jsonl_sha256": news.sha256(body.encode("utf-8")),
        "raw_feeds_sha256": raw_files,
        "per_company": per_company,
        "total": len(chosen),
        "items": [
            {"id": h.id, "ticker": h.ticker, "published": h.published, "source": h.source,
             "link": h.link}
            for h in chosen
        ],
    }
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest
