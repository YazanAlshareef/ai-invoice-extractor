import csv
from datetime import date
from pathlib import Path

from extractor.llm import ExtractionError, FixtureExtractor
from extractor.pipeline import run

ROOT = Path(__file__).resolve().parent.parent
TODAY = date(2026, 11, 6)


def rows(p):
    with open(p, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def one_file_inbox(tmp_path):
    inbox = tmp_path / "in"
    inbox.mkdir()
    (inbox / "x.pdf").write_bytes(b"%PDF-1.4 x")
    return inbox


def test_dry_run_on_synthetic_set(tmp_path):
    res = run(ROOT / "inbox", FixtureExtractor(ROOT / "fixtures"), tmp_path, TODAY)
    ok = sorted(k for k, (s, _) in res.items() if s == "ok")
    assert ok == ["inv_01.pdf", "inv_02.pdf", "inv_03.pdf", "inv_05.pdf", "inv_07.pdf", "inv_08.png"]
    review = {r["source_file"]: r["reason"] for r in rows(tmp_path / "review.csv")}
    assert set(review) == {"inv_04.png", "inv_06.pdf", "inv_09.pdf", "inv_10.pdf", "inv_11.pdf", "inv_12.png"}
    assert "duplicate" in review["inv_10.pdf"] and "future" in review["inv_11.pdf"]
    assert len(rows(tmp_path / "invoices.csv")) == 6


def test_rerun_writes_nothing_new(tmp_path):
    ex = FixtureExtractor(ROOT / "fixtures")
    run(ROOT / "inbox", ex, tmp_path, TODAY)
    res = run(ROOT / "inbox", ex, tmp_path, TODAY)
    assert sum(s == "ok" for s, _ in res.values()) == 0
    assert sum(s == "skipped" for s, _ in res.values()) == 6
    assert len(rows(tmp_path / "invoices.csv")) == 6
    # stored invoices are skipped, not re-reported as duplicates; only the 6 review files repeat
    assert len(rows(tmp_path / "review.csv")) == 12
    assert not any(r["source_file"] == "inv_01.pdf" for r in rows(tmp_path / "review.csv"))


def test_extraction_failure_goes_to_review(tmp_path):
    class Broken:
        def extract(self, p):
            raise ExtractionError("rate limited")

    res = run(one_file_inbox(tmp_path), Broken(), tmp_path / "out", TODAY)
    assert res["x.pdf"][0] == "review"
    assert "rate limited" in rows(tmp_path / "out" / "review.csv")[0]["reason"]


def test_schema_failure_goes_to_review(tmp_path):
    class Bad:
        def extract(self, p):
            return {"vendor": "A"}

    run(one_file_inbox(tmp_path), Bad(), tmp_path / "out", TODAY)
    assert "schema" in rows(tmp_path / "out" / "review.csv")[0]["reason"]


def test_fatal_error_stops_the_run(tmp_path):
    import pytest
    from extractor.llm import FatalExtractionError

    class RetiredModel:
        def extract(self, p):
            raise FatalExtractionError("404 model gone")

    with pytest.raises(FatalExtractionError):
        run(one_file_inbox(tmp_path), RetiredModel(), tmp_path / "out", TODAY)


def test_unreadable_file_goes_to_review(tmp_path, monkeypatch):
    inbox = one_file_inbox(tmp_path)
    real = Path.read_bytes
    monkeypatch.setattr(Path, "read_bytes", lambda self: (_ for _ in ()).throw(PermissionError("locked")) if self.name == "x.pdf" else real(self))
    res = run(inbox, FixtureExtractor(ROOT / "fixtures"), tmp_path / "out", TODAY)
    assert res["x.pdf"][0] == "review"
    assert "could not read" in rows(tmp_path / "out" / "review.csv")[0]["reason"]


def test_fatal_error_still_closes_the_store(tmp_path, monkeypatch):
    import pytest
    from extractor import pipeline
    from extractor.llm import FatalExtractionError

    closed = []
    real = pipeline.Store.close
    def close(self):
        closed.append(1)
        real(self)

    monkeypatch.setattr(pipeline.Store, "close", close)

    class RetiredModel:
        def extract(self, p):
            raise FatalExtractionError("404 model gone")

    with pytest.raises(FatalExtractionError):
        run(one_file_inbox(tmp_path), RetiredModel(), tmp_path / "out", TODAY)
    assert closed == [1]


def _raw(**over):
    base = {"vendor": "Acme", "invoice_number": "1", "invoice_date": "2026-01-01", "subtotal": 1, "tax": 0,
            "total": 1, "currency": "USD", "confidence": 1,
            "line_items": [{"description": "x", "quantity": 1, "unit_price": 1, "amount": 1}]}
    return {**base, **over}


class _Fixed:
    def __init__(self, raw):
        self.raw = raw

    def extract(self, p):
        return self.raw


def test_decimal_overflow_document_goes_to_review_not_crash(tmp_path):
    huge = _raw(line_items=[{"description": "x", "quantity": "1e999999", "unit_price": "1e999999", "amount": 1}])
    res = run(one_file_inbox(tmp_path), _Fixed(huge), tmp_path / "out", TODAY)
    assert res["x.pdf"][0] == "review"


def test_oversized_text_and_item_count_go_to_review(tmp_path):
    for n, raw in enumerate((_raw(vendor="A" * 201), _raw(line_items=[_raw()["line_items"][0]] * 501))):
        sub = tmp_path / str(n)
        sub.mkdir()
        res = run(one_file_inbox(sub), _Fixed(raw), sub / "out", TODAY)
        assert res["x.pdf"][0] == "review"


def test_file_that_is_not_what_its_extension_says_never_reaches_the_model(tmp_path):
    inbox = tmp_path / "in"
    inbox.mkdir()
    (inbox / "fake.pdf").write_bytes(b"<html>not a pdf</html>")
    (inbox / "empty.png").write_bytes(b"")

    class Boom:
        def extract(self, p):
            raise AssertionError("model must not be called")

    res = run(inbox, Boom(), tmp_path / "out", TODAY)
    assert res["fake.pdf"][0] == "review" and "not a real PDF" in res["fake.pdf"][1][0]
    assert res["empty.png"][0] == "review"


def test_symlink_in_inbox_is_not_followed(tmp_path):
    secret = tmp_path / "secret.pdf"
    secret.write_bytes(b"%PDF-1.4 outside the inbox")
    inbox = tmp_path / "in"
    inbox.mkdir()
    (inbox / "link.pdf").symlink_to(secret)

    class Boom:
        def extract(self, p):
            raise AssertionError("model must not be called")

    res = run(inbox, Boom(), tmp_path / "out", TODAY)
    assert res["link.pdf"][0] == "review" and "symlink" in res["link.pdf"][1][0]


def test_file_over_size_limit_is_refused(tmp_path, monkeypatch):
    from extractor import pipeline
    monkeypatch.setattr(pipeline, "MAX_FILE_BYTES", 5)
    res = run(one_file_inbox(tmp_path), _Fixed(_raw()), tmp_path / "out", TODAY)
    assert res["x.pdf"][0] == "review" and "too large" in res["x.pdf"][1][0]


def test_long_raw_reply_is_truncated_in_review_csv(tmp_path):
    raw = _raw(vendor="", junk="z" * 50_000)
    run(one_file_inbox(tmp_path), _Fixed(raw), tmp_path / "out", TODAY)
    cell = rows(tmp_path / "out" / "review.csv")[0]["raw_json"]
    assert len(cell) < 21_000 and "truncated" in cell
