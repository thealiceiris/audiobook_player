from audiobook.clean import normalize_text


def test_rejoins_hyphenated_line_break():
    assert normalize_text("an exam-\nple of it") == "an example of it"


def test_keeps_real_hyphens():
    assert normalize_text("a well-known fact") == "a well-known fact"


def test_strips_bracket_footnote_markers():
    assert normalize_text("the end.[12] Next") == "the end. Next"


def test_strips_superscript_footnote_markers():
    assert normalize_text("a word¹² here") == "a word here"


def test_keeps_smart_quotes_dashes_and_ellipsis():
    s = "“Wait—what…” she said... ‘no.’"
    assert normalize_text(s) == s


def test_collapses_spaces_and_blank_lines():
    assert normalize_text("a   b\n\n\n\nc") == "a b\n\nc"


def test_joins_single_line_breaks_within_paragraph():
    assert normalize_text("one\ntwo\n\nthree") == "one two\n\nthree"


def test_removes_number_only_lines():
    assert normalize_text("before\n\n  147  \n\nafter") == "before\n\nafter"
