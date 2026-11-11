from pathlib import Path

import pytest

from audiobook.book import Chapter
from audiobook.errors import AudiobookError, UnsupportedFormatError
from audiobook.extract import load_book
from audiobook.extract.chapters import finalize_chapters, split_by_headings, split_evenly


def _para(n_words: int, word: str = "lorem") -> str:
    return " ".join([word] * n_words) + "."


def test_txt_headings_become_chapters(tmp_path: Path):
    body = _para(50)
    p = tmp_path / "My Novel.txt"
    p.write_text(
        f"Chapter 1\n\n{body}\n\nChapter 2: Rain\n\n{body}\n\nCHAPTER THREE\n\n{body}\n", encoding="utf-8"
    )
    book = load_book(p)
    assert book.title == "My Novel"
    assert book.author == "Unknown"
    assert [c.title for c in book.chapters] == ["Chapter 1", "Chapter 2: Rain", "CHAPTER THREE"]
    assert all("Chapter" not in c.text and "CHAPTER" not in c.text for c in book.chapters)


def test_heading_variants():
    body = _para(30)
    text = "\n\n".join(
        f"{h}\n\n{body}" for h in ["Prologue", "Chapter XII: The Storm", "Part Two", "Chapter twenty-one", "Epilogue"]
    )
    titles = [c.title for c in split_by_headings(text)]
    assert titles == ["Prologue", "Chapter XII: The Storm", "Part Two", "Chapter twenty-one", "Epilogue"]


def test_heading_word_inside_sentence_is_not_a_heading():
    text = f"Chapter 1\n\nShe read chapter 2 of the book quietly.\n\n{_para(20)}"
    assert len(split_by_headings(text)) == 1


def test_short_preamble_dropped_long_preamble_kept():
    short = f"Title Page\n\nby Someone\n\nChapter 1\n\n{_para(30)}"
    assert [c.title for c in split_by_headings(short)] == ["Chapter 1"]
    long = f"{_para(250)}\n\nChapter 1\n\n{_para(30)}"
    assert [c.title for c in split_by_headings(long)] == ["Opening", "Chapter 1"]


def test_gutenberg_boilerplate_removed(tmp_path: Path):
    p = tmp_path / "g.txt"
    p.write_text(
        "The Project Gutenberg eBook of X\nlicense blah\n"
        "*** START OF THE PROJECT GUTENBERG EBOOK X ***\n\n"
        f"Chapter 1\n\n{_para(40, 'story')}\n\n"
        "*** END OF THE PROJECT GUTENBERG EBOOK X ***\nMore license text\n",
        encoding="utf-8",
    )
    book = load_book(p)
    text = " ".join(c.text for c in book.chapters)
    assert "Gutenberg" not in text and "license" not in text
    assert "story" in text


def test_no_headings_splits_evenly(tmp_path: Path):
    paras = "\n\n".join(_para(100) for _ in range(120))  # 12,000 words
    p = tmp_path / "plain.txt"
    p.write_text(paras, encoding="utf-8")
    chapters = load_book(p).chapters
    assert [c.title for c in chapters] == ["Part 1", "Part 2", "Part 3"]
    for c in chapters:
        assert 3000 <= len(c.text.split()) <= 7000


def test_split_evenly_breaks_on_paragraphs():
    text = "\n\n".join(_para(100) for _ in range(120))
    for c in split_evenly(text):
        assert c.text.endswith(".")


def test_finalize_drops_empty_chapters():
    out = finalize_chapters([Chapter("A", "  \n "), Chapter("B", "text")])
    assert [c.title for c in out] == ["B"]


def test_finalize_all_empty_raises():
    with pytest.raises(AudiobookError):
        finalize_chapters([Chapter("A", ""), Chapter("B", " ")])


def test_unsupported_suffix():
    with pytest.raises(UnsupportedFormatError) as e:
        load_book(Path("x.docx"))
    assert "EPUB" in str(e.value)


def test_cp1252_file(tmp_path: Path):
    p = tmp_path / "c.txt"
    p.write_bytes(f"Chapter 1\n\nCaf\xe9 {_para(20)}".encode("cp1252"))
    assert "Café" in load_book(p).chapters[0].text


def test_bare_numbered_headings():
    body = _para(30)
    text = f"I.\n\n{body}\n\nII.\n\n{body}\n\n12\n\n{body}"
    assert [c.title for c in split_by_headings(text)] == ["I.", "II."]
