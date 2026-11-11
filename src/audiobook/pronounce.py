"""User-editable pronunciation fixes: `word = how to say it` (or `word = /ipa/`)."""

import re
from pathlib import Path

GLOBAL_LEXICON_PATH = Path.home() / ".config/audiobook/pronunciations.txt"

EXAMPLE_LEXICON = """\
# Pronunciation fixes, one per line:   word = how to say it
# Respell it the way it sounds:        Hermione = her-MY-oh-nee
# Or give IPA between slashes:         Nguyen = /wˈɪn/
# Lines starting with # are ignored. Matching ignores upper/lower case.
"""


def book_lexicon_path(book_path: Path) -> Path:
    return book_path.with_name(book_path.stem + ".pronunciations.txt")


def load_lexicon(paths: list[Path]) -> dict[str, str]:
    lexicon: dict[str, str] = {}
    for path in paths:
        if not path or not Path(path).is_file():
            continue
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = (part.strip() for part in line.split("=", 1))
            if key and value:
                lexicon[key] = value
    return lexicon


def apply_lexicon(text: str, lexicon: dict[str, str]) -> str:
    if not lexicon:
        return text
    by_lower = {k.lower(): v for k, v in lexicon.items()}
    keys = sorted(lexicon, key=len, reverse=True)
    pattern = re.compile(r"(?<!\w)(" + "|".join(re.escape(k) for k in keys) + r")(?!\w)", re.IGNORECASE)

    def replace(m: re.Match) -> str:
        value = by_lower[m.group(1).lower()]
        if len(value) > 2 and value.startswith("/") and value.endswith("/"):
            return f"[{m.group(1)}]({value})"
        return value

    return pattern.sub(replace, text)
