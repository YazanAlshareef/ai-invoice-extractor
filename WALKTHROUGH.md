# Walkthrough: what each file does

The short version: a file lands in `inbox/`, `llm.py` gets JSON out of it (from a model, or from a cached fixture), `schema.py` checks the shape, `checks.py` checks the numbers, and `store.py` either saves the row or sends it to `review.csv`. If a file's hash is already stored, a re-run skips it.

## extractor/

**`schema.py`** has two Pydantic models, `Invoice` and `LineItem`. Money is `Decimal` so that 0.1 + 0.2 really is 0.3. A missing vendor, a bad date, a negative total, an empty line list or a currency that isn't three capital letters (so `usd` goes to review) is rejected here, before any check runs.

**`llm.py`** is the only file that knows which provider is in use. `GeminiExtractor` sends the PDF or image bytes with a prompt and asks for JSON. When the service says 429 or 5xx it waits and tries again, using the server's own "retry in N seconds" hint if there is one, and never waiting more than 60 s. It also leaves 6 s between calls so the free tier doesn't push back.

Some errors are not worth retrying. A bad key or a retired model (401, 403, 404) would fail every file the same way, so those raise `FatalExtractionError` and stop the run. A 400 only sends that one file to review. Files over 15 MB are refused before upload, and an empty or blocked reply from the model becomes a readable message instead of a JSON error.

`FixtureExtractor` is what `--dry-run` uses. It reads `fixtures/<name>.json` and calls nothing. `get_extractor` picks between the two from the flag or from `LLM_PROVIDER`.

**`checks.py`** holds the sanity checks. Each one returns a list of problems. They cover quantity times price against the line amount, the line sum against the subtotal, subtotal plus tax against the total (one cent of slack), a date that is in the future or before 2015, a repeat of vendor plus invoice number (case doesn't matter), and confidence under 0.8.

**`store.py`** writes `out/invoices.sqlite` plus `invoices.csv`, `line_items.csv` and `review.csv`. The SQLite table has a primary key on the duplicate key and keeps each file's hash, which is how a re-run knows what it has seen.

**`pipeline.py`** has `process_file`, which takes one file through read, extract, validate, check, then store or review. A file it can't read goes to review with the reason. `run` loops over the inbox.

**`__main__.py`** is the command line, `python -m extractor [--dry-run]`. It loads `.env.local` first.

**`synth.py`** makes the 12 fake invoices, the ground truth and the simulated model answers. It is seeded, so you get the same files every time.

**`evaluate.py`** compares what the extractor returns with `truth/`, field by field, and prints the score. If the run hits a fatal error it stops instead of printing a misleading score.

## Other files

- `requirements.txt` lists what the extractor needs at runtime: pydantic, google-genai, python-dotenv.
- `requirements-dev.txt` adds pytest, reportlab and pillow, which the tests and the generator use.
- `.env.example` is the template for `.env.local`. Copy it and fill in your own key. The real file is git-ignored.
- `.github/workflows/ci.yml` runs `python -m pytest -q` and `python -m extractor --dry-run` on every push to main and on pull requests. No secrets, no network calls to a model.
- `.gitignore` keeps `.env.local`, `out/`, databases and caches out of git.
- `LICENSE` is MIT.
- `extractor/__init__.py` is empty. It makes `extractor` a package so `python -m extractor` works.

## Data folders

- `inbox/` has the 12 synthetic invoices (9 PDF, 3 PNG), each stamped "SYNTHETIC SAMPLE".
- `truth/` is what is actually printed on each one. Invoices 10, 11 and 12 are planted problems: a duplicate of 01, a date in 2099, and a printed total that is 10.00 too high.
- `fixtures/` are stand-ins for model answers, written by hand. Four of them contain mistakes on purpose (the README lists them). They are not Gemini output.

## tests/

- `test_checks.py` covers the validators and each check.
- `test_llm.py` runs the adapter against a fake client: retries, backoff, the server's delay, giving up, fatal codes, bad and empty replies, the 6 s spacing, the missing key, oversize files.
- `test_pipeline.py` runs the whole pipeline on the synthetic set, including re-runs and files that can't be read.
- `test_evaluate.py` checks that a fatal error stops the accuracy report and that a missing inbox file exits cleanly.

## Questions I'd expect

**Why Decimal?** Float rounding would make "do the totals add up" unreliable.

**Why not trust the model's confidence?** It reports it about itself. The arithmetic checks don't depend on the model, and they caught most of the errors I planted.

**What do the checks miss?** A wrong value that is consistent with everything else. The misspelled vendor in inv_08 passes every check. Only a person, or a comparison with ground truth, finds it.

**Why a fixture mode?** So tests and CI need no key, no network and no quota.

**Has it run against Gemini?** No. See the Status section of the README.
