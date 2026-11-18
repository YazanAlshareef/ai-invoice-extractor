# Architecture

Component diagram of the extractor package and what it reads and writes.

```mermaid
flowchart LR
    CLI["__main__.py<br/>main()"] -->|"get_extractor()"| LLM["llm.py<br/>GeminiExtractor or FixtureExtractor"]
    CLI -->|"run()"| PIPE["pipeline.py<br/>run(), process_file()"]
    PIPE -->|"extract(path)"| LLM
    PIPE -->|"validate(), check_*()"| CHK["checks.py"]
    CHK -->|"Invoice.model_validate"| SCH["schema.py<br/>Invoice, LineItem"]
    PIPE -->|"add_invoice(), add_review()"| STORE["store.py<br/>Store"]
    INBOX[("inbox/<br/>PDF, PNG, JPG")] --> PIPE
    LLM -->|"live call"| GEM(["Gemini API"])
    FIX[("fixtures/*.json")] -->|"--dry-run"| LLM
    STORE --> DB[("out/invoices.sqlite")]
    STORE --> CSV[("out/invoices.csv<br/>out/line_items.csv")]
    STORE --> REV[("out/review.csv")]
    EVAL["evaluate.py"] -->|"extract(path)"| LLM
    EVAL --> TRUTH[("truth/*.json")]
    SYNTH["synth.py"] -.->|"generates"| INBOX
    SYNTH -.->|"generates"| FIX
    SYNTH -.->|"generates"| TRUTH
```

Sources:
[`__main__.py`](../../extractor/__main__.py),
[`pipeline.py`](../../extractor/pipeline.py),
[`llm.py`](../../extractor/llm.py),
[`checks.py`](../../extractor/checks.py),
[`schema.py`](../../extractor/schema.py),
[`store.py`](../../extractor/store.py),
[`evaluate.py`](../../extractor/evaluate.py),
[`synth.py`](../../extractor/synth.py)
