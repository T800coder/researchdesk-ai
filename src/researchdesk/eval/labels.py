"""Label schema, storage and freezing for the headline evaluation (DESIGN.md 10.5).

Labels are stored by headline ID only (no headline text), so the labels file can be
committed and, under D24, published with article links.
"""

from __future__ import annotations

import csv
import hashlib
import json
import random
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SUBJECT = ("yes", "no")
EFFECT = ("negative", "neutral", "positive")
EVENT_TYPES = (
    "earnings", "guidance", "regulatory", "management_change", "m_and_a", "litigation",
    "rating_action", "order_or_contract", "other",
)
MATERIALITY = ("1", "2", "3")
ALL_FIELDS = ("subject", "effect", "event_type", "materiality")

# Option B (DESIGN.md 10.5): a reference labeller labels all items and all fields; the human
# labels a fixed blind subset on two fields to validate the reference.
@dataclass(frozen=True)
class Labeller:
    file: str
    fields: tuple[str, ...]
    n: int | None  # None = all items


LABELLERS: dict[str, Labeller] = {
    "reference": Labeller("headline_labels_v1_reference.csv", ALL_FIELDS, None),
    "human": Labeller("headline_labels_v1_human.csv", ("subject", "effect"), 30),
}
# Discussed in the build conversation as a worked example, so excluded from the human subset.
EXCLUDED_FROM_HUMAN = frozenset({"N:INFY:2026-10-10:1"})
ORDER_SEED = {"reference": 101, "human": 202}
KAPPA_THRESHOLD = 0.6


def fields_for(labeller: str) -> tuple[str, ...]:
    return LABELLERS[labeller].fields


def file_for(labeller: str) -> str:
    return LABELLERS[labeller].file


class LabelError(ValueError):
    pass


def validate(label: dict[str, Any], known_ids: set[str],
             fields: tuple[str, ...] = ALL_FIELDS) -> dict[str, str]:
    """Return a clean label row or raise LabelError. Every requested field is required."""
    lid = str(label.get("id", ""))
    if lid not in known_ids:
        raise LabelError(f"unknown id {lid!r}")
    allowed = {
        "subject": SUBJECT, "effect": EFFECT, "event_type": EVENT_TYPES,
        "materiality": MATERIALITY,
    }
    row = {"id": lid}
    for field in fields:
        value = str(label.get(field, ""))
        if value not in allowed[field]:
            raise LabelError(f"{field} must be one of {allowed[field]}, got {value!r}")
        row[field] = value
    row["labelled_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    return row


def labeller_ids(all_ids: list[str], labeller: str) -> list[str]:
    """Items and display order for a labeller. 'human' gets a fixed 30-item subset."""
    ids = sorted(all_ids)
    n = LABELLERS[labeller].n
    if n is not None:
        pool = [i for i in ids if i not in EXCLUDED_FROM_HUMAN]
        ids = sorted(random.Random(7).sample(pool, min(n, len(pool))))
    random.Random(ORDER_SEED[labeller]).shuffle(ids)
    return ids


def read_labels(path: Path) -> dict[str, dict[str, str]]:
    if not path.exists():
        return {}
    with path.open(newline="", encoding="utf-8") as f:
        return {row["id"]: row for row in csv.DictReader(f)}


def write_label(path: Path, row: dict[str, str]) -> None:
    """Upsert one row and rewrite the file sorted by id, so diffs stay readable."""
    rows = read_labels(path)
    rows[row["id"]] = row
    cols = ["id", *[f for f in ALL_FIELDS if f in row], "labelled_at"]
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for key in sorted(rows):
            w.writerow(rows[key])
    tmp.replace(path)


def freeze(labels_path: Path, expected_ids: set[str], lock_path: Path) -> dict[str, Any]:
    """Hash a complete labels file. Model runs refuse to start without a matching lock."""
    rows = read_labels(labels_path)
    missing = expected_ids - set(rows)
    if missing:
        raise LabelError(f"{len(missing)} items unlabelled, e.g. {sorted(missing)[:3]}")
    data = labels_path.read_bytes()
    lock = {
        "labels_file": labels_path.name,
        "sha256": hashlib.sha256(data).hexdigest(),
        "items": len(rows),
        "frozen_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    lock_path.write_text(json.dumps(lock, indent=2), encoding="utf-8")
    return lock


def check_frozen(labels_path: Path, lock_path: Path) -> None:
    """Raise unless the labels file exists and matches its lock exactly."""
    if not lock_path.exists():
        raise LabelError("labels are not frozen; run the freeze step first")
    lock = json.loads(lock_path.read_text(encoding="utf-8"))
    actual = hashlib.sha256(labels_path.read_bytes()).hexdigest()
    if actual != lock["sha256"]:
        raise LabelError("labels file changed after freezing")
