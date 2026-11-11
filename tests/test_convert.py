import json
import subprocess
from pathlib import Path

import pytest

import audiobook.convert as convert_mod
from audiobook.chunk import Chunk
from audiobook.convert import Cancelled, ConvertOptions, convert_book, safe_filename
from conftest import FakeEngine


def _book(tmp_path: Path, name: str = "Tiny.txt") -> Path:
    p = tmp_path / name
    p.write_text(
        "Chapter 1\n\nAlpha one. Alpha two.\n\n"
        "Chapter 2\n\nBravo one. Bravo two.\n\n"
        "Chapter 3\n\nCharlie one. Charlie two.\n",
        encoding="utf-8",
    )
    return p


def _chapters(path: Path) -> list[dict]:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_chapters", "-show_format", "-of", "json", str(path)],
                         capture_output=True, text=True, check=True).stdout
    return json.loads(out)


@pytest.fixture(autouse=True)
def _no_global_lexicon(tmp_path, monkeypatch):
    monkeypatch.setattr(convert_mod, "GLOBAL_LEXICON_PATH", tmp_path / "no-global.txt")


def test_convert_produces_m4b(tmp_path):
    out = convert_book(_book(tmp_path), ConvertOptions(), FakeEngine())
    assert out == tmp_path / "Tiny - Unknown.m4b"
    info = _chapters(out)
    assert [c["tags"]["title"] for c in info["chapters"]] == ["Chapter 1", "Chapter 2", "Chapter 3"]
    assert not list(tmp_path.glob(".*.work"))


def test_resume_skips_done_chapters(tmp_path):
    book = _book(tmp_path)
    first = FakeEngine()
    with pytest.raises(Cancelled):
        convert_book(book, ConvertOptions(), first,
                     should_cancel=lambda: any("Bravo" in c[0] for c in first.calls))
    second = FakeEngine()
    convert_book(book, ConvertOptions(), second)
    assert not any("Alpha" in c[0] for c in second.calls)
    assert any("Charlie" in c[0] for c in second.calls)


def test_settings_change_invalidates_cache(tmp_path):
    book = _book(tmp_path)
    first = FakeEngine()
    with pytest.raises(Cancelled):
        convert_book(book, ConvertOptions(), first,
                     should_cancel=lambda: any("Bravo" in c[0] for c in first.calls))
    second = FakeEngine()
    convert_book(book, ConvertOptions(voice="bm_george"), second)
    assert second.calls and all(v == "bm_george" for _, v, _ in second.calls)
    assert any("Alpha" in c[0] for c in second.calls)


def test_chunk_voice_override(tmp_path, monkeypatch):
    real = convert_mod.split_into_chunks

    def fake_split(text, max_chars=350):
        chunks = real(text, max_chars)
        if "Bravo" in text:
            chunks[0] = Chunk(chunks[0].text, chunks[0].pause_after_ms, voice="bm_george")
        return chunks

    monkeypatch.setattr(convert_mod, "split_into_chunks", fake_split)
    eng = FakeEngine()
    convert_book(_book(tmp_path), ConvertOptions(), eng)
    bravo = [v for t, v, _ in eng.calls if "Bravo" in t]
    others = [v for t, v, _ in eng.calls if "Bravo" not in t]
    assert bravo == ["bm_george"]
    assert set(others) == {"af_heart"}


def test_lexicon_applied(tmp_path):
    p = tmp_path / "Z.txt"
    p.write_text("Chapter 1\n\nZed walked home. Then Zed slept.\n", encoding="utf-8")
    (tmp_path / "Z.pronunciations.txt").write_text("Zed = Zedd\n", encoding="utf-8")
    eng = FakeEngine()
    convert_book(p, ConvertOptions(), eng)
    spoken = " ".join(t for t, _, _ in eng.calls)
    assert "Zedd" in spoken
    assert "Zed " not in spoken.replace("Zedd", "")


def test_safe_filename():
    s = safe_filename('A/B: "C"?')
    assert not any(ch in s for ch in '/:"?')
    assert s.strip() == s and s


def test_odd_title_makes_valid_file_and_keeps_tag(tmp_path, monkeypatch):
    from audiobook.book import Book, Chapter

    monkeypatch.setattr(convert_mod, "load_book",
                        lambda p: Book("Who/What?", "A: B", [Chapter("One", "Hello there.")]))
    p = tmp_path / "x.txt"
    p.write_text("x", encoding="utf-8")
    out = convert_book(p, ConvertOptions(), FakeEngine())
    assert out.exists() and out.parent == tmp_path
    assert _chapters(out)["format"]["tags"]["title"] == "Who/What?"


def test_progress_reported(tmp_path):
    seen = []
    convert_book(_book(tmp_path), ConvertOptions(), FakeEngine(), on_progress=seen.append)
    assert {p.chapter_index for p in seen} >= {0, 1, 2}
    assert all(p.chapter_count == 3 for p in seen)
    assert seen[-1].fraction == 1.0


def test_out_dir_option(tmp_path):
    out_dir = tmp_path / "out"
    out = convert_book(_book(tmp_path), ConvertOptions(out_dir=out_dir), FakeEngine())
    assert out.parent == out_dir
