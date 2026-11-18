# Classes

Class diagram of the Pydantic models, the extractor adapters and the store.

```mermaid
classDiagram
    class Invoice {
        str vendor
        str invoice_number
        date invoice_date
        Decimal subtotal
        Decimal tax
        Decimal total
        str currency
        float confidence
    }
    class LineItem {
        str description
        Decimal quantity
        Decimal unit_price
        Decimal amount
    }
    Invoice "1" *-- "1..*" LineItem : line_items

    class ExtractionError
    class FatalExtractionError
    Exception <|-- ExtractionError
    ExtractionError <|-- FatalExtractionError

    class GeminiExtractor {
        +extract(path) dict
        -_call(path)
        -_throttle()
    }
    class FixtureExtractor {
        +extract(path) dict
    }
    GeminiExtractor ..> ExtractionError : raises
    GeminiExtractor ..> FatalExtractionError : raises on 401 403 404
    FixtureExtractor ..> ExtractionError : raises

    class Store {
        +seen_hashes() set
        +seen_keys() set
        +add_invoice(inv, source_file, file_hash)
        +add_review(source_file, reasons, raw)
        +close()
    }
    Store ..> Invoice : stores
```

`GeminiExtractor` and `FixtureExtractor` share no base class. `process_file` only needs an object with `extract(path)`.

Sources:
[`schema.py`](../../extractor/schema.py),
[`llm.py`](../../extractor/llm.py),
[`store.py`](../../extractor/store.py)
