"""inbox file -> extractor -> validate -> checks -> store or review."""
import hashlib
import json
from datetime import date
from pathlib import Path

from . import checks
from .llm import ExtractionError, FatalExtractionError
from .store import Store

EXTS = {".pdf", ".png", ".jpg", ".jpeg"}
MAX_FILE_BYTES = 15 * 1024 * 1024  # same ceiling the Gemini upload uses
MAGIC = {".pdf": (b"%PDF",), ".png": (b"\x89PNG\r\n\x1a\n",), ".jpg": (b"\xff\xd8\xff",), ".jpeg": (b"\xff\xd8\xff",)}
RAW_LIMIT = 20_000  # characters of raw model output kept in review.csv


def check_file(path: Path) -> str | None:
    """Cheap checks before the file is read into memory or sent anywhere. Returns a reason or None."""
    try:
        if path.is_symlink() or not path.is_file():
            return "not a regular file (symlinks and special files are not followed)"
        size = path.stat().st_size
        if size == 0:
            return "file is empty"
        if size > MAX_FILE_BYTES:
            return f"file too large ({size // 1024} KB, limit {MAX_FILE_BYTES // 1024} KB)"
        with path.open("rb") as f:
            head = f.read(8)
    except OSError as e:
        return f"could not read file: {e}"
    if not head.startswith(MAGIC[path.suffix.lower()]):
        return f"content is not a real {path.suffix.lower()[1:].upper()}"
    return None


def _raw_for_review(raw):
    text = json.dumps(raw)
    if len(text) > RAW_LIMIT:
        return {"truncated": text[:RAW_LIMIT]}
    return raw


def process_file(path: Path, extractor, store: Store, seen: set[str], today: date | None = None,
                 hashes: set[str] | None = None):
    """Returns ("ok", []), ("review", reasons) or ("skipped", [])."""
    bad = check_file(path)
    if bad:
        store.add_review(path.name, [bad], None)
        return "review", [bad]
    try:
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError as e:  # locked, deleted mid-run, permissions: fail this file only
        store.add_review(path.name, [f"could not read file: {e}"], None)
        return "review", [f"could not read file: {e}"]
    if hashes is not None and digest in hashes:
        return "skipped", ["already stored"]
    try:
        raw = extractor.extract(path)
    except FatalExtractionError:
        raise
    except ExtractionError as e:
        store.add_review(path.name, [f"extraction failed: {e}"], None)
        return "review", [str(e)]
    inv, problems = checks.validate(raw)
    if inv is not None:
        try:
            problems = (checks.check_totals(inv) + checks.check_date(inv, today)
                        + checks.check_duplicate(inv, seen) + checks.check_confidence(inv))
        except ArithmeticError as e:  # belt and braces: one bad document must not stop the batch
            problems = [f"checks could not run: {type(e).__name__}"]
    if inv is None or problems:  # a failed schema always comes with problems
        store.add_review(path.name, problems, _raw_for_review(raw))
        return "review", problems
    store.add_invoice(inv, path.name, digest)
    seen.add(checks.dup_key(inv))
    return "ok", []


def run(inbox, extractor, out_dir="out", today: date | None = None):
    store = Store(out_dir)
    seen, hashes = store.seen_keys(), store.seen_hashes()
    results = {}
    try:
        for p in sorted(Path(inbox).iterdir()):
            if p.suffix.lower() in EXTS:
                results[p.name] = process_file(p, extractor, store, seen, today, hashes)
    finally:
        store.close()
    return results
