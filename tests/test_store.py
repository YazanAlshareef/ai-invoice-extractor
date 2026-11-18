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
