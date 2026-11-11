"""PDF (with a text layer) → Book: running headers/footers removed, chapters from outline or headings."""

import re
from collections import Counter
from pathlib import Path

import pymupdf

from ..book import Book, Chapter
from ..clean import normalize_text
from ..errors import AudiobookError, ScannedPdfError
from .chapters import HEADING_RE, PREAMBLE_MIN_WORDS, finalize_chapters, split_by_headings, split_evenly

MIN_CHARS_PER_PAGE = 50
REPEAT_SHARE = 0.3
EDGE_LINES = 2


def _page_blocks(page) -> list[list[str]]:
    blocks = []
    for b in page.get_text("blocks", sort=True):
        if b[6] != 0:  # image block
            continue
        lines = [ln.strip() for ln in b[4].split("\n") if ln.strip()]
        if lines:
            blocks.append(lines)
    return blocks


def _key(line: str) -> str:
    """Lines compared across pages. Page numbers are wildcarded, except in chapter-like
    headings, where the number is what tells "Chapter 1" from "Chapter 2"."""
    line = " ".join(line.lower().split())
    return line if HEADING_RE.match(line) else re.sub(r"\d+", "#", line)


def _clean_pages(pages: list[list[list[str]]]) -> list[str]:
    """Drop repeated header/footer lines and bare page numbers; return text per page."""
    edge_counts: Counter[str] = Counter()
    for blocks in pages:
        flat = [ln for b in blocks for ln in b]
        edge_counts.update({_key(ln) for ln in flat[:EDGE_LINES] + flat[-EDGE_LINES:]})
    threshold = max(2, REPEAT_SHARE * len(pages))
    repeated = {k for k, n in edge_counts.items() if n >= threshold}

    out = []
    seen_headings: set[str] = set()
    for blocks in pages:
        flat_len = sum(len(b) for b in blocks)
        idx, kept_blocks = 0, []
        for b in blocks:
            kept = []
            for ln in b:
                at_edge = idx < EDGE_LINES or idx >= flat_len - EDGE_LINES
                idx += 1
                if re.fullmatch(r"[\d\s\-–—|]+", ln):
                    continue
                if at_edge and _key(ln) in repeated:
                    # a repeated chapter-name running header still marks where the chapter starts
                    if not HEADING_RE.match(ln) or _key(ln) in seen_headings:
                        continue
                if HEADING_RE.match(ln):  # headings get their own paragraph
                    seen_headings.add(_key(ln))
                    if kept:
                        kept_blocks.append("\n".join(kept))
                        kept = []
                    kept_blocks.append(ln)
                    continue
                kept.append(ln)
            if kept:
                kept_blocks.append("\n".join(kept))
        out.append("\n\n".join(kept_blocks))
    return out


def _join(pages: list[str]) -> str:
    text = "\n\n".join(p for p in pages if p)
    # word hyphenated across a line, block or page break
    return re.sub(r"(?<=[a-z])-\s*\n\s*(?=[a-z])", "", text)


def _by_outline(doc, page_texts: list[str]) -> list[Chapter] | None:
    top = [(title.strip(), page - 1) for level, title, page in doc.get_toc() if level == 1 and page >= 1]
    if len(top) < 2:
        return None
    chapters = []
    preamble = normalize_text(_join(page_texts[: top[0][1]]))
    if len(preamble.split()) >= PREAMBLE_MIN_WORDS:
        chapters.append(Chapter("Opening", preamble))
    for i, (title, start) in enumerate(top):
        end = top[i + 1][1] if i + 1 < len(top) else len(page_texts)
        chapters.append(Chapter(title, normalize_text(_join(page_texts[start:max(end, start + 1)]))))
    return chapters


def load_pdf(path: Path) -> Book:
    try:
        doc = pymupdf.open(path)
    except Exception as e:
        raise AudiobookError(f"“{Path(path).name}” couldn't be opened as a PDF.") from e
    with doc:
        if doc.needs_pass:
            raise AudiobookError("This PDF is password-protected, so its text can't be read.")
        pages = [_page_blocks(p) for p in doc]
        total_chars = sum(len(ln) for blocks in pages for b in blocks for ln in b)
        if not pages or total_chars / len(pages) < MIN_CHARS_PER_PAGE:
            raise ScannedPdfError("This PDF is made of scanned images with no text layer, so it can't be read aloud.")
        page_texts = _clean_pages(pages)
        chapters = _by_outline(doc, page_texts)
        if chapters is None:
            full = _join(page_texts)
            chapters = split_by_headings(full)
            if len(chapters) < 2:
                chapters = split_evenly(full)
        meta = doc.metadata or {}
    title = (meta.get("title") or "").strip() or Path(path).stem
    author = (meta.get("author") or "").strip() or "Unknown"
    return Book(title, author, finalize_chapters(chapters))
