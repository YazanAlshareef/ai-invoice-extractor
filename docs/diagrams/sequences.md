# Sequences

## Invoice from inbox to stored row

Happy path of `process_file` for one file that passes every check.

```mermaid
sequenceDiagram
    participant R as pipeline.run
    participant P as pipeline.process_file
    participant X as extractor (llm.py)
    participant C as checks
    participant S as Store
    R->>S: seen_keys(), seen_hashes()
    R->>P: process_file(path, extractor, store, seen, today, hashes)
    P->>P: sha256 of file bytes
    P->>X: extract(path)
    X-->>P: raw dict
    P->>C: validate(raw)
    C-->>P: Invoice, no problems
    P->>C: check_totals, check_date, check_duplicate, check_confidence
    C-->>P: no problems
    P->>S: add_invoice(inv, name, digest)
    S->>S: insert into SQLite, append CSV rows
    P-->>R: "ok", []
```

## Review queue path

Three ways a file ends in `review.csv`, plus the fatal case that stops the run.

```mermaid
sequenceDiagram
    participant P as pipeline.process_file
    participant X as extractor (llm.py)
    participant C as checks
    participant S as Store
    P->>X: extract(path)
    alt FatalExtractionError
        X-->>P: raises
        P-->>P: re-raised, run stops, main() exits with error
    else ExtractionError
        X-->>P: raises
        P->>S: add_review(name, extraction failed, None)
        P-->>P: returns "review"
    else raw dict
        X-->>P: raw
        P->>C: validate(raw)
        alt schema invalid
            C-->>P: None, problems
        else valid
            C-->>P: Invoice
            P->>C: check_totals, check_date, check_duplicate, check_confidence
            C-->>P: problems
        end
        opt problems not empty
            P->>S: add_review(name, problems, raw)
            P-->>P: returns "review"
        end
    end
```

A file that cannot be read gets a review row before `extract` is called. A file whose hash is already in `invoices` returns `"skipped"` and writes nothing.

Sources:
[`pipeline.py`](../../extractor/pipeline.py),
[`checks.py`](../../extractor/checks.py),
[`llm.py`](../../extractor/llm.py),
[`store.py`](../../extractor/store.py),
[`__main__.py`](../../extractor/__main__.py)
