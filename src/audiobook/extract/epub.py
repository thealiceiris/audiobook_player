"""EPUB → Book: spine order, TOC titles, front/back matter skipped, DRM detected."""

import posixpath
import re
import warnings
import zipfile
from pathlib import Path
from urllib.parse import unquote

from bs4 import BeautifulSoup, XMLParsedAsHTMLWarning

from ..book import Book, Chapter
from ..clean import normalize_text
from ..errors import AudiobookError, DrmError
from .chapters import finalize_chapters


FONT_OBFUSCATION = {"http://www.idpf.org/2008/embedding", "http://ns.adobe.com/pdf/enc#RC"}
SKIP_WORDS = re.compile(
    r"\b(cover|title\s*page|titlepage|copyright|contents|toc|nav|acknowledg\w*|also\s+by|"
    r"about\s+the\s+author|index|colophon)\b",
    re.IGNORECASE,
)
SKIP_EPUB_TYPES = {"cover", "titlepage", "copyright-page", "toc", "acknowledgments", "index", "colophon"}
MERGE_UNDER_WORDS = 1500
_BLOCKS = ["p", "div", "h1", "h2", "h3", "h4", "h5", "h6", "li", "blockquote", "section", "tr"]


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


def _toc_titles(z: zipfile.ZipFile, opf_dir: str, manifest: dict, spine_tag) -> dict[str, str]:
    """Map document path → TOC title (first entry pointing at each document wins)."""
    titles: dict[str, str] = {}

    def add(base_dir: str, href: str, title: str) -> None:
        path = posixpath.normpath(posixpath.join(base_dir, unquote(href.split("#")[0])))
        if title and path not in titles:
            titles[path] = " ".join(title.split())

    nav = next((i for i in manifest.values() if "nav" in i["properties"]), None)
    if nav:
        soup = _html(z.read(nav["path"]))
        toc = soup.find("nav", attrs={"epub:type": "toc"}) or soup.find("nav")
        if toc:
            for a in toc.find_all("a", href=True):
                add(posixpath.dirname(nav["path"]), a["href"], a.get_text())
    ncx_id = spine_tag.get("toc") if spine_tag else None
    if not titles and ncx_id and ncx_id in manifest:
        ncx_path = manifest[ncx_id]["path"]
        for point in _xml(z.read(ncx_path)).find_all("navPoint"):
            label, content = point.find("text"), point.find("content")
            if label and content:
                add(posixpath.dirname(ncx_path), content.get("src", ""), label.get_text())
    return titles


def _epub_types(soup: BeautifulSoup) -> set[str]:
    types: set[str] = set()
    for tag in [soup.body, *soup.find_all("section", limit=2)]:
        if tag is not None:
            types.update((tag.get("epub:type") or "").split())
    return types


def _doc_text(soup: BeautifulSoup) -> tuple[str, str | None]:
    """Return (spoken text, first heading text) with the first h1–h3 removed."""
    for tag in soup.find_all(["script", "style", "img", "svg", "figure"]):
        tag.decompose()
    for tag in soup.find_all(attrs={"epub:type": re.compile(r"footnote|endnote|rearnote|noteref")}):
        tag.decompose()
    for sup in soup.find_all("sup"):
        if sup.find("a") or sup.get_text(strip=True).isdigit():
            sup.decompose()
    heading = soup.find(["h1", "h2", "h3"])
    heading_text = " ".join(heading.get_text(" ").split()) if heading else None
    if heading:
        heading.decompose()
    body = soup.body or soup
    for br in body.find_all("br"):
        br.replace_with("\n")
    for tag in body.find_all(_BLOCKS):
        tag.insert_after("\n\n")
    return normalize_text(body.get_text()), heading_text or None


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
        toc = _toc_titles(z, opf_dir, manifest, spine_tag)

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

        chapters: list[Chapter] = []
        for ref in spine_tag.find_all("itemref") if spine_tag else []:
            item = manifest.get(ref.get("idref"))
            if not item or "nav" in item["properties"] or "html" not in item["type"]:
                continue
            doc_path = item["path"]
            toc_title = toc.get(doc_path)
            name = posixpath.splitext(posixpath.basename(doc_path))[0].replace("_", " ").replace("-", " ")
            soup = _html(z.read(doc_path))
            if _epub_types(soup) & SKIP_EPUB_TYPES:
                continue
            if SKIP_WORDS.search(toc_title or "") or (not toc_title and SKIP_WORDS.search(name)):
                continue
            text, heading = _doc_text(soup)
            if not text:
                continue
            if not toc_title and chapters and len(text.split()) < MERGE_UNDER_WORDS:
                chapters[-1].text += "\n\n" + text
                continue
            chapters.append(Chapter(toc_title or heading or f"Section {len(chapters) + 1}", text))

    return Book(title, author, finalize_chapters(chapters), cover, cover_mime)
