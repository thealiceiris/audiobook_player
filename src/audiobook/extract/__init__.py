from pathlib import Path

from ..book import Book
from ..errors import UnsupportedFormatError

SUPPORTED = (".epub", ".pdf", ".txt")


def load_book(path: Path) -> Book:
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix == ".txt":
        from .txt import load_txt

        return load_txt(path)
    if suffix == ".epub":
        from .epub import load_epub

        return load_epub(path)
    if suffix == ".pdf":
        from .pdf import load_pdf

        return load_pdf(path)
    raise UnsupportedFormatError(
        f"“{path.name}” isn't a supported book file. Use an EPUB, PDF or plain text (.txt) file."
    )
