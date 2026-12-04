from datetime import datetime, timezone
from pathlib import Path

from researchdesk.data import news

FIXTURE = (Path(__file__).parents[1] / "fixtures" / "synthetic_feed.xml").read_bytes()
NOW = datetime(2026, 11, 29, tzinfo=timezone.utc)


def parsed() -> list[news.Headline]:
    return news.parse_feed(FIXTURE, "ACME", "Acme Corp", NOW.isoformat())


def test_split_title_removes_publisher() -> None:
    assert news.split_title("Big news - Example Times") == ("Big news", "Example Times")
    assert news.split_title("No publisher here") == ("No publisher here", None)


def test_parse_drops_undated_and_keeps_source() -> None:
    items = parsed()
    assert len(items) == 4
    assert items[0].title == "Acme Corp raises full-year guidance"
    assert items[0].source == "Example Times"
    assert items[1].source == "Other Daily"  # from the title suffix when <source> is absent


def test_window_drops_old_items() -> None:
    recent = news.within_window(parsed(), NOW, 365)
    assert all(h.published >= "2025-11-29" for h in recent)
    assert len(recent) == 3


def test_dedupe_ignores_case_and_punctuation_keeps_earliest() -> None:
    unique = news.dedupe(news.within_window(parsed(), NOW, 365))
    assert len(unique) == 2
    assert unique[0].link == "https://example.com/a"


def test_sample_is_deterministic_and_never_pads() -> None:
    items = parsed()
    assert news.sample(items, 2, 1) == news.sample(items, 2, 1)
    assert len(news.sample(items, 10, 1)) == len(items)


def test_assign_ids_counts_within_ticker_and_day() -> None:
    a = news.Headline("", "ACME", "q", "t1", None, "2026-11-02T10:00:00+00:00", "l", "f")
    b = news.Headline("", "ACME", "q", "t2", None, "2026-11-02T11:00:00+00:00", "l", "f")
    ids = [h.id for h in news.assign_ids([a, b])]
    assert ids == ["N:ACME:2026-11-02:1", "N:ACME:2026-11-02:2"]
