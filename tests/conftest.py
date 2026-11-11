import os

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


class FakeEngine:
    """Stand-in for KokoroEngine: a 440 Hz tone, 0.01 s per character."""

    sample_rate = 24000

    def __init__(self):
        self.calls: list[tuple[str, str, float]] = []

    def synthesize(self, text: str, voice: str, speed: float) -> np.ndarray:
        self.calls.append((text, voice, speed))
        n = max(1, int(self.sample_rate * 0.01 * len(text)))
        t = np.arange(n) / self.sample_rate
        return (0.2 * np.sin(2 * np.pi * 440 * t)).astype(np.float32)


@pytest.fixture
def fake_engine():
    return FakeEngine()


# ---------- book fixture builders ----------
import zipfile
from pathlib import Path

def _png_1px() -> bytes:
    import struct
    import zlib

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(b"\x00\xff\x00\x00")) + chunk(b"IEND", b""))


PNG_1PX = _png_1px()

_XHTML = (
    '<?xml version="1.0" encoding="utf-8"?>\n'
    '<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops">'
    "<head><title>{title}</title></head><body>{body}</body></html>"
)


def make_epub(path: Path, *, encryption_algorithm: str | None = None) -> Path:
    """Hand-built EPUB3: cover page, copyright page, nav, 3 chapters, cover image."""
    story = " ".join(["The wind moved over the hills."] * 20)
    docs = {
        "cover.xhtml": ("Cover", '<img src="cover.png" alt="cover"/>'),
        "copyright.xhtml": ("Copyright", "<p>Copyright 2020. All rights reserved.</p>"),
        "ch1.xhtml": ("One", f"<h1>The Beginning</h1><p>{story}</p><p>A note<sup><a href='#n1'>3</a></sup> here.</p>"
                             "<aside epub:type='footnote' id='n1'><p>Footnote text secret.</p></aside>"),
        "ch2.xhtml": ("Two", f"<h1>The Middle</h1><p>{story}</p>"),
        "ch3.xhtml": ("Three", f"<h2>The End</h2><p>{story}</p>"),
    }
    toc = [("ch1.xhtml", "The Beginning"), ("ch2.xhtml", "The Middle"), ("ch3.xhtml", "The End")]
    nav = ("Contents", '<nav epub:type="toc"><ol>' + "".join(
        f'<li><a href="{h}">{t}</a></li>' for h, t in toc) + "</ol></nav>")
    manifest = "".join(
        f'<item id="{n.split(".")[0]}" href="{n}" media-type="application/xhtml+xml"/>' for n in docs
    )
    spine = "".join(f'<itemref idref="{n.split(".")[0]}"/>' for n in docs)
    opf = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="id">'
        '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
        '<dc:identifier id="id">urn:uuid:1</dc:identifier><dc:title>The Test Novel</dc:title>'
        '<dc:creator>Ada Writer</dc:creator><dc:language>en</dc:language>'
        '<meta name="cover" content="coverimg"/></metadata>'
        f'<manifest><item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>'
        f'<item id="coverimg" href="cover.png" media-type="image/png" properties="cover-image"/>{manifest}</manifest>'
        f"<spine>{spine}</spine></package>"
    )
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        z.writestr("META-INF/container.xml",
                   '<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
                   '<rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>'
                   "</rootfiles></container>")
        if encryption_algorithm:
            z.writestr("META-INF/encryption.xml",
                       '<?xml version="1.0"?><encryption xmlns="urn:oasis:names:tc:opendocument:xmlns:container" '
                       'xmlns:enc="http://www.w3.org/2001/04/xmlenc#"><enc:EncryptedData>'
                       f'<enc:EncryptionMethod Algorithm="{encryption_algorithm}"/>'
                       '<enc:CipherData><enc:CipherReference URI="OEBPS/ch1.xhtml"/></enc:CipherData>'
                       "</enc:EncryptedData></encryption>")
        z.writestr("OEBPS/content.opf", opf)
        z.writestr("OEBPS/nav.xhtml", _XHTML.format(title=nav[0], body=nav[1]))
        z.writestr("OEBPS/cover.png", PNG_1PX)
        for name, (title, body) in docs.items():
            z.writestr(f"OEBPS/{name}", _XHTML.format(title=title, body=body))
    return path


def make_pdf(path: Path, *, outline: bool = False, image_only: bool = False) -> Path:
    """6-page PDF: running header 'THE BOOK', page-number footers, Chapter 1 on p1, Chapter 2 on p4."""
    import pymupdf

    doc = pymupdf.open()
    story = "The river ran past the old mill and on toward the sea, where gulls were wheeling. "
    for i in range(6):
        page = doc.new_page()
        if image_only:
            page.insert_image(pymupdf.Rect(50, 50, 500, 700), stream=PNG_1PX)
            continue
        page.insert_text((72, 40), "THE BOOK", fontsize=9)
        y = 90
        if i in (0, 3):
            page.insert_text((72, y), f"Chapter {1 if i == 0 else 2}", fontsize=16)
            y += 40
        lines = (story * 6).split(". ")
        for j, line in enumerate(lines):
            if not line.strip():
                continue
            text = line.strip() + "."
            if i == 1 and j == 0:
                text = "a remark-"
                page.insert_text((72, y), text, fontsize=11)
                y += 16
                text = "able thing happened."
            page.insert_text((72, y), text, fontsize=11)
            y += 16
        page.insert_text((300, 800), str(i + 1), fontsize=9)
    if outline:
        doc.set_toc([[1, "Opening", 1], [1, "Middle", 3], [1, "Close", 5]])
    doc.save(path)
    return path


def make_gutenberg_style_epub(path: Path) -> Path:
    """One content file holding every chapter (split by anchors), nested NCX, PG header/footer docs."""
    story = " ".join(["Scrooge walked home through the fog and the dark."] * 40)
    content = (
        '<div><h1 id="t1">A CHRISTMAS TALE</h1><h3 id="t2">CHARLES WRITER</h3></div>'
        '<div id="pref"><h2>PREFACE</h2><p>I have endeavoured in this little book to raise a ghost of an idea.</p></div>'
        '<div id="toc"><h2>CONTENTS</h2><p>Stave One ... 1</p><p>Stave Two ... 9</p></div>'
        f'<div id="s1"><h2>STAVE ONE.</h2><h3 id="s1t">MARLEY’S GHOST.</h3><p>{story}</p>'
        '<div id="ill1"><p>[Illustration: Marley’s Ghost]</p></div></div>'
        f'<div id="s2"><h2>STAVE TWO.</h2><h3 id="s2t">THE FIRST SPIRIT.</h3><p>{story}</p></div>'
    )
    header = "<p>The Project Gutenberg eBook of A Christmas Tale. This ebook is for the use of anyone.</p><p>*** START OF THE PROJECT GUTENBERG EBOOK A CHRISTMAS TALE ***</p>"
    footer = "<p>*** END OF THE PROJECT GUTENBERG EBOOK A CHRISTMAS TALE ***</p><h2 id='lic'>THE FULL PROJECT GUTENBERG LICENSE</h2><p>Redistribution is subject to the license terms.</p>"
    docs = {"pg-header": ("h.xhtml", header), "item1": ("c.xhtml", content), "pg-footer": ("f.xhtml", footer)}

    def point(i, label, src, children=()):
        kids = "".join(children)
        return f'<navPoint id="n{i}"><navLabel><text>{label}</text></navLabel><content src="{src}"/>{kids}</navPoint>'

    ncx = (
        '<?xml version="1.0"?><ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1"><navMap>'
        + point(0, "A Christmas Tale", "h.xhtml", [
            point(1, "There are several editions of this ebook in the Project Gutenberg collection.", "h.xhtml"),
            point(2, "A CHRISTMAS TALE", "c.xhtml#t1"),
            point(3, "CHARLES WRITER", "c.xhtml#t2", [point(4, "PREFACE", "c.xhtml#pref")]),
            point(5, "CONTENTS", "c.xhtml#toc"),
            point(6, "STAVE ONE.", "c.xhtml#s1", [point(7, "MARLEY’S GHOST.", "c.xhtml#s1t"),
                                                 point(8, "Marley’s Ghost", "c.xhtml#ill1")]),
            point(9, "STAVE TWO.", "c.xhtml#s2", [point(10, "THE FIRST SPIRIT.", "c.xhtml#s2t")]),
            point(11, "THE FULL PROJECT GUTENBERG LICENSE", "f.xhtml#lic"),
        ])
        + "</navMap></ncx>"
    )
    manifest = "".join(f'<item id="{i}" href="{n}" media-type="application/xhtml+xml"/>' for i, (n, _) in docs.items())
    spine = "".join(f'<itemref idref="{i}"/>' for i in docs)
    opf = (
        '<?xml version="1.0" encoding="utf-8"?><package xmlns="http://www.idpf.org/2007/opf" version="2.0" unique-identifier="id">'
        '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:identifier id="id">x</dc:identifier>'
        '<dc:title>A Christmas Tale</dc:title><dc:creator>Charles Writer</dc:creator></metadata>'
        f'<manifest><item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>{manifest}</manifest>'
        f'<spine toc="ncx">{spine}</spine></package>'
    )
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        z.writestr("META-INF/container.xml",
                   '<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
                   '<rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>'
                   "</rootfiles></container>")
        z.writestr("OEBPS/content.opf", opf)
        z.writestr("OEBPS/toc.ncx", ncx)
        for _, (name, body) in docs.items():
            z.writestr(f"OEBPS/{name}", _XHTML.format(title=name, body=body))
    return path
