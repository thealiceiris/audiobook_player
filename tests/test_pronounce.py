from pathlib import Path

from audiobook.pronounce import apply_lexicon, book_lexicon_path, load_lexicon


def test_whole_word_case_insensitive_keeps_possessive():
    lex = {"Hermione": "her-MY-oh-nee"}
    assert apply_lexicon("Hermione's wand", lex) == "her-MY-oh-nee's wand"
    assert apply_lexicon("HERMIONE ran", lex) == "her-MY-oh-nee ran"
    assert apply_lexicon("Hermiones", lex) == "Hermiones"


def test_ipa_entry_uses_kokoro_inline_syntax():
    assert apply_lexicon("Nguyen said", {"Nguyen": "/wˈɪn/"}) == "[Nguyen](/wˈɪn/) said"


def test_multi_word_key():
    assert apply_lexicon("Mrs. Weasley smiled", {"Mrs. Weasley": "Missus Weasley"}) == "Missus Weasley smiled"


def test_longer_keys_first():
    lex = {"York": "Yark", "New York": "Noo Yawk"}
    assert apply_lexicon("New York and York", lex) == "Noo Yawk and Yark"


def test_empty_lexicon_is_noop():
    assert apply_lexicon("anything", {}) == "anything"


def test_load_ignores_comments_and_later_file_wins(tmp_path: Path):
    a = tmp_path / "a.txt"
    b = tmp_path / "b.txt"
    a.write_text("# comment\n\nHermione = her-MY-oh-nee\nZed=Zedd\n", encoding="utf-8")
    b.write_text("Zed = Zee\n", encoding="utf-8")
    lex = load_lexicon([a, tmp_path / "missing.txt", b])
    assert lex == {"Hermione": "her-MY-oh-nee", "Zed": "Zee"}


def test_book_lexicon_path():
    assert book_lexicon_path(Path("/x/My Book.epub")) == Path("/x/My Book.pronunciations.txt")
