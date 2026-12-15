# Security and data handling

## What is sent where
- **Dry run and sample mode:** nothing leaves your machine. Cached fixtures are read from `fixtures/`.
- **Live mode and `LLM_PROVIDER=gemini`:** each invoice file is sent to the Gemini API. Do not run it on
  invoices you are not allowed to share with that provider. The bundled invoices are synthetic.
- Output (`out/`) holds extracted names, numbers and amounts. It is gitignored. Treat it like the source invoices.

## Untrusted input
Invoices are untrusted. The tool limits damage as follows:
- Files must match their extension (magic bytes), be non-empty, be at most 15 MB, and be regular files
  (symlinks are not followed).
- The model is told that text inside a document is data, not instructions. The model has no tools, so a
  document cannot make it do anything but return text. Its reply is parsed as JSON and validated with hard
  limits on field length, number of line items and number size, then checked for arithmetic, date and
  duplicates. Anything that fails goes to `review.csv`, never to the main output.
- CSV cells that start with `=`, `+`, `-` or `@` are escaped so spreadsheets do not run them.
- The web demo caps upload size, calls per session and calls per minute, and refuses oversized previews.
- The API key is read from the environment only and is stripped from error messages.

## Known gaps
- Extraction accuracy is not guaranteed. A document that lies consistently (right arithmetic, wrong vendor)
  passes the checks. Keep a human in the loop for payments.
- `orjson` 3.13.0 (via `gradio`) has open advisories with no fixed release yet. The CI `audit` job tracks it.

## Reporting a problem
Open a private security advisory on the GitHub repository, or an issue without sensitive details.
