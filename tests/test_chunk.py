import re

from audiobook.chunk import PARAGRAPH_PAUSE_MS, SENTENCE_PAUSE_MS, split_into_chunks


def _squash(s: str) -> str:
    return re.sub(r"\s+", "", s)


def test_pause_constants():
    assert SENTENCE_PAUSE_MS == 150
    assert PARAGRAPH_PAUSE_MS == 600


def test_paragraph_end_gets_long_pause():
    text = "One is here. Two is here.\n\nThree is here. Four is here."
    chunks = split_into_chunks(text, max_chars=15)
    assert [c.pause_after_ms for c in chunks] == [150, 600, 150, 600]
    assert chunks[0].text == "One is here."


def test_groups_short_sentences_up_to_limit():
    text = " ".join(["Short one."] * 50)
    chunks = split_into_chunks(text, max_chars=60)
    assert len(chunks) > 1
    assert all(len(c.text) <= 60 for c in chunks)
    assert _squash("".join(c.text for c in chunks)) == _squash(text)


def test_long_sentence_splits_at_commas():
    text = ", ".join(["apples and pears"] * 70) + "."
    assert len(text) > 1200
    chunks = split_into_chunks(text)
    assert all(len(c.text) <= 350 for c in chunks)
    assert all(c.text.endswith((",", ".")) for c in chunks)
    assert _squash("".join(c.text for c in chunks)) == _squash(text)


def test_long_run_without_commas_splits_at_spaces():
    text = " ".join(["word"] * 300)
    chunks = split_into_chunks(text)
    assert len(chunks) > 1
    assert all(len(c.text) <= 350 for c in chunks)
    assert _squash("".join(c.text for c in chunks)) == _squash(text)


def test_abbreviation_does_not_end_sentence():
    chunks = split_into_chunks("Mr. Smith arrived. Dr. Jones left.", max_chars=20)
    assert [c.text for c in chunks] == ["Mr. Smith arrived.", "Dr. Jones left."]


def test_voice_defaults_to_none():
    assert split_into_chunks("Hi.")[0].voice is None
