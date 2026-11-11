"""Find chapter headings in plain text, or fall back to even-sized parts."""

import math
import re

from ..book import Chapter
from ..clean import normalize_text
from ..errors import AudiobookError

_UNITS = "one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen"
_TENS = "twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety"
_NUMBER = rf"(?:\d{{1,3}}|[ivxlcdm]{{1,8}}|(?:{_TENS})(?:[\s-](?:{_UNITS}))?|{_UNITS})"

HEADING_RE = re.compile(
    rf"^(?:(?:chapter|part|book)\s+{_NUMBER}\b(?:\s*[:.\-–—]\s*\S.*|\s+[A-Z“\"'].*)?"
    r"|prologue|epilogue|interlude|afterword)\s*[:.]?\s*$",
    re.IGNORECASE,
)
_BARE_NUMBER_RE = re.compile(rf"^{_NUMBER}\.?$", re.IGNORECASE)
_MAX_HEADING_LEN = 80
PREAMBLE_MIN_WORDS = 200


def _is_heading(lines: list[str], i: int) -> bool:
    line = lines[i].strip()
    if not line or len(line) > _MAX_HEADING_LEN:
        return False
    blank_before = i == 0 or not lines[i - 1].strip()
    if not blank_before:
        return False
    if HEADING_RE.match(line):
        return True
    # A bare "IV", "12." or "Seven" alone between blank lines is a heading; a bare "12" is
    # more likely a page number, so plain digits need a trailing period.
    blank_after = i + 1 >= len(lines) or not lines[i + 1].strip()
    if not blank_after or not _BARE_NUMBER_RE.match(line):
        return False
    return not line.isdigit()


def split_by_headings(text: str) -> list[Chapter]:
    """Chapters at heading lines. Returns [] when no headings are found."""
    lines = text.replace("\r\n", "\n").split("\n")
    marks = [i for i in range(len(lines)) if _is_heading(lines, i)]
    if not marks:
        return []
    chapters = []
    preamble = normalize_text("\n".join(lines[: marks[0]]))
    if len(preamble.split()) >= PREAMBLE_MIN_WORDS:
        chapters.append(Chapter("Opening", preamble))
    for n, start in enumerate(marks):
        end = marks[n + 1] if n + 1 < len(marks) else len(lines)
        chapters.append(Chapter(lines[start].strip(), normalize_text("\n".join(lines[start + 1 : end]))))
    return chapters


def split_evenly(text: str, target_words: int = 5000) -> list[Chapter]:
    paragraphs = [p for p in normalize_text(text).split("\n\n") if p]
    total = sum(len(p.split()) for p in paragraphs)
    parts = max(1, math.ceil(total / target_words))
    per_part = total / parts
    chapters, current, count = [], [], 0
    for p in paragraphs:
        current.append(p)
        count += len(p.split())
        if count >= per_part * (len(chapters) + 1) and len(chapters) < parts - 1:
            chapters.append(Chapter(f"Part {len(chapters) + 1}", "\n\n".join(current)))
            current = []
    if current:
        chapters.append(Chapter(f"Part {len(chapters) + 1}", "\n\n".join(current)))
    return chapters


def finalize_chapters(chapters: list[Chapter]) -> list[Chapter]:
    kept = [Chapter(c.title.strip(), c.text.strip()) for c in chapters if c.text.strip()]
    if not kept:
        raise AudiobookError("No readable text was found in this book.")
    return kept
