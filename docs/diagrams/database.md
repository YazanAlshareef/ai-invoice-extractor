# Database

ER diagram of the SQLite schema created by `Store`.

```mermaid
erDiagram
    invoices ||--|{ line_items : "dup_key"
    invoices {
        TEXT dup_key PK
        TEXT file_hash
        TEXT source_file
        TEXT vendor
        TEXT invoice_number
        TEXT invoice_date
        TEXT subtotal
        TEXT tax
        TEXT total
        TEXT currency
        REAL confidence
    }
    line_items {
        TEXT dup_key FK
        TEXT description
        TEXT quantity
        TEXT unit_price
        TEXT amount
    }
```

Money is stored as text so `Decimal` values are not rounded. `review.csv` is a plain CSV (`source_file`, `reason`, `raw_json`) and has no table.

Sources:
[`store.py`](../../extractor/store.py)
