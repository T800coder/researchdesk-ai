"""Annual-report verification on SYNTHETIC files (not real data)."""

import hashlib
from pathlib import Path

import pytest

from researchdesk.data import screener
from researchdesk.data.provenance import Datum
from researchdesk.data.store import Store
from researchdesk.data.verify import load_figures, verify_against_screener


def sdatum(field: str, value: float) -> Datum:
    return Datum("SYN", field, "2026-03-31", value, "INR_cr", screener.SOURCE, "x", "h",
                 "2026-03-31", "2026-06-29", "t")


def setup(tmp_path: Path, report_equity: str) -> tuple[Store, list[Datum]]:
    filings = tmp_path / "filings"
    filings.mkdir()
    pdf = filings / "ar.pdf"
    pdf.write_bytes(b"%PDF-synthetic")
    sha = hashlib.sha256(pdf.read_bytes()).hexdigest()
    csv = tmp_path / "figs.csv"
    csv.write_text(
        "entity,field,period_end,value,unit,document,document_sha256,printed_page,line_item,note\n"
        f"SYN,shareholders_equity,2026-03-31,{report_equity},INR_cr,AR,{sha},10,Equity,\n")
    store = Store(tmp_path / "db.sqlite")
    store.put([sdatum("equity_share_capital", 100.0), sdatum("reserves", 900.0)])
    return store, load_figures(csv, filings)


def test_match_marks_screener_components_s(tmp_path: Path) -> None:
    store, figs = setup(tmp_path, "1000")
    [res] = verify_against_screener(store, figs)
    assert res.status == "VERIFIED"
    assert store.get("SYN", "reserves", screener.SOURCE)[0].verification == "S"
    assert store.get("SYN", "shareholders_equity", "annual_report")[0].verification == "S"


def test_mismatch_leaves_screener_unmarked(tmp_path: Path) -> None:
    store, figs = setup(tmp_path, "1020")
    [res] = verify_against_screener(store, figs)
    assert res.status == "MISMATCH"
    assert store.get("SYN", "reserves", screener.SOURCE)[0].verification == ""


def test_changed_document_is_refused(tmp_path: Path) -> None:
    store, _ = setup(tmp_path, "1000")
    (tmp_path / "filings" / "ar.pdf").write_bytes(b"%PDF-edited")
    with pytest.raises(ValueError):
        load_figures(tmp_path / "figs.csv", tmp_path / "filings")
