"""Logic behind the web demo (app.py). No Gradio imports, so it is easy to test.

Sample mode replays the cached fixtures through the normal pipeline. Live mode
sends one uploaded file to Gemini, behind size, type and rate limits.
"""
import functools
import io
import os
import tempfile
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from .llm import FatalExtractionError, FixtureExtractor, GeminiExtractor
from .pipeline import EXTS, process_file, run
from .store import Store

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = ROOT / "inbox"  # samples/ is empty; the bundled synthetic invoices live in inbox/
FIXTURES = ROOT / "fixtures"
# fixed so sample results do not change with the calendar (same date the tests use)
SAMPLE_TODAY = date(2026, 11, 6)

MAX_UPLOAD_BYTES = 5 * 1024 * 1024
SESSION_CAP = 5
GLOBAL_PER_MIN = 10  # Gemini free tier is roughly 10 requests/min

MAGIC = {".pdf": (b"%PDF",), ".png": (b"\x89PNG\r\n\x1a\n",), ".jpg": (b"\xff\xd8\xff",), ".jpeg": (b"\xff\xd8\xff",)}


class DemoError(Exception):
    """Message is safe to show to the visitor."""


@dataclass
class Result:
    mode: str  # "sample" or "live"
    name: str
    status: str  # "ok" or "review"
    reasons: list = field(default_factory=list)
    raw: dict | None = None
    checks: list = field(default_factory=list)  # (label, passed, detail)


class _Recorder:
    """Wraps an extractor so the raw model JSON can be shown next to the verdict."""

    def __init__(self, inner):
        self.inner, self.raw = inner, {}

    def extract(self, path):
        data = self.raw[path.name] = self.inner.extract(path)
        return data


# reason prefix -> check row. Prefixes come from extractor/checks.py.
CHECK_ROWS = [
    ("Schema", ("schema", "extraction failed")),
    ("Totals", ("line ", "subtotal+tax")),
    ("Date", ("date ",)),
    ("Duplicates", ("duplicate",)),
    ("Confidence", ("low confidence",)),
]


def build_checks(reasons, extracted=True):
    rows: list[tuple[str, bool | None, str]] = []
    for label, prefixes in CHECK_ROWS:
        hits = [r for r in reasons if r.startswith(prefixes)]
        rows.append((label, not hits, "; ".join(hits) or "ok"))
    if not extracted:  # nothing was read, so the later checks did not run
        rows = [("Extraction", False, "; ".join(reasons))] + [(a, None, "not run") for a, _, _ in rows]
    return rows


def _result(mode, name, status, reasons, raw):
    return Result(mode, name, status, list(reasons), raw, build_checks(reasons, raw is not None))


def sample_names(folder=SAMPLES):
    return sorted(p.name for p in Path(folder).iterdir() if p.suffix.lower() in EXTS)


@functools.cache
def _sample_batch(folder, fixtures):
    """Runs the whole sample folder once, in order, so duplicates are found as in a real batch."""
    rec = _Recorder(FixtureExtractor(fixtures))
    with tempfile.TemporaryDirectory() as tmp:
        res = run(folder, rec, tmp, SAMPLE_TODAY)
    return res, rec.raw


def run_sample(name, folder=SAMPLES, fixtures=FIXTURES) -> Result:
    if name not in sample_names(folder):
        raise DemoError("Pick one of the bundled sample invoices.")
    res, raw = _sample_batch(Path(folder), Path(fixtures))
    status, reasons = res[name]
    return _result("sample", name, "ok" if status == "ok" else "review", reasons, raw.get(name))


def live_enabled(env=None) -> bool:
    return bool((os.environ if env is None else env).get("GEMINI_API_KEY"))


class CallLimiter:
    """Per-session cap plus a global calls-per-minute cap."""

    def __init__(self, session_cap=SESSION_CAP, per_minute=GLOBAL_PER_MIN, clock=time.monotonic):
        self.session_cap, self.per_minute, self.clock = session_cap, per_minute, clock
        self.sessions: dict[str, int] = {}
        self.recent: deque[float] = deque()
        self.lock = threading.Lock()

    def acquire(self, session):
        with self.lock:
            now = self.clock()
            while self.recent and now - self.recent[0] >= 60:
                self.recent.popleft()
            if self.sessions.get(session, 0) >= self.session_cap:
                raise DemoError(f"Session limit reached: {self.session_cap} live extractions per session.")
            if len(self.recent) >= self.per_minute:
                raise DemoError("The demo is busy (too many requests this minute). Try again in a minute.")
            self.sessions[session] = self.sessions.get(session, 0) + 1
            self.recent.append(now)

    def left(self, session):
        return self.session_cap - self.sessions.get(session, 0)


def check_upload(path) -> Path:
    if not path:
        raise DemoError("Choose a file first.")
    p = Path(path)
    ext = p.suffix.lower()
    if ext not in MAGIC:
        raise DemoError("Only PDF, PNG and JPG files are accepted.")
    size = p.stat().st_size
    if size > MAX_UPLOAD_BYTES:
        raise DemoError(f"File is {size / 1024 / 1024:.1f} MB; the limit is {MAX_UPLOAD_BYTES // 1024 // 1024} MB.")
    if size == 0:
        raise DemoError("The file is empty.")
    with p.open("rb") as f:
        head = f.read(8)
    if not head.startswith(MAGIC[ext]):
        raise DemoError(f"The file content does not look like a real {ext[1:].upper()}.")
    return p


def run_live(path, session, limiter, extractor=None) -> Result:
    """One uploaded file -> Gemini -> same checks as the CLI. Nothing is written to disk
    except inside a temp folder that is deleted before returning."""
    if not live_enabled():
        raise DemoError("Live mode is off: GEMINI_API_KEY is not set on this server.")
    p = check_upload(path)
    limiter.acquire(session)
    rec = _Recorder(extractor or GeminiExtractor(max_retries=2))
    try:
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(tmp)
            try:
                status, reasons = process_file(p, rec, store, set(), date.today())
            finally:
                store.close()
    except FatalExtractionError:
        raise DemoError("Gemini rejected the request (key or model problem). Check the server configuration.")
    finally:
        try:
            p.unlink()  # drop Gradio's temp copy of the upload
        except OSError:
            pass
    return _result("live", p.name, "ok" if status == "ok" else "review", reasons, rec.raw.get(p.name))


MAX_PREVIEW_PIXELS = 25_000_000  # a 5 MB file can still declare a huge canvas
MAX_PDF_PAGE_POINTS = 5000  # 5000 pt is about 70 inches; real invoices are ~600-850


def preview(path):
    """PNG/JPG as is; first page of a PDF as an image. In memory only."""
    from PIL import Image

    p = Path(path)
    if p.suffix.lower() != ".pdf":
        with Image.open(p) as im:  # reads the header only; refuse before decoding pixels
            if im.width * im.height > MAX_PREVIEW_PIXELS:
                raise DemoError("That image is too large to preview.")
            return im.copy()
    import pymupdf

    with pymupdf.open(p) as doc:
        if doc.page_count == 0:
            raise DemoError("That PDF has no pages.")
        rect = doc[0].rect
        if rect.width > MAX_PDF_PAGE_POINTS or rect.height > MAX_PDF_PAGE_POINTS:
            raise DemoError("That PDF page is too large to preview.")
        png = doc[0].get_pixmap(dpi=100).tobytes("png")
    return Image.open(io.BytesIO(png))
