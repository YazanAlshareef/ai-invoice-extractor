import json

import pytest

from extractor import demo
from extractor.llm import GeminiExtractor
from tests.test_llm import Boom, FakeClient

GOOD = {"vendor": "Acme", "invoice_number": "A-1", "invoice_date": "2026-01-05", "subtotal": 10, "tax": 1,
        "total": 11, "currency": "USD", "confidence": 0.95,
        "line_items": [{"description": "Widget", "quantity": 1, "unit_price": 10, "amount": 10}]}


@pytest.fixture
def key(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "not-a-real-key")  # fake extractor never uses it


@pytest.fixture
def pdf(tmp_path):
    p = tmp_path / "a.pdf"
    p.write_bytes(b"%PDF-1.4 fake")
    return p


def fake(script):
    return GeminiExtractor(client=FakeClient(script), model="m", sleep=lambda s: None, min_interval=0)


def test_sample_mode_ok_and_review_with_reason():
    ok = demo.run_sample("inv_01.pdf")
    assert ok.mode == "sample" and ok.status == "ok" and ok.raw is not None and ok.raw["vendor"]
    bad = demo.run_sample("inv_11.pdf")
    assert bad.status == "review" and any("future" in r for r in bad.reasons)
    assert dict((a, b) for a, b, _ in bad.checks)["Date"] is False
    dup = demo.run_sample("inv_10.pdf")
    assert dict((a, b) for a, b, _ in dup.checks)["Duplicates"] is False


def test_sample_statuses_match_cli_test_expectations():
    ok = {n for n in demo.sample_names() if demo.run_sample(n).status == "ok"}
    assert ok == {"inv_01.pdf", "inv_02.pdf", "inv_03.pdf", "inv_05.pdf", "inv_07.pdf", "inv_08.png"}


def test_sample_rejects_unknown_name():
    with pytest.raises(demo.DemoError):
        demo.run_sample("../README.md")


def test_live_disabled_without_key(monkeypatch, pdf):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    assert not demo.live_enabled()
    with pytest.raises(demo.DemoError, match="off"):
        demo.run_live(pdf, "s", demo.CallLimiter(), fake([json.dumps(GOOD)]))


def test_live_enabled_flag():
    assert demo.live_enabled({"GEMINI_API_KEY": "x"}) and not demo.live_enabled({})


def test_rejects_bad_type_size_and_content(tmp_path):
    txt = tmp_path / "a.txt"
    txt.write_text("hi")
    with pytest.raises(demo.DemoError, match="PDF, PNG and JPG"):
        demo.check_upload(txt)
    big = tmp_path / "big.pdf"
    big.write_bytes(b"%PDF" + b"0" * demo.MAX_UPLOAD_BYTES)
    with pytest.raises(demo.DemoError, match="limit is 5 MB"):
        demo.check_upload(big)
    fake_png = tmp_path / "x.png"
    fake_png.write_bytes(b"not a png at all")
    with pytest.raises(demo.DemoError, match="does not look like"):
        demo.check_upload(fake_png)
    with pytest.raises(demo.DemoError):
        demo.check_upload(None)


def test_live_ok_and_upload_deleted(key, pdf):
    r = demo.run_live(pdf, "s", demo.CallLimiter(), fake([json.dumps(GOOD)]))
    assert r.mode == "live" and r.status == "ok" and r.raw is not None and r.raw["vendor"] == "Acme"
    assert not pdf.exists()


def test_live_review_on_bad_totals(key, pdf):
    r = demo.run_live(pdf, "s", demo.CallLimiter(), fake([json.dumps({**GOOD, "total": 99})]))
    assert r.status == "review" and dict((a, b) for a, b, _ in r.checks)["Totals"] is False


def test_live_extraction_failure_is_review(key, pdf):
    r = demo.run_live(pdf, "s", demo.CallLimiter(), fake(["not json"]))
    assert r.status == "review" and r.raw is None and r.checks[0][0] == "Extraction"


def test_live_fatal_error_has_safe_message(key, pdf):
    with pytest.raises(demo.DemoError, match="key or model"):
        demo.run_live(pdf, "s", demo.CallLimiter(), fake([Boom(401, "secret detail")]))


def test_session_cap():
    lim = demo.CallLimiter(session_cap=2, per_minute=100)
    lim.acquire("a")
    lim.acquire("a")
    with pytest.raises(demo.DemoError, match="Session limit"):
        lim.acquire("a")
    lim.acquire("b")  # other sessions unaffected


def test_global_per_minute_cap_resets():
    t = [0.0]
    lim = demo.CallLimiter(session_cap=99, per_minute=2, clock=lambda: t[0])
    lim.acquire("a")
    lim.acquire("b")
    with pytest.raises(demo.DemoError, match="busy"):
        lim.acquire("c")
    t[0] = 61
    lim.acquire("c")


def test_rejected_upload_does_not_use_quota(key, tmp_path):
    lim = demo.CallLimiter(session_cap=1)
    bad = tmp_path / "a.txt"
    bad.write_text("x")
    with pytest.raises(demo.DemoError):
        demo.run_live(bad, "s", lim)
    assert lim.left("s") == 1


def test_preview_refuses_huge_image_and_zero_page_pdf(tmp_path, monkeypatch):
    import pytest
    from PIL import Image
    from extractor import demo
    monkeypatch.setattr(demo, "MAX_PREVIEW_PIXELS", 100)
    big = tmp_path / "big.png"
    Image.new("RGB", (20, 20)).save(big)
    with pytest.raises(demo.DemoError):
        demo.preview(big)
    monkeypatch.setattr(demo, "MAX_PDF_PAGE_POINTS", 10)
    with pytest.raises(demo.DemoError):
        demo.preview(demo.SAMPLES / "inv_01.pdf")
