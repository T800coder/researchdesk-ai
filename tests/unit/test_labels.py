from pathlib import Path

import pytest

from researchdesk.eval import labels as L

GOOD = {"id": "N:A:1", "subject": "yes", "effect": "positive", "event_type": "earnings",
        "materiality": "2"}


def test_validate_accepts_complete_label() -> None:
    row = L.validate(GOOD, {"N:A:1"})
    assert row["effect"] == "positive" and row["labelled_at"]


@pytest.mark.parametrize("field,bad", [("subject", "maybe"), ("effect", ""),
                                       ("event_type", "rumour"), ("materiality", "4")])
def test_validate_rejects_bad_values(field: str, bad: str) -> None:
    with pytest.raises(L.LabelError):
        L.validate({**GOOD, field: bad}, {"N:A:1"})


def test_validate_rejects_unknown_id() -> None:
    with pytest.raises(L.LabelError):
        L.validate(GOOD, {"N:B:1"})


def test_write_is_upsert_and_freeze_detects_changes(tmp_path: Path) -> None:
    out, lock = tmp_path / "labels.csv", tmp_path / "lock.json"
    L.write_label(out, L.validate(GOOD, {"N:A:1"}))
    L.write_label(out, L.validate({**GOOD, "effect": "neutral"}, {"N:A:1"}))
    assert L.read_labels(out)["N:A:1"]["effect"] == "neutral"
    with pytest.raises(L.LabelError):
        L.freeze(out, {"N:A:1", "N:A:2"}, lock)  # incomplete
    L.freeze(out, {"N:A:1"}, lock)
    L.check_frozen(out, lock)
    L.write_label(out, L.validate(GOOD, {"N:A:1"}))
    with pytest.raises(L.LabelError):
        L.check_frozen(out, lock)


def test_human_labeller_gets_fixed_subset_without_discussed_item() -> None:
    ids = [f"N:A:{k}" for k in range(100)] + ["N:INFY:2026-10-10:1"]
    a, b = L.labeller_ids(ids, "human"), L.labeller_ids(ids, "human")
    assert a == b and len(a) == 30 and set(a) <= set(ids)
    assert "N:INFY:2026-10-10:1" not in a
    assert sorted(L.labeller_ids(ids, "reference")) == sorted(ids)


def test_human_labels_need_only_two_fields(tmp_path: Path) -> None:
    row = L.validate({"id": "N:A:1", "subject": "no", "effect": "neutral"}, {"N:A:1"},
                     L.fields_for("human"))
    out = tmp_path / "h.csv"
    L.write_label(out, row)
    assert out.read_text().splitlines()[0] == "id,subject,effect,labelled_at"
