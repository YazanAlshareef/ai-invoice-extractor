import pytest

from extractor.llm import ExtractionError, FatalExtractionError, FixtureExtractor, GeminiExtractor, parse_json


class Boom(Exception):
    def __init__(self, code, msg="boom"):
        super().__init__(msg)
        self.code = code


class FakeClient:
    """Mimics client.models.generate_content; plays back a script of results/exceptions."""

    def __init__(self, script):
        self.script, self.calls = list(script), 0
        self.models = self

    def generate_content(self, **kw):
        self.calls += 1
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        return type("R", (), {"text": item})()


@pytest.fixture
def pdf(tmp_path):
    p = tmp_path / "a.pdf"
    p.write_bytes(b"%PDF-1.4 fake")
    return p


def make(script, **kw):
    sleeps: list[float] = []
    ex = GeminiExtractor(client=FakeClient(script), model="m", sleep=sleeps.append, min_interval=0, **kw)
    return ex, sleeps


def test_success_and_fenced_json(pdf):
    ex, _ = make(['```json\n{"vendor": "A"}\n```'])
    assert ex.extract(pdf) == {"vendor": "A"}


def test_retries_429_with_backoff_then_succeeds(pdf):
    ex, sleeps = make([Boom(429), Boom(503), '{"a": 1}'])
    assert ex.extract(pdf) == {"a": 1}
    assert ex._client.calls == 3 and len(sleeps) == 2
    assert sleeps[1] > sleeps[0]  # backoff grows


def test_uses_server_retry_delay(pdf):
    ex, sleeps = make([Boom(429, "quota. retryDelay: 23s"), '{"a": 1}'])
    ex.extract(pdf)
    assert 23 <= sleeps[0] < 24.1


def test_gives_up_after_max_retries(pdf):
    ex, _ = make([Boom(429)] * 3, max_retries=2)
    with pytest.raises(ExtractionError, match="429"):
        ex.extract(pdf)
    assert ex._client.calls == 3


@pytest.mark.parametrize("code", [401, 403, 404])
def test_fatal_codes_stop_the_run(pdf, code):
    ex, sleeps = make([Boom(code)])
    with pytest.raises(FatalExtractionError):
        ex.extract(pdf)
    assert ex._client.calls == 1 and sleeps == []


def test_400_fails_this_file_only(pdf):
    ex, sleeps = make([Boom(400)])
    with pytest.raises(ExtractionError) as e:
        ex.extract(pdf)
    assert not isinstance(e.value, FatalExtractionError)
    assert ex._client.calls == 1 and sleeps == []


def test_retry_sleep_is_capped(pdf):
    ex, sleeps = make([Boom(429, "retryDelay: 600s"), "{}"])
    ex.extract(pdf)
    assert sleeps[0] <= 61


def test_oversize_file_rejected_before_read(pdf, monkeypatch):
    monkeypatch.setattr("extractor.llm.MAX_BYTES", 5)
    ex, _ = make(["{}"])
    with pytest.raises(ExtractionError, match="too large"):
        ex.extract(pdf)
    assert ex._client.calls == 0


def test_bad_json_is_not_retried(pdf):
    ex, _ = make(["not json"])
    with pytest.raises(ExtractionError, match="valid JSON"):
        ex.extract(pdf)
    assert ex._client.calls == 1


def test_free_tier_spacing_between_calls(pdf):
    sleeps: list[float] = []
    ex = GeminiExtractor(client=FakeClient(["{}", "{}"]), model="m", min_interval=6,
                         sleep=sleeps.append, clock=lambda: 100.0)
    ex.extract(pdf)
    ex.extract(pdf)
    assert sleeps == [6]


def test_missing_key_message(pdf, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(ExtractionError, match="GEMINI_API_KEY"):
        GeminiExtractor(min_interval=0).extract(pdf)


def test_fixture_extractor(tmp_path, pdf):
    (tmp_path / "a.json").write_text('{"vendor": "F"}')
    assert FixtureExtractor(tmp_path).extract(pdf) == {"vendor": "F"}
    with pytest.raises(ExtractionError, match="no cached fixture"):
        FixtureExtractor(tmp_path / "none").extract(pdf)


def test_parse_json_rejects_non_object():
    with pytest.raises(ExtractionError):
        parse_json("[1]")


@pytest.mark.parametrize("text", [None, "", "   "])
def test_empty_reply_has_a_clear_message(text):
    with pytest.raises(ExtractionError, match="no text"):
        parse_json(text)


def test_api_key_is_redacted_from_error_text(monkeypatch):
    from extractor.llm import redact
    monkeypatch.setenv("GEMINI_API_KEY", "sekrit-key-123")
    assert "sekrit" not in redact("bad request ?key=sekrit-key-123 failed")
    assert "AIza" not in redact("url?key=AIzaSyA1234567890abcdefghijklmnop")


def test_failed_call_error_does_not_leak_key(monkeypatch):
    import pytest
    from extractor.llm import ExtractionError, GeminiExtractor
    monkeypatch.setenv("GEMINI_API_KEY", "sekrit-key-123")

    class Err(Exception):
        code = 400

    class Client:
        class models:
            @staticmethod
            def generate_content(**k):
                raise Err("400 for key sekrit-key-123")

    import tempfile
    import pathlib
    f = pathlib.Path(tempfile.mkdtemp()) / "a.pdf"
    f.write_bytes(b"%PDF-1.4")
    with pytest.raises(ExtractionError) as ei:
        GeminiExtractor(client=Client(), min_interval=0, sleep=lambda s: None).extract(f)
    assert "sekrit" not in str(ei.value)
