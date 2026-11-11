import re

import pytest

from audiobook.errors import ScannedPdfError
from audiobook.extract import load_book
from conftest import make_pdf


def test_headings_split_and_headers_footers_removed(tmp_path):
    book = load_book(make_pdf(tmp_path / "p.pdf"))
    assert [c.title for c in book.chapters] == ["Chapter 1", "Chapter 2"]
    for c in book.chapters:
        assert "THE BOOK" not in c.text
        assert not re.search(r"(^|\n)\s*\d+\s*($|\n)", c.text)
    assert "river ran past" in book.chapters[0].text


def test_outline_used_for_chapters(tmp_path):
    book = load_book(make_pdf(tmp_path / "p.pdf", outline=True))
    assert [c.title for c in book.chapters] == ["Opening", "Middle", "Close"]


def test_metadata_fallbacks(tmp_path):
    book = load_book(make_pdf(tmp_path / "Some Story.pdf"))
    assert book.title == "Some Story"
    assert book.author == "Unknown"
    assert book.cover is None


def test_scanned_pdf_rejected(tmp_path):
    with pytest.raises(ScannedPdfError):
        load_book(make_pdf(tmp_path / "s.pdf", image_only=True))


def test_hyphenated_line_break_rejoined(tmp_path):
    text = load_book(make_pdf(tmp_path / "p.pdf")).chapters[0].text
    assert "remarkable thing" in text


def test_repeated_chapter_running_header_keeps_first(tmp_path):
    import pymupdf

    doc = pymupdf.open()
    line = "The fox ran over the frozen field toward the trees at dawn."
    for i in range(6):
        page = doc.new_page()
        ch = 1 if i < 3 else 2
        page.insert_text((72, 40), f"Chapter {ch}", fontsize=9)  # running header naming the chapter
        for j in range(20):
            page.insert_text((72, 90 + 16 * j), line, fontsize=11)
    doc.save(tmp_path / "r.pdf")
    book = load_book(tmp_path / "r.pdf")
    assert [c.title for c in book.chapters] == ["Chapter 1", "Chapter 2"]
    assert all("Chapter" not in c.text for c in book.chapters)
