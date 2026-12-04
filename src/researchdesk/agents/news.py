"""News & Events agent (DESIGN.md 9.3). Needs network (Google News) and an LLM.

1. Fetch dated headlines for the company (Google News RSS, India edition).
2. Keep the last 30 days up to the report date; dedupe on normalised title.
3. Keep the most recent ``MAX_ITEMS`` (the report's LLM budget is 25 calls in total).
4. Classify each with the P1b classifier (prompt news-v1, evaluated in docs/p1b_results.md):
   subject, effect, event type, materiality. Invalid output is retried twice, then the item
   is recorded as unclassified.
5. Aggregate items whose subject is the company, with a 30-day half-life:
     d_i = +1 positive, -1 negative, 0 neutral;  m_i = materiality / 3
     w_i = 0.5 ^ (age_days_i / 30)
     score = sum(w_i * d_i * m_i) / sum(w_i)                    in -1..+1
6. Overlay trigger (DESIGN 8.3): any company-subject item that is negative with
   materiality 3 in the last 30 days.

Headline text is untrusted. It reaches the classifier only inside <headline> tags with an
instruction never to follow it, and the classifier's output cannot enter a calculation
except this bounded score, which feeds only the conservative overlay and the report.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from typing import Any

from researchdesk.data import news as N
from researchdesk.eval import classifier as CL

WINDOW_DAYS = 30
HALF_LIFE_DAYS = 30.0
MAX_ITEMS = 20
DIRECTION = {"positive": 1.0, "negative": -1.0, "neutral": 0.0}


def gather(ticker: str, query: str, as_of: datetime) -> tuple[list[N.Headline], dict[str, Any]]:
    fetched_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    raw = N.fetch_feed(query)
    items = N.parse_feed(raw, ticker, query, fetched_at)
    items = N.dedupe(N.within_window(items, as_of, WINDOW_DAYS))
    items = sorted(items, key=lambda h: h.published)[-MAX_ITEMS:]
    meta = {"query": query, "fetched_at": fetched_at, "feed_sha256": N.sha256(raw),
            "feed_url": N.feed_url(query), "window_days": WINDOW_DAYS, "kept": len(items)}
    return N.assign_ids(items), meta


def aggregate(items: list[dict[str, Any]], as_of: datetime) -> dict[str, Any]:
    num = den = 0.0
    subject = 0
    trigger: list[str] = []
    for it in items:
        p = it.get("prediction")
        if not p or p.get("subject") != "yes":
            continue
        subject += 1
        age = (as_of - datetime.fromisoformat(it["published"])).total_seconds() / 86400
        w = 0.5 ** (max(age, 0.0) / HALF_LIFE_DAYS)
        num += w * DIRECTION[p["effect"]] * int(p["materiality"]) / 3.0
        den += w
        if p["effect"] == "negative" and p["materiality"] == "3" and age <= WINDOW_DAYS:
            trigger.append(it["id"])
    return {"score": (num / den) if den else None, "subject_count": subject,
            "overlay_trigger_ids": trigger, "overlay_triggered": bool(trigger)}


def run(client: Any, ticker: str, query: str, as_of: datetime) -> dict[str, Any]:
    heads, meta = gather(ticker, query, as_of)
    items: list[dict[str, Any]] = []
    calls = 0
    tokens = 0
    for h in heads:
        rec = CL.classify(client, asdict(h), repeat=1)
        calls += rec.attempts
        tokens += (rec.prompt_tokens or 0) + (rec.completion_tokens or 0)
        items.append({**asdict(h), "prediction": rec.prediction, "ok": rec.ok,
                      "error": rec.error, "latency_s": rec.latency_s})
    agg = aggregate(items, as_of)
    return {"meta": meta, "items": items, **agg, "llm_calls": calls, "tokens": tokens,
            "unclassified": sum(1 for i in items if not i["ok"]),
            "prompt_version": CL.PROMPT_VERSION}


def as_of_end_of_day(day: str) -> datetime:
    """The end of the report date in UTC, used as the news window end."""
    return datetime.fromisoformat(day).replace(tzinfo=timezone.utc) + timedelta(days=1)
