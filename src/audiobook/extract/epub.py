"""EPUB → Book.

Chapters come from the table of contents (nav or NCX), split at the anchors entries point to,
so books that keep many chapters in one file (e.g. Project Gutenberg) still get real chapters.
Front/back matter, Project Gutenberg boilerplate and title-page scraps are not read aloud.
"""

import posixpath
import re
import string
import warnings
import zipfile
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote

from bs4 import BeautifulSoup, NavigableString, XMLParsedAsHTMLWarning

from ..book import Book, Chapter
from ..clean import normalize_text
from ..errors import AudiobookError, DrmError
from .chapters import _NUMBER, finalize_chapters

FONT_OBFUSCATION = {"http://www.idpf.org/2008/embedding", "http://ns.adobe.com/pdf/enc#RC"}
SKIP_WORDS = re.compile(
    r"\b(cover|title\s*page|titlepage|copyright|contents|toc|nav|acknowledg\w*|also\s+by|"
    r"about\s+the\s+author|index|colophon|illustrations|project\s+gutenberg|license)\b",
    re.IGNORECASE,
)
SKIP_EPUB_TYPES = {"cover", "titlepage", "copyright-page", "toc", "acknowledgments", "index", "colophon"}
MERGE_UNDER_WORDS = 1500
STORY_MIN_WORDS = 300      # first section this long marks the start of the story
SCRAP_MAX_WORDS = 10       # shorter sections before the story are title-page scraps
_BLOCKS = ["p", "div", "h1", "h2", "h3", "h4", "h5", "h6", "li", "blockquote", "section", "tr"]
_NUMBERED_TITLE = re.compile(rf"^(?:\w+\s+)?{_NUMBER}\.?$", re.IGNORECASE)
_PG_START = re.compile(r"\*\*\*\s*START OF (?:THE|THIS) PROJECT GUTENBERG[^*]*\*\*\*", re.IGNORECASE)
_PG_END = re.compile(r"\*\*\*\s*END OF (?:THE|THIS) PROJECT GUTENBERG[^*]*\*\*\*", re.IGNORECASE)
_ILLUSTRATION = re.compile(r"^\[(?:Illustration|Image)[^\]]*\]$", re.IGNORECASE)
_MARK = "\x00{}\x00"
_MARK_RE = re.compile(r"\x00(\d+)\x00")


@dataclass
class _Entry:
    depth: int
    title: str
    path: str
    fragment: str | None


@dataclass
class _Section:
    title: str | None
    depth: int | None
    text: str


def _xml(data: bytes) -> BeautifulSoup:
    return BeautifulSoup(data, "xml")


def _html(data: bytes) -> BeautifulSoup:
    """XHTML parsed leniently (real-world EPUB markup is often not well-formed XML)."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", XMLParsedAsHTMLWarning)
        return BeautifulSoup(data, "lxml")


def _check_drm(z: zipfile.ZipFile) -> None:
    if "META-INF/encryption.xml" not in z.namelist():
        return
    enc = _xml(z.read("META-INF/encryption.xml"))
    algorithms = {m.get("Algorithm") for m in enc.find_all("EncryptionMethod")}
    if algorithms - FONT_OBFUSCATION:
        raise DrmError("This EPUB is copy-protected (DRM), so its text can't be read.")


def _entry(depth: int, base_dir: str, href: str, title: str) -> _Entry | None:
    title = " ".join(title.split())
    if not title or not href:
        return None
    file, _, frag = href.partition("#")
    path = posixpath.normpath(posixpath.join(base_dir, unquote(file)))
    return _Entry(depth, title, path, unquote(frag) or None)


def _toc_entries(z: zipfile.ZipFile, manifest: dict, spine_tag) -> list[_Entry]:
    """Flattened table of contents in reading order, with nesting depth (1 = top level)."""
    entries: list[_Entry] = []
    nav = next((i for i in manifest.values() if "nav" in i["properties"]), None)
    if nav:
        soup = _html(z.read(nav["path"]))
        toc = soup.find("nav", attrs={"epub:type": "toc"}) or soup.find("nav")
        if toc:
            base = posixpath.dirname(nav["path"])
            for a in toc.find_all("a", href=True):
                depth = len(a.find_parents("ol")) or 1
                if e := _entry(depth, base, a["href"], a.get_text()):
                    entries.append(e)
    ncx_id = spine_tag.get("toc") if spine_tag else None
    if not entries and ncx_id and ncx_id in manifest:
        ncx_path = manifest[ncx_id]["path"]
        base = posixpath.dirname(ncx_path)
        for point in _xml(z.read(ncx_path)).find_all("navPoint"):
            label, content = point.find("text"), point.find("content", recursive=False)
            if label and content:
                depth = len(point.find_parents("navPoint")) + 1
                if e := _entry(depth, base, content.get("src", ""), label.get_text()):
                    entries.append(e)
    return entries


def _chapter_depth(entries: list[_Entry]) -> int:
    """Skip down past a single root entry (usually the book title) to the chapter level."""
    depth = 1
    while True:
        level = [e for e in entries if e.depth == depth]
        deeper = [e for e in entries if e.depth > depth]
        if len(level) == 1 and deeper:
            depth += 1
        else:
            return depth


def _epub_types(soup: BeautifulSoup) -> set[str]:
    types: set[str] = set()
    for tag in [soup.body, *soup.find_all("section", limit=2)]:
        if tag is not None:
            types.update((tag.get("epub:type") or "").split())
    return types


def _doc_sections(soup: BeautifulSoup, entries: list[_Entry]) -> list[_Section]:
    """Split one document at the anchors its TOC entries point to."""
    for tag in soup.find_all(["script", "style", "img", "svg"]):
        tag.decompose()
    for tag in soup.find_all(attrs={"epub:type": re.compile(r"footnote|endnote|rearnote|noteref")}):
        tag.decompose()
    for sup in soup.find_all("sup"):
        if sup.find("a") or sup.get_text(strip=True).isdigit():
            sup.decompose()
    body = soup.body or soup
    first_heading = body.find(["h1", "h2", "h3"])
    first_heading = " ".join(first_heading.get_text(" ").split()) if first_heading else None

    starts_at_top = []
    for n, e in enumerate(entries):
        target = body.find(id=e.fragment) if e.fragment else None
        if target is not None:
            target.insert_before(NavigableString(_MARK.format(n)))
        elif not e.fragment or not starts_at_top:
            starts_at_top.append(n)
    for br in body.find_all("br"):
        br.replace_with("\n")
    for tag in body.find_all(_BLOCKS):
        tag.insert_after("\n\n")
    raw = body.get_text()
    if starts_at_top:
        raw = _MARK.format(starts_at_top[0]) + raw

    parts = _MARK_RE.split(raw)
    sections = []
    if parts[0].strip():
        sections.append(_Section(None, None, parts[0]))
    for i in range(1, len(parts), 2):
        e = entries[int(parts[i])]
        sections.append(_Section(e.title, e.depth, parts[i + 1]))
    if not entries and first_heading and sections:
        sections[0].title = first_heading
    return sections


def _cut_gutenberg(sections: list[_Section]) -> list[_Section]:
    """Keep only text between the Project Gutenberg START and END markers, if present."""
    start = next((i for i, s in enumerate(sections) if _PG_START.search(s.text)), None)
    if start is not None:
        sections = sections[start:]
        sections[0].text = _PG_START.split(sections[0].text, maxsplit=1)[1]
    end = next((i for i, s in enumerate(sections) if _PG_END.search(s.text)), None)
    if end is not None:
        sections = sections[: end + 1]
        sections[-1].text = _PG_END.split(sections[-1].text, maxsplit=1)[0]
    return sections


def _clean_section_text(text: str, title: str) -> str:
    paragraphs = [p for p in normalize_text(text).split("\n\n") if not _ILLUSTRATION.match(p)]
    squash = lambda s: re.sub(r"[\W_]+", "", s.casefold())  # noqa: E731
    title_key = squash(title)
    while paragraphs and len(paragraphs[0]) <= 100 and squash(paragraphs[0]) and squash(paragraphs[0]) in title_key:
        paragraphs.pop(0)
    return "\n\n".join(paragraphs)


def _nice_title(title: str) -> str:
    """ALL-CAPS titles read better (and are not spelled out) in normal case."""
    if title.isupper():
        return string.capwords(title.lower())
    return title


def _assemble(sections: list[_Section], chapter_depth: int) -> list[Chapter]:
    chapters: list[dict] = []  # {title, text, numbered, has_body}
    for s in sections:
        if s.title and SKIP_WORDS.search(s.title):
            continue
        body_words = len(_clean_section_text(s.text, s.title or "").split())
        last = chapters[-1] if chapters else None
        if s.title is None:
            if last and body_words < MERGE_UNDER_WORDS:
                last["text"] += "\n\n" + s.text
                last["has_body"] = last["has_body"] or body_words > 0
            else:
                chapters.append({"title": f"Section {len(chapters) + 1}", "text": s.text,
                                 "numbered": False, "has_body": body_words > 0})
            continue
        is_child = s.depth is not None and s.depth > chapter_depth
        if is_child and last and (last["has_body"] or last["numbered"]):
            if last["numbered"] and not last["has_body"] and not last.get("subtitled"):
                last["title"] = f"{last['title']} {s.title}"
                last["subtitled"] = True
            last["text"] += "\n\n" + s.text
            last["has_body"] = last["has_body"] or body_words > 0
            continue
        chapters.append({"title": s.title, "text": s.text,
                         "numbered": bool(_NUMBERED_TITLE.match(s.title.strip())), "has_body": body_words > 0})

    out = []
    for c in chapters:
        title = _nice_title(c["title"])
        text = _clean_section_text(c["text"], c["title"])
        if text:
            out.append(Chapter(title, text))
    first_story = next((i for i, c in enumerate(out) if len(c.text.split()) >= STORY_MIN_WORDS), 0)
    return [c for i, c in enumerate(out) if i >= first_story or len(c.text.split()) >= SCRAP_MAX_WORDS]


def load_epub(path: Path) -> Book:
    try:
        z = zipfile.ZipFile(path)
    except zipfile.BadZipFile as e:
        raise AudiobookError(f"“{Path(path).name}” isn't a valid EPUB file.") from e
    with z:
        _check_drm(z)
        container = _xml(z.read("META-INF/container.xml"))
        opf_path = container.find("rootfile")["full-path"]
        opf_dir = posixpath.dirname(opf_path)
        opf = _xml(z.read(opf_path))

        manifest = {}
        for item in opf.find_all("item"):
            manifest[item["id"]] = {
                "path": posixpath.normpath(posixpath.join(opf_dir, unquote(item["href"]))),
                "type": item.get("media-type", ""),
                "properties": (item.get("properties") or "").split(),
            }
        spine_tag = opf.find("spine")
        entries = _toc_entries(z, manifest, spine_tag)
        chapter_depth = _chapter_depth(entries)

        title_tag, creator_tag = opf.find("title"), opf.find("creator")
        title = title_tag.get_text(strip=True) if title_tag else Path(path).stem
        author = creator_tag.get_text(strip=True) if creator_tag else "Unknown"

        cover_item = next((i for i in manifest.values() if "cover-image" in i["properties"]), None)
        if not cover_item:
            meta = opf.find("meta", attrs={"name": "cover"})
            cover_item = manifest.get(meta.get("content")) if meta else None
        cover = cover_mime = None
        if cover_item and cover_item["type"].startswith("image/") and cover_item["path"] in z.namelist():
            cover, cover_mime = z.read(cover_item["path"]), cover_item["type"]

        sections: list[_Section] = []
        for ref in spine_tag.find_all("itemref") if spine_tag else []:
            item = manifest.get(ref.get("idref"))
            if not item or "nav" in item["properties"] or "html" not in item["type"]:
                continue
            doc_path = item["path"]
            doc_entries = [e for e in entries if e.path == doc_path]
            soup = _html(z.read(doc_path))
            if _epub_types(soup) & SKIP_EPUB_TYPES:
                continue
            name = posixpath.splitext(posixpath.basename(doc_path))[0].replace("_", " ").replace("-", " ")
            if not doc_entries and SKIP_WORDS.search(name):
                continue
            sections.extend(_doc_sections(soup, doc_entries))

    chapters = _assemble(_cut_gutenberg(sections), chapter_depth)
    return Book(title, author, finalize_chapters(chapters), cover, cover_mime)
