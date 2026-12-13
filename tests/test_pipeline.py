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
    (inbox / "x.pdf").write_bytes(b"x")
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
