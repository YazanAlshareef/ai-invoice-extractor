# Validation checks

Flowchart of the checks `process_file` applies to one extraction result, in order.

```mermaid
flowchart TD
    RAW["raw dict from extractor"] --> V["checks.validate<br/>Invoice.model_validate"]
    V -->|"ValidationError"| SP["problems: schema ..."]
    V -->|"valid"| T["check_totals<br/>line qty*price = amount<br/>line sum = subtotal<br/>subtotal+tax = total, tol 0.01"]
    T --> D["check_date<br/>not in future, not before 2015-01-01"]
    D --> U["check_duplicate<br/>dup_key vendor and number in seen"]
    U --> F["check_confidence<br/>confidence below 0.8"]
    F --> Q{"any problems?"}
    SP --> REV[("review.csv")]
    Q -->|"yes"| REV
    Q -->|"no"| OK[("SQLite and CSV")]
```

All four checks run even when an earlier one finds a problem, so the review reason lists every problem joined with `; `.

Sources:
[`checks.py`](../../extractor/checks.py),
[`pipeline.py`](../../extractor/pipeline.py)
