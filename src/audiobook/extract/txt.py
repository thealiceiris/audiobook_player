import re
from pathlib import Path

from ..book import Book
from .chapters import finalize_chapters, split_by_headings, split_evenly

_START = re.compile(r"^\*\*\*\s*START OF.*$", re.IGNORECASE | re.MULTILINE)
_END = re.compile(r"^\*\*\*\s*END OF.*$", re.IGNORECASE | re.MULTILINE)


def _read(path: Path) -> str:
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "cp1252"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1")


def strip_gutenberg(text: str) -> str:
    start, end = _START.search(text), _END.search(text)
    if start:
        text = text[start.end():] if not end else text[start.end(): end.start()]
    return text


def load_txt(path: Path) -> Book:
    text = strip_gutenberg(_read(path))
    chapters = split_by_headings(text) or split_evenly(text)
    return Book(title=path.stem, author="Unknown", chapters=finalize_chapters(chapters))
