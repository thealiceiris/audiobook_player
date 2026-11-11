"""Split paragraphs into sentence-sized pieces for the TTS model."""

import re
from dataclasses import dataclass

SENTENCE_PAUSE_MS = 150
PARAGRAPH_PAUSE_MS = 600

_ABBREVIATIONS = {"mr", "mrs", "ms", "dr", "st", "jr", "sr", "vs", "etc", "prof", "capt", "col", "gen", "lt", "rev", "mt"}
_SENTENCE_END = re.compile(r"[.!?…]['\"”’)]*\s+(?=[A-Z\"“‘(])")


@dataclass
class Chunk:
    text: str
    pause_after_ms: int
    voice: str | None = None  # None = narrator. Hook for per-character voices (phase 2).


def _sentences(paragraph: str) -> list[str]:
    out, start = [], 0
    for m in _SENTENCE_END.finditer(paragraph):
        candidate = paragraph[start:m.start() + 1]
        last_word = re.findall(r"(\w+)\W*$", candidate)
        if last_word and last_word[0].lower() in _ABBREVIATIONS and candidate.rstrip().endswith("."):
            continue
        out.append(paragraph[start:m.end()].strip())
        start = m.end()
    tail = paragraph[start:].strip()
    if tail:
        out.append(tail)
    return out


def _split_long(sentence: str, max_chars: int) -> list[str]:
    if len(sentence) <= max_chars:
        return [sentence]
    for sep in (r"(?<=[,;:—])\s+", r"\s+"):
        parts = re.split(sep, sentence)
        if len(parts) > 1:
            return _pack(parts, max_chars, lambda p: _split_long(p, max_chars) if len(p) > max_chars else [p])
    # one enormous token: hard cut
    return [sentence[i:i + max_chars] for i in range(0, len(sentence), max_chars)]


def _pack(parts: list[str], max_chars: int, expand=lambda p: [p]) -> list[str]:
    out: list[str] = []
    cur = ""
    for part in parts:
        for piece in expand(part):
            if cur and len(cur) + 1 + len(piece) <= max_chars:
                cur = f"{cur} {piece}"
            else:
                if cur:
                    out.append(cur)
                cur = piece
    if cur:
        out.append(cur)
    return out


def split_into_chunks(text: str, max_chars: int = 350) -> list[Chunk]:
    chunks: list[Chunk] = []
    for paragraph in (p.strip() for p in text.split("\n\n")):
        if not paragraph:
            continue
        pieces = []
        for s in _sentences(paragraph):
            pieces.extend(_split_long(s, max_chars))
        packed = _pack(pieces, max_chars)
        for i, piece in enumerate(packed):
            last = i == len(packed) - 1
            chunks.append(Chunk(piece, PARAGRAPH_PAUSE_MS if last else SENTENCE_PAUSE_MS))
    return chunks
