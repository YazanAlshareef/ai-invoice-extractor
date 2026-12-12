# Improvement log

## 2026-11-15, cycle 1

Baseline: 38 tests pass. The dry run gives 6 ok and 6 review, and the evaluation scores 81/84. No linter or type checker is installed or configured.

### Done this cycle (branches awaiting review, not merged)

| Item | Branch | Result |
|---|---|---|
| Reject currency codes that are not three capital letters (4d47eff). Behaviour change: lowercase or odd codes such as "usd" or "12$" now go to review. | fix/currency-letters | 39 tests pass, new test fails on main |
| Escape formula-looking text in CSV output (fd8531d). Behaviour change: text cells starting with = + - @ tab or CR get a leading apostrophe in the CSV files. | fix/csv-formula-escape | 39 tests pass, new test fails on main |
| Close the store when a run stops on a fatal error (233854c). Behaviour change: the store now always closes. | fix/close-store-on-error | 39 tests pass, new test fails on main |

Each branch was reviewed on its own against main (eb346a7).

### Not checked

- CLI error output after the store fix.
- README text on the CSV format and on currency.
- A dry run on each branch.
- Live Gemini calls and the default model name.
- Lint and type results.

### Backlog, top 5 not yet done

1. Whitespace-only text and unbounded numbers pass the schema (extractor/schema.py:9, 10-12, 16, 17, 19-21). Effort S, risk low. Changes behaviour: some rows move to review. Text part done 2026-12-12 (str_strip_whitespace). Number bounds still open: picking a cap needs real invoices.
2. SQLite commit and CSV append are not one unit (extractor/store.py:46-54, extractor/pipeline.py:37). A failed CSV write can leave the CSV behind SQLite for good. Effort M, risk medium.
3. Test gaps: no direct tests for Store, the CLI, `score`, `report`, `get_extractor` or synth (tests/test_evaluate.py:11-22). Effort M, risk low. Store, score and report done 2026-12-12 (8 tests; one pins that a repeated vendor+number is refused by SQLite before any CSV row is written). CLI, get_extractor and synth still have no direct tests.
4. The default model name is one the README says never worked (extractor/llm.py:62, .env.example line 3, README.md:67). The right value cannot be confirmed without a live call. Effort S.
5. `evaluate` divides by zero when truth/ is empty (extractor/evaluate.py:54, 57-60). Follows from the code, not run. Effort S, risk low. Done earlier: report() returns a message when there are no rows.

### Lessons

- Each new test was run against main and fails there. That shows the test covers the change.
- The docs said a currency that is not three letters is rejected (WALKTHROUGH.md:7), but the schema only checked length. Lowercase codes are sent to review, not changed to upper case.
- Fatal errors skipped `store.close()` because `run()` had no try/finally (extractor/pipeline.py:42-50).

### Diagrams

Diagrams live on the docs/diagrams branch, in docs/diagrams/ (architecture.md, bpmn.md, classes.md, database.md, invoice-pipeline.bpmn, sequences.md, validation.md).

### Status

All branches are local and await the owner's approval. Nothing is pushed or merged.
