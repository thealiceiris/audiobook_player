"""Normalize extracted book text into clean paragraphs separated by a blank line."""

import re

_SUPERSCRIPTS = "⁰¹²³⁴⁵⁶⁷⁸⁹"


def normalize_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace(" ", " ").replace("­", "")
    # word broken across a line end: "exam-\nple" -> "example"
    text = re.sub(r"(?<=[a-z])-\n[ \t]*(?=[a-z])", "", text)
    # footnote markers
    text = re.sub(r"\[\d{1,3}\]", "", text)
    text = re.sub(f"[{_SUPERSCRIPTS}]+", "", text)
    paragraphs = []
    for block in re.split(r"\n[ \t]*\n", text):
        lines = [ln.strip() for ln in block.split("\n")]
        lines = [ln for ln in lines if ln and not re.fullmatch(r"\d{1,4}", ln)]
        para = re.sub(r"[ \t]+", " ", " ".join(lines)).strip()
        para = re.sub(r" +([.,;:!?])", r"\1", para)
        if para:
            paragraphs.append(para)
    return "\n\n".join(paragraphs)
