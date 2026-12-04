"""Google News RSS: fetch, parse, clean, deduplicate and sample dated headlines.

Headline text is the feed's content, usable for personal, non-commercial purposes only.
It is stored under data/raw/ (git-ignored) and never committed or shown publicly.
"""

from __future__ import annotations

import calendar
import hashlib
import random
import re
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from urllib.parse import quote_plus

import feedparser
import requests

USER_AGENT = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) researchdesk"
TIMEOUT_S = 20


@dataclass(frozen=True)
class Headline:
    id: str
    ticker: str
    query: str
    title: str
    source: str | None
    published: str  # ISO 8601, UTC
    link: str
    fetched_at: str  # ISO 8601, UTC


def feed_url(query: str) -> str:
    """Google News RSS search URL, India edition, English."""
    return (
        f"https://news.google.com/rss/search?q={quote_plus(query)}"
        "&hl=en-IN&gl=IN&ceid=IN:en"
    )


def fetch_feed(query: str) -> bytes:
    resp = requests.get(feed_url(query), headers={"User-Agent": USER_AGENT}, timeout=TIMEOUT_S)
    resp.raise_for_status()
    return resp.content


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# Google News appends " - Publisher" to every title.
_PUBLISHER_SUFFIX = re.compile(r"\s+-\s+([^-]{2,80})$")


def split_title(raw: str) -> tuple[str, str | None]:
    """Split 'Headline text - Publisher' into ('Headline text', 'Publisher')."""
    raw = " ".join(raw.split())
    m = _PUBLISHER_SUFFIX.search(raw)
    if not m:
        return raw, None
    return raw[: m.start()].strip(), m.group(1).strip()


def normalise(title: str) -> str:
    """Lower-case, letters and digits only, single spaces. Used only for deduplication."""
    return " ".join(re.sub(r"[^a-z0-9]+", " ", title.lower()).split())


def parse_feed(xml: bytes, ticker: str, query: str, fetched_at: str) -> list[Headline]:
    """Parse RSS bytes into Headlines. Items without a publication date are dropped."""
    feed = feedparser.parse(xml)
    out: list[Headline] = []
    for e in feed.entries:
        parsed = getattr(e, "published_parsed", None)
        if not parsed:
            continue
        published = datetime.fromtimestamp(calendar.timegm(parsed), tz=timezone.utc)
        title, suffix_source = split_title(str(e.get("title", "")))
        src = e.get("source")
        source = str(src.get("title")) if src and src.get("title") else suffix_source
        if not title:
            continue
        out.append(
            Headline(
                id="",
                ticker=ticker,
                query=query,
                title=title,
                source=source,
                published=published.isoformat(timespec="seconds"),
                link=str(e.get("link", "")),
                fetched_at=fetched_at,
            )
        )
    return out


def within_window(items: list[Headline], end: datetime, days: int) -> list[Headline]:
    """Keep items published in the `days` days up to and including `end`."""
    start = end - timedelta(days=days)
    return [h for h in items if start <= datetime.fromisoformat(h.published) <= end]


def dedupe(items: list[Headline]) -> list[Headline]:
    """Drop repeats of the same normalised title, keeping the earliest publication."""
    seen: set[str] = set()
    out: list[Headline] = []
    for h in sorted(items, key=lambda x: (x.published, x.title)):
        key = normalise(h.title)
        if key in seen:
            continue
        seen.add(key)
        out.append(h)
    return out


def sample(items: list[Headline], n: int, seed: int) -> list[Headline]:
    """Deterministic sample of up to n items. Never pads: fewer items in, fewer out."""
    ordered = sorted(items, key=lambda x: (x.published, x.title))
    if len(ordered) <= n:
        return ordered
    picked = random.Random(seed).sample(ordered, n)
    return sorted(picked, key=lambda x: (x.published, x.title))


def assign_ids(items: list[Headline]) -> list[Headline]:
    """IDs of the form N:TICKER:YYYY-MM-DD:k, k counting within the same ticker and day."""
    counts: dict[tuple[str, str], int] = {}
    out: list[Headline] = []
    for h in items:
        day = h.published[:10]
        k = counts.get((h.ticker, day), 0) + 1
        counts[(h.ticker, day)] = k
        out.append(replace(h, id=f"N:{h.ticker}:{day}:{k}"))
    return out
