from pathlib import Path

import pytest

import audiobook.convert as convert_mod
from audiobook.cli import main
from conftest import FakeEngine


@pytest.fixture(autouse=True)
def _no_global_lexicon(tmp_path, monkeypatch):
    monkeypatch.setattr(convert_mod, "GLOBAL_LEXICON_PATH", tmp_path / "no-global.txt")


def _txt(tmp_path: Path) -> Path:
    p = tmp_path / "Tiny.txt"
    p.write_text("Chapter 1\n\nHello there. Bye now.\n", encoding="utf-8")
    return p


def test_convert_ok(tmp_path, capsys):
    assert main(["convert", str(_txt(tmp_path))], engine_factory=FakeEngine) == 0
    assert (tmp_path / "Tiny - Unknown.m4b").exists()
    assert "Tiny - Unknown.m4b" in capsys.readouterr().out


def test_convert_unsupported_file(tmp_path, capsys):
    bad = tmp_path / "x.docx"
    bad.write_text("x")
    assert main(["convert", str(bad)], engine_factory=FakeEngine) == 1
    assert capsys.readouterr().err.startswith("Error:")


def test_unknown_voice(tmp_path, capsys):
    assert main(["convert", str(_txt(tmp_path)), "--voice", "nope"], engine_factory=FakeEngine) == 2
    assert "af_heart" in capsys.readouterr().err


def test_voices_lists_default(capsys):
    assert main(["voices"], engine_factory=FakeEngine) == 0
    out = capsys.readouterr().out
    assert "af_heart" in out and "default" in out


def test_voice_and_speed_passed_through(tmp_path):
    eng = FakeEngine()
    main(["convert", str(_txt(tmp_path)), "--voice", "bm_george", "--speed", "1.2"], engine_factory=lambda: eng)
    assert eng.calls and all(v == "bm_george" and s == 1.2 for _, v, s in eng.calls)


def test_missing_file_is_clear_error(tmp_path, capsys):
    assert main(["convert", str(tmp_path / "nope.epub")], engine_factory=FakeEngine) == 1
    assert "couldn't find" in capsys.readouterr().err.lower()
