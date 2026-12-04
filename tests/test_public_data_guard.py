"""Build-blocking guard (DESIGN.md 14.2):

Fails the build if ANY file under demo/ contains data whose provenance source is
Screener, Yahoo, or Google News (including private run outputs or headline feeds).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEMO_DIR = ROOT / "demo"

FORBIDDEN_SUBSTRINGS = (
    "screener_export",
    "screener.in",
    "yahoo:",
    "yfinance",
    "news.google.com",
    "google news",
    "google_news",
    "headline_set_v1.jsonl",
    "runs/p1/private",
    "runs/p1b/private",
    "runs/p2/private",
    "runs/p3/private",
    "runs/p5/private",
    "runs/p6/private",
)


def _walk_sources(obj: Any, hits: list[str], path_prefix: str = "") -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == "source" and isinstance(v, str):
                low = v.lower()
                if any(bad in low for bad in ("screener", "yahoo", "google news", "google_news")):
                    hits.append(f"{path_prefix}.{k}={v!r}")
            _walk_sources(v, hits, f"{path_prefix}.{k}")
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            _walk_sources(item, hits, f"{path_prefix}[{idx}]")


def test_demo_contains_no_restricted_sources() -> None:
    if not DEMO_DIR.exists():
        return
    files = [p for p in DEMO_DIR.rglob("*") if p.is_file()]
    assert files, "demo/ exists but has no files"
    for p in files:
        if p.suffix.lower() not in {".json", ".md", ".csv", ".txt", ".yaml", ".yml"}:
            continue
        text = p.read_text(encoding="utf-8")
        low = text.lower()
        for bad in FORBIDDEN_SUBSTRINGS:
            assert bad not in low, f"Restricted source {bad!r} found in {p.relative_to(ROOT)}"
        if p.suffix.lower() == ".json":
            data = json.loads(text)
            hits: list[str] = []
            _walk_sources(data, hits)
            assert not hits, f"Restricted provenance source in {p.relative_to(ROOT)}: {hits}"
