import csv

from extractor.store import Store
from .test_checks import inv


def test_csv_escapes_formula_text_but_not_numbers(tmp_path):
    i = inv(vendor="=HYPERLINK(\"x\")", invoice_number="@a", line_items=[
        {"description": "+cmd", "quantity": "2", "unit_price": "10.00", "amount": "20.00"},
        {"description": "y", "quantity": "1", "unit_price": "10.00", "amount": "10.00"}])
    s = Store(tmp_path)
    s.add_invoice(i, "a.pdf")
    s.close()
    inv_row = next(csv.DictReader(open(tmp_path / "invoices.csv", encoding="utf-8")))
    assert inv_row["vendor"].startswith("'=") and inv_row["invoice_number"] == "'@a" and inv_row["total"] == "33.00"
    lines = list(csv.DictReader(open(tmp_path / "line_items.csv", encoding="utf-8")))
    assert lines[0]["description"] == "'+cmd" and lines[1]["description"] == "y"


def test_csv_escapes_formula_file_name_and_reason(tmp_path):
    s = Store(tmp_path)
    s.add_invoice(inv(), "=HYPERLINK(\"x\").pdf")
    s.add_review("@b.pdf", ["-bad"], None)
    s.close()
    assert _rows(tmp_path / "invoices.csv")[0]["source_file"] == "'=HYPERLINK(\"x\").pdf"
    review = _rows(tmp_path / "review.csv")[0]
    assert review["source_file"] == "'@b.pdf" and review["reason"] == "'-bad" and review["raw_json"] == "null"


def _rows(path):
    with open(path, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def test_store_records_keys_hashes_and_line_items(tmp_path):
    s = Store(tmp_path)
    s.add_invoice(inv(vendor=" Acme ", invoice_number="A1"), "a.pdf", "hash-a")
    assert s.seen_keys() == {"acme|a1"}
    assert s.seen_hashes() == {"hash-a"}
    lines = s.db.execute("SELECT dup_key, description, quantity, amount FROM line_items ORDER BY rowid").fetchall()
    assert lines == [("acme|a1", "x", "2", "20.00"), ("acme|a1", "y", "1", "10.00")]
    s.close()


def test_store_keeps_data_after_reopen(tmp_path):
    s = Store(tmp_path)
    s.add_invoice(inv(), "a.pdf", "hash-a")
    s.close()
    s = Store(tmp_path)
    assert s.seen_keys() == {"acme|a1"} and s.seen_hashes() == {"hash-a"}
    s.close()
    assert len(_rows(tmp_path / "invoices.csv")) == 1  # header written once


def test_same_vendor_and_number_twice_is_refused_before_csv(tmp_path):
    import sqlite3

    import pytest

    s = Store(tmp_path)
    s.add_invoice(inv(), "a.pdf", "hash-a")
    with pytest.raises(sqlite3.IntegrityError):
        s.add_invoice(inv(vendor="ACME"), "b.pdf", "hash-b")
    assert s.seen_hashes() == {"hash-a"}
    assert s.db.execute("SELECT COUNT(*) FROM line_items").fetchone() == (2,)
    s.close()
    assert [r["source_file"] for r in _rows(tmp_path / "invoices.csv")] == ["a.pdf"]


def test_review_row_holds_reasons_and_raw_json(tmp_path):
    import json

    s = Store(tmp_path)
    s.add_review("bad.pdf", ["total mismatch", "low confidence"], {"vendor": "=X", "total": 5})
    s.close()
    (row,) = _rows(tmp_path / "review.csv")
    assert row["source_file"] == "bad.pdf"
    assert row["reason"] == "total mismatch; low confidence"
    assert json.loads(row["raw_json"]) == {"vendor": "=X", "total": 5}


def test_failed_csv_write_rolls_back_sqlite(tmp_path, monkeypatch):
    import extractor.store as store_mod
    real = store_mod._append

    def fail_on_lines(path, cols, row):
        if path.name == "line_items.csv":
            raise OSError("disk full")
        real(path, cols, row)

    s = Store(tmp_path)
    monkeypatch.setattr(store_mod, "_append", fail_on_lines)
    try:
        s.add_invoice(inv(), "a.pdf", "hash-a")
    except OSError:
        pass
    else:
        raise AssertionError("expected OSError")
    # nothing committed, so the next run processes the file again
    assert s.seen_keys() == set() and s.seen_hashes() == set()
    assert s.db.execute("SELECT count(*) FROM line_items").fetchone()[0] == 0
    monkeypatch.setattr(store_mod, "_append", real)
    s.add_invoice(inv(), "a.pdf", "hash-a")
    s.close()
    assert len(_rows(tmp_path / "line_items.csv")) == len(inv().line_items)
