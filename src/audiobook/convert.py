"""Book file → chaptered .m4b. Resumable: finished chapters are cached in a work folder."""

import hashlib
import json
import re
import shutil
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .chunk import split_into_chunks
from .errors import AudiobookError
from .extract import load_book
from .m4b import assemble_m4b, encode_chapter
from .pronounce import GLOBAL_LEXICON_PATH, apply_lexicon, book_lexicon_path, load_lexicon
from .tts import DEFAULT_VOICE, TTSEngine

TITLE_PAUSE_MS = 1500


class Cancelled(AudiobookError):
    pass


@dataclass
class ConvertOptions:
    voice: str = DEFAULT_VOICE
    speed: float = 1.0
    out_dir: Path | None = None
    pronunciations: Path | None = None


@dataclass
class Progress:
    chapter_index: int
    chapter_count: int
    chapter_title: str
    fraction: float
    eta_seconds: float | None
    message: str


def safe_filename(s: str) -> str:
    s = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', "-", s)
    s = re.sub(r"\s+", " ", s).strip(" .-")
    return s[:100].strip() or "Untitled"


def _silence(ms: int, sample_rate: int) -> np.ndarray:
    return np.zeros(int(sample_rate * ms / 1000), dtype=np.float32)


def render_preview(text: str, voice: str, speed: float, engine: TTSEngine, lexicon: dict[str, str]) -> np.ndarray:
    parts = []
    for chunk in split_into_chunks(apply_lexicon(text, lexicon)):
        parts.append(engine.synthesize(chunk.text, chunk.voice or voice, speed))
        parts.append(_silence(chunk.pause_after_ms, engine.sample_rate))
    return np.concatenate(parts) if parts else np.zeros(0, dtype=np.float32)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _prepare_work_dir(work: Path, manifest: dict) -> None:
    manifest_path = work / "manifest.json"
    if work.exists():
        try:
            current = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            current = None
        if current != manifest:
            shutil.rmtree(work)
    work.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, sort_keys=True), encoding="utf-8")


def convert_book(
    path: Path,
    options: ConvertOptions,
    engine: TTSEngine,
    on_progress: Callable[[Progress], None] = lambda p: None,
    should_cancel: Callable[[], bool] = lambda: False,
) -> Path:
    path = Path(path)
    if not path.is_file():
        raise AudiobookError(f"Couldn't find the file “{path}”.")
    book = load_book(path)
    out_dir = Path(options.out_dir) if options.out_dir else path.parent
    out_dir.mkdir(parents=True, exist_ok=True)

    lexicon = load_lexicon([GLOBAL_LEXICON_PATH, book_lexicon_path(path), options.pronunciations])
    manifest = {
        "book_sha256": _sha256_file(path),
        "voice": options.voice,
        "speed": options.speed,
        "lexicon_sha256": hashlib.sha256(json.dumps(lexicon, sort_keys=True).encode()).hexdigest(),
    }
    work = out_dir / f".{safe_filename(path.stem)}.work"
    _prepare_work_dir(work, manifest)

    plan = [(apply_lexicon(ch.title, lexicon), split_into_chunks(apply_lexicon(ch.text, lexicon)))
            for ch in book.chapters]
    sizes = [len(t) + sum(len(c.text) for c in chunks) for t, chunks in plan]
    total = max(1, sum(sizes))
    count = len(plan)
    done_chars = 0
    spoken_chars = 0
    started = time.monotonic()

    def report(i: int, message: str) -> None:
        elapsed = time.monotonic() - started
        eta = (total - done_chars) / (spoken_chars / elapsed) if spoken_chars and elapsed > 0 else None
        on_progress(Progress(i, count, book.chapters[i].title, done_chars / total, eta, message))

    files = []
    for i, (title, chunks) in enumerate(plan):
        f = work / f"ch{i:03d}.m4a"
        files.append(f)
        if f.exists():
            done_chars += sizes[i]
            report(i, f"Chapter {i + 1} of {count} already done")
            continue
        report(i, f"Chapter {i + 1} of {count}")
        if should_cancel():
            raise Cancelled("Stopped. Run the conversion again to pick up where it left off.")
        parts = [engine.synthesize(title, options.voice, options.speed), _silence(TITLE_PAUSE_MS, engine.sample_rate)]
        done_chars += len(title)
        spoken_chars += len(title)
        for chunk in chunks:
            if should_cancel():
                raise Cancelled("Stopped. Run the conversion again to pick up where it left off.")
            parts.append(engine.synthesize(chunk.text, chunk.voice or options.voice, options.speed))
            parts.append(_silence(chunk.pause_after_ms, engine.sample_rate))
            done_chars += len(chunk.text)
            spoken_chars += len(chunk.text)
            report(i, f"Chapter {i + 1} of {count}")
        encode_chapter(np.concatenate(parts), engine.sample_rate, f)

    on_progress(Progress(count - 1, count, book.chapters[-1].title, 1.0, 0.0, "Putting the audiobook together"))
    out = assemble_m4b(
        files, [c.title for c in book.chapters],
        out_dir / f"{safe_filename(book.title)} - {safe_filename(book.author)}.m4b",
        title=book.title, author=book.author, cover=book.cover, cover_mime=book.cover_mime,
    )
    shutil.rmtree(work, ignore_errors=True)
    on_progress(Progress(count - 1, count, book.chapters[-1].title, 1.0, 0.0, "Done"))
    return out
