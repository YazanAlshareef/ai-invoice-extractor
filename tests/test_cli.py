import json
from pathlib import Path

import pytest

from extractor import synth
from extractor.__main__ import main
from extractor.llm import ExtractionError, FixtureExtractor, GeminiExtractor, get_extractor

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def no_env(tmp_path, monkeypatch):
    # run from an empty folder so no .env.local is read, and with no provider settings
    monkeypatch.chdir(tmp_path)
    for k in ("GEMINI_API_KEY", "LLM_PROVIDER"):
        monkeypatch.delenv(k, raising=False)
    return tmp_path


def test_get_extractor_dry_run_ignores_provider(no_env, monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    assert isinstance(get_extractor(True, "fx"), FixtureExtractor)


def test_get_extractor_needs_key_for_gemini(no_env):
    with pytest.raises(ExtractionError, match="GEMINI_API_KEY not set"):
        get_extractor()


def test_get_extractor_gemini_with_key(no_env, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-not-a-key")
    monkeypatch.setenv("LLM_PROVIDER", "Gemini")
    assert isinstance(get_extractor(), GeminiExtractor)


def test_get_extractor_fixture_provider_and_unknown(no_env, monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "FIXTURE")
    assert isinstance(get_extractor(), FixtureExtractor)
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    with pytest.raises(ExtractionError, match="unknown LLM_PROVIDER 'openai'"):
        get_extractor()


def test_cli_dry_run_prints_each_file_and_summary(no_env, capsys):
    out = no_env / "out"
    main(["--dry-run", "--inbox", str(ROOT / "inbox"), "--fixtures", str(ROOT / "fixtures"), "--out", str(out)])
    lines = capsys.readouterr().out.splitlines()
    assert sum(line.startswith("ok ") for line in lines) == 6
    assert sum(line.startswith("review ") for line in lines) == 6
    assert lines[-1] == f"6 written, 6 sent to review ({out}/review.csv)"
    assert (out / "invoices.csv").exists() and (out / "invoices.sqlite").exists()


def test_cli_second_run_skips_stored_files(no_env, capsys):
    args = ["--dry-run", "--inbox", str(ROOT / "inbox"), "--fixtures", str(ROOT / "fixtures"), "--out", str(no_env / "out")]
    main(args)
    capsys.readouterr()
    main(args)
    lines = capsys.readouterr().out.splitlines()
    assert sum(line.startswith("skipped ") for line in lines) == 6


def test_cli_without_key_exits_with_message(no_env):
    with pytest.raises(SystemExit) as e:
        main(["--inbox", str(ROOT / "inbox"), "--out", str(no_env / "out")])
    assert str(e.value).startswith("error: GEMINI_API_KEY not set")


def test_synth_rebuilds_committed_truth_and_fixtures(no_env, capsys):
    synth.main()
    assert capsys.readouterr().out.strip() == "wrote 12 synthetic invoices"
    for folder in ("truth", "fixtures"):
        made = sorted(p.name for p in (no_env / folder).iterdir())
        assert made == sorted(p.name for p in (ROOT / folder).iterdir())
        for name in made:
            assert json.loads((no_env / folder / name).read_text()) == json.loads((ROOT / folder / name).read_text()), name
    stems = {p.name for p in (no_env / "inbox").iterdir()}
    assert stems == {p.name for p in (ROOT / "inbox").iterdir()}


def test_synth_planted_problems():
    docs = synth.build_set()
    assert docs["inv_10"]["vendor"] == docs["inv_01"]["vendor"]
    assert docs["inv_10"]["invoice_number"] == docs["inv_01"]["invoice_number"]
    assert docs["inv_11"]["invoice_date"] == "2099-01-01"
    assert float(docs["inv_12"]["total"]) == pytest.approx(float(docs["inv_05"]["total"]) + 10)
    assert synth.build_set() == docs  # same seed, same set


def test_fixture_for_injects_only_listed_mistakes():
    docs = synth.build_set()
    assert synth.fixture_for("inv_02", docs["inv_02"]) == docs["inv_02"]
    assert synth.fixture_for("inv_09", docs["inv_09"])["confidence"] == 0.55
    assert synth.fixture_for("inv_08", docs["inv_08"])["vendor"] != docs["inv_08"]["vendor"]
    assert docs["inv_08"]["vendor"] in synth.VENDORS  # truth left untouched
