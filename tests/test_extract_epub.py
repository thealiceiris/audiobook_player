import pytest

from audiobook.errors import DrmError
from audiobook.extract import load_book
from conftest import PNG_1PX, make_epub


def test_chapters_follow_toc_and_skip_front_matter(tmp_path):
    book = load_book(make_epub(tmp_path / "b.epub"))
    assert [c.title for c in book.chapters] == ["The Beginning", "The Middle", "The End"]
    text = " ".join(c.text for c in book.chapters)
    assert "Copyright" not in text and "All rights reserved" not in text
    assert "The wind moved" in text


def test_heading_not_in_body(tmp_path):
    book = load_book(make_epub(tmp_path / "b.epub"))
    assert "The Beginning" not in book.chapters[0].text


def test_metadata_and_cover(tmp_path):
    book = load_book(make_epub(tmp_path / "b.epub"))
    assert book.title == "The Test Novel"
    assert book.author == "Ada Writer"
    assert book.cover == PNG_1PX
    assert book.cover_mime == "image/png"


def test_footnotes_removed(tmp_path):
    text = load_book(make_epub(tmp_path / "b.epub")).chapters[0].text
    assert "Footnote text secret" not in text
    assert "A note here." in text


def test_drm_detected(tmp_path):
    p = make_epub(tmp_path / "d.epub", encryption_algorithm="http://www.w3.org/2001/04/xmlenc#aes128-cbc")
    with pytest.raises(DrmError):
        load_book(p)


def test_font_obfuscation_is_not_drm(tmp_path):
    p = make_epub(tmp_path / "f.epub", encryption_algorithm="http://www.idpf.org/2008/embedding")
    assert len(load_book(p).chapters) == 3


def test_gutenberg_style_chapters_split_by_anchor(tmp_path):
    from conftest import make_gutenberg_style_epub

    book = load_book(make_gutenberg_style_epub(tmp_path / "g.epub"))
    assert [c.title for c in book.chapters] == ["Preface", "Stave One. Marley’s Ghost.", "Stave Two. The First Spirit."]
    text = " ".join(c.text for c in book.chapters)
    assert "Gutenberg" not in text and "license" not in text.lower()
    assert "Stave One ... 1" not in text  # contents page skipped
    assert "A CHRISTMAS TALE" not in text and "CHARLES WRITER" not in text  # title-page scraps dropped
    assert book.chapters[1].text.startswith("Scrooge walked home")  # heading lines not repeated in body
    assert "Scrooge walked home" not in book.chapters[0].text
