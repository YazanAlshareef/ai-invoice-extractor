from pathlib import Path
from typing import Any

import pytest

from extractor.evaluate import evaluate
from extractor.llm import FatalExtractionError

ROOT = Path(__file__).resolve().parent.parent


def test_fatal_error_stops_evaluation():
    class Retired:
        def extract(self, p):
            raise FatalExtractionError("404")

    with pytest.raises(FatalExtractionError):
        evaluate(Retired(), ROOT / "inbox", ROOT / "truth")


def test_truth_without_inbox_file_exits_cleanly(tmp_path):
    with pytest.raises(SystemExit, match="no file"):
        evaluate(None, tmp_path, ROOT / "truth")


def test_empty_truth_dir_reports_cleanly(tmp_path):
    from extractor.evaluate import report

    assert "no truth files" in report(evaluate(None, tmp_path, tmp_path))


TRUTH: dict[str, Any] = {"vendor": "Acme", "invoice_number": "A1", "invoice_date": "2026-01-10", "subtotal": "30.00",
         "tax": "3.00", "total": "33.00",
         "line_items": [{"description": "x", "quantity": "2", "unit_price": "10.00", "amount": "20.00"}]}


def test_score_compares_numbers_by_value_and_text_without_padding():
    from extractor.evaluate import score

    raw = {**TRUTH, "vendor": " Acme ", "subtotal": 30, "tax": "3", "total": 33.0,
           "line_items": [{"description": "x", "quantity": 2, "unit_price": "10", "amount": "20.0"}]}
    assert all(score(raw, TRUTH).values())


def test_score_marks_each_wrong_field():
    from extractor.evaluate import score

    raw = {**TRUTH, "vendor": "acme", "total": "33.01"}
    del raw["invoice_number"]
    got = score(raw, TRUTH)
    assert [k for k, ok in got.items() if not ok] == ["vendor", "invoice_number", "total"]  # case counts


def test_score_line_items_need_same_count_and_values():
    from extractor.evaluate import score

    extra = TRUTH["line_items"] + [{"description": "y", "quantity": "1", "unit_price": "1", "amount": "1"}]
    assert score({**TRUTH, "line_items": extra}, TRUTH)["line_items"] is False
    assert score({**TRUTH, "line_items": None}, TRUTH)["line_items"] is False
    wrong = [{**TRUTH["line_items"][0], "amount": "21.00"}]
    assert score({**TRUTH, "line_items": wrong}, TRUTH)["line_items"] is False


def test_report_counts_and_lists_wrong_fields():
    from extractor.evaluate import FIELDS, report

    good = {k: True for k in FIELDS + ["line_items"]}
    rows = {"inv1": good, "inv2": {**good, "total": False, "line_items": False}}
    out = report(rows).splitlines()
    assert "total            1/2 (50%)" in out
    assert "vendor           2/2 (100%)" in out
    assert "ALL FIELDS       12/14 (86%)" in out
    assert out[-1] == "  wrong in inv2: total, line_items"
