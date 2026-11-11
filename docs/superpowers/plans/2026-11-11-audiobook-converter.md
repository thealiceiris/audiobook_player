# Audiobook Converter Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Mac tool that turns an EPUB, PDF, or TXT novel into a single chaptered `.m4b` audiobook using the local Kokoro TTS model. It can be started from a CLI or a drag-and-drop window.

**Architecture:** This is a Python package (`audiobook`) built as a linear pipeline: extract → clean → apply pronunciations → chunk → synthesize → encode each chapter → assemble the M4B. Each chapter's audio is cached in a work folder so an interrupted run can resume. The CLI and the PySide6 window are thin layers over one `convert_book()` function. The TTS model sits behind a small `TTSEngine` protocol so tests use a fake engine.

**Tech Stack:** Python 3.12 (via `uv`), `kokoro` (Kokoro-82M; MLX runtime only if the Task 1 benchmark justifies it), `numpy`, `soundfile`, `ebooklib`, `beautifulsoup4` + `lxml`, `pymupdf`, `PySide6`, `pytest`, `pytest-qt`. ffmpeg/ffprobe (Homebrew, already installed), `espeak-ng` (Homebrew, used by Kokoro to pronounce unknown words).

**Spec:** `docs/superpowers/specs/2026-11-11-audiobook-converter-design.md`

## Global Constraints

- Everything runs locally. No network calls except the one-time model weight download.
- Python pinned to 3.12 with `uv` (`.python-version`). System Python 3.15 is not used.
- Input: `.epub`, `.pdf` (text layer), `.txt`. Output: one `<Title> - <Author>.m4b` per book, with chapter markers, title/author tags, and the cover if available.
- Audio: Kokoro sample rate 24000 Hz, mono. AAC 64 kbps.
- Default voice `af_heart`, speed `1.0`, English (`lang_code="a"`).
- Scanned PDFs and DRM EPUBs fail with a clear message. They never produce silent or garbage output.
- Never read aloud: page numbers, running headers/footers, footnote markers, TOC, copyright/front-matter pages.
- **Sirin gate:** after Task 2, the owner must confirm that Sirin shows chapters in the test M4B before Task 3 starts. If it doesn't, stop and re-plan the output as one MP3 per chapter.

## Review Focus

1. **Book with no detectable chapters** (plain TXT, PDF without an outline or headings). Expected: split into `Part 1..N` of about 5,000 words each, with breaks on paragraph boundaries. The test lives in Task 5.
2. **Re-running after changing the voice, speed, or pronunciation list.** Expected: cached chapters are discarded rather than mixed with old audio. The test lives in Task 8.
3. **A sentence longer than the chunk limit with no punctuation** (e.g. a long list). Expected: split at commas, then at spaces. It must never be truncated or crash the model. The test lives in Task 3.
4. **Title/author with characters that are illegal in filenames** (`/`, `:`, `?`, quotes). Expected: the output filename is sanitized while the tags keep the original text. The test lives in Task 8.
5. **A chapter that is empty after cleanup** (image-only pages, a lone "Part One" divider). Expected: no 0-second chapter and no crash. Empty chapters are dropped. The test lives in Task 5 (shared `finalize_chapters`).

---

## File Structure

```
pyproject.toml, .python-version, .gitignore, README.md
Audiobook Converter.command          # double-click launcher for the window
src/audiobook/
  book.py          # Book, Chapter dataclasses
  errors.py        # AudiobookError, UnsupportedFormatError, ScannedPdfError, DrmError
  tts.py           # TTSEngine protocol, KokoroEngine, VOICES
  m4b.py           # encode_chapter(), assemble_m4b()
  clean.py         # normalize_text()
  chunk.py         # Chunk, split_into_chunks()
  pronounce.py     # load_lexicon(), apply_lexicon()
  extract/
    __init__.py    # load_book(path) dispatch
    chapters.py    # HEADING_RE, split_by_headings(), finalize_chapters()
    txt.py, epub.py, pdf.py
  convert.py       # ConvertOptions, Progress, convert_book(), render_preview()
  cli.py           # `audiobook convert|voices|preview|sirin-test`
  gui.py           # PySide6 window
tests/
  conftest.py      # FakeEngine, fixture builders (epub/pdf/txt made in tmp_path)
  test_*.py        # one per module
scripts/benchmark_tts.py
```

---

### Task 1: Project scaffold and TTS engine

**Files:**
- Create: `pyproject.toml`, `.python-version` (`3.12`), `.gitignore`, `src/audiobook/__init__.py`, `src/audiobook/book.py`, `src/audiobook/errors.py`, `src/audiobook/tts.py`, `tests/conftest.py`, `tests/test_tts.py`, `scripts/benchmark_tts.py`

**Interfaces:**
- Produces:
  - `@dataclass Chapter: title: str; text: str`
  - `@dataclass Book: title: str; author: str; chapters: list[Chapter]; cover: bytes | None = None; cover_mime: str | None = None`
  - `class AudiobookError(Exception)` and subclasses `UnsupportedFormatError`, `ScannedPdfError`, `DrmError`. Every message is a full sentence a non-programmer can act on.
  - `class TTSEngine(Protocol): sample_rate: int; def synthesize(self, text: str, voice: str, speed: float) -> np.ndarray` (float32 mono)
  - `VOICES: dict[str, str]` maps a voice id to a friendly label (US/UK English Kokoro voices, e.g. `"af_heart": "Heart (US, female)"`, `"bm_george": "George (UK, male)"`)
  - `class KokoroEngine(TTSEngine)`: lazy-loads the model on first `synthesize`, `sample_rate = 24000`
  - `tests/conftest.py::FakeEngine`: `sample_rate = 24000`. It returns a 440 Hz tone lasting `0.01 s × len(text)` and records each call in `self.calls: list[tuple[str, str, float]]`

- [ ] **Step 1:** `git init`. Create a `uv` project with a src layout and the dependencies listed above. Run `brew install espeak-ng`. `.gitignore` covers `.venv`, `__pycache__`, `*.m4b`, `.*.work/`.
- [ ] **Step 2: Write the failing test.** `test_kokoro_synthesizes_audio` (mark `@pytest.mark.slow`) calls `KokoroEngine().synthesize("Hello there.", "af_heart", 1.0)` and asserts it returns a float32 1-D array of length > 24000×0.3 and that the array is not all zeros. Also write `test_voices_contains_default`, asserting `"af_heart" in VOICES`.
- [ ] **Step 3:** Run `uv run pytest tests/test_tts.py -v`. Expected: FAIL with an ImportError.
- [ ] **Step 4:** Implement `book.py`, `errors.py`, and `tts.py`. `KokoroEngine` uses `kokoro.KPipeline(lang_code="a")` and concatenates the audio segments the generator yields.
- [ ] **Step 5:** Run `uv run pytest tests/test_tts.py -v`. Expected: PASS. The first run downloads the weights.
- [ ] **Step 6:** Write `scripts/benchmark_tts.py`. It synthesizes about 2,000 words and prints the real-time factor. Run it. If the factor shows a 90k-word novel would take more than 30 min, try `mlx-audio`'s Kokoro and switch `KokoroEngine` to whichever is faster. Record the numbers in the commit message.
- [ ] **Step 7:** Commit: `feat: scaffold project and Kokoro TTS engine`

### Task 2: M4B encoding and the Sirin test file

**Files:**
- Create: `src/audiobook/m4b.py`, `tests/test_m4b.py`, and a minimal `src/audiobook/cli.py` with only the `sirin-test` command (Task 9 extends it)

**Interfaces:**
- Consumes: `TTSEngine`, `Book`
- Produces:
  - `encode_chapter(audio: np.ndarray, sample_rate: int, out_path: Path) -> float`: writes AAC 64 kbps mono `.m4a` atomically (write to `out_path.with_suffix(".tmp.m4a")`, then rename). Returns the duration in seconds.
  - `assemble_m4b(chapter_files: list[Path], titles: list[str], out_path: Path, *, title: str, author: str, cover: bytes | None, cover_mime: str | None) -> Path`: concatenates with ffmpeg's concat demuxer using `-c copy`. It writes an FFMETADATA file with one `[CHAPTER]` per input (`TIMEBASE=1/1000`, start and end taken from cumulative `ffprobe` durations), sets the `title`/`artist`/`album`/`genre=Audiobook` tags, and attaches the cover as `attached_pic` when present. The output extension is `.m4b`.
  - `ffprobe_duration(path: Path) -> float`

- [ ] **Step 1: Write failing tests.** `test_assemble_has_chapters` encodes three 1-second tones and assembles them with titles `["One","Two","Three"]`. It runs `ffprobe -show_chapters -of json` and asserts 3 chapters whose `tags.title` values match, with chapter 2 starting at about 1.0 s (±0.1). `test_assemble_sets_tags` asserts that format tags `title`/`artist` match. `test_assemble_with_cover` passes a 1×1 PNG and asserts the output has a video stream with `disposition.attached_pic == 1`.
- [ ] **Step 2:** Run them. Expected: FAIL.
- [ ] **Step 3:** Implement `m4b.py`.
- [ ] **Step 4:** Run the tests. Expected: PASS.
- [ ] **Step 5:** Add the CLI command `audiobook sirin-test [--out DIR]`. It uses `KokoroEngine` to speak three short chapters ("This is chapter one/two/three of the Sirin test. …", about 40 s each) and writes `Sirin Test - Audiobook Converter.m4b`. Run it.
- [ ] **Step 6:** Commit: `feat: M4B assembly with chapter markers and Sirin test file`
- [ ] **Step 7: GATE.** Give the owner the file path. Ask them to load the file into Sirin and confirm the chapter list shows One/Two/Three and that skipping between chapters works. **Do not start Task 3 until they confirm.** If it fails, stop and re-plan the output as one MP3 per chapter.

### Task 3: Text cleanup and chunking

**Files:**
- Create: `src/audiobook/clean.py`, `src/audiobook/chunk.py`, `tests/test_clean.py`, `tests/test_chunk.py`

**Interfaces:**
- Produces:
  - `normalize_text(text: str) -> str`. Paragraphs are separated by exactly `"\n\n"`, with single line breaks inside a paragraph joined by a space.
  - `@dataclass Chunk: text: str; pause_after_ms: int; voice: str | None = None` (`None` = narrator. v1 never sets it, but the renderer must honour it. This is the hook for phase-2 character voices.)
  - `split_into_chunks(text: str, max_chars: int = 350) -> list[Chunk]`
  - Constants: `SENTENCE_PAUSE_MS = 150`, `PARAGRAPH_PAUSE_MS = 600`

- [ ] **Step 1: Write failing tests** (`test_clean.py`):
  - `"exam-\nple"` → `"example"`. Hyphenated words at line ends are rejoined, but `"well-known"` is unchanged.
  - Footnote markers are stripped: `"the end.[12] Next"` → `"the end. Next"`, `"word¹²"` → `"word"`.
  - Smart quotes and dashes are kept, and `"…"`/`"..."` stay as an ellipsis. Runs of spaces collapse to one, and three or more newlines collapse to `"\n\n"`.
  - Lines that are only a number (`"\n\n  147  \n\n"`) are removed.
- [ ] **Step 2: Write failing tests** (`test_chunk.py`):
  - Two paragraphs of two short sentences each produce chunks whose last chunk per paragraph has `pause_after_ms == 600`, while the others have `150`.
  - Short sentences in the same paragraph are grouped up to `max_chars`. No chunk exceeds `max_chars`.
  - **Review Focus #3:** a 1,200-char sentence with commas and no period splits into chunks of ≤ 350 chars at commas. A 1,200-char run with no commas splits at spaces. `"".join` of the chunk texts with whitespace removed equals the input with whitespace removed, so nothing is lost.
  - Abbreviations do not end sentences: `"Mr. Smith arrived."` is a single sentence.
- [ ] **Step 3:** Run both. Expected: FAIL.
- [ ] **Step 4:** Implement both. Sentence splitting uses a regex on `[.!?…]["'”’)]*\s+(?=[A-Z"“‘(])` with a small abbreviation list (Mr, Mrs, Ms, Dr, St, Jr, Sr, vs, etc).
- [ ] **Step 5:** Run both. Expected: PASS.
- [ ] **Step 6:** Commit: `feat: text normalization and chunking`

### Task 4: Pronunciation list

**Files:**
- Create: `src/audiobook/pronounce.py`, `tests/test_pronounce.py`

**Interfaces:**
- Produces:
  - `GLOBAL_LEXICON_PATH = Path.home() / ".config/audiobook/pronunciations.txt"`
  - `load_lexicon(paths: list[Path]) -> dict[str, str]`. Missing files are skipped. Later files override earlier ones.
  - `apply_lexicon(text: str, lexicon: dict[str, str]) -> str`
  - `book_lexicon_path(book_path: Path) -> Path` returns `book_path.with_name(book_path.stem + ".pronunciations.txt")`

**File format:** one entry per line as `word = how to say it`. Lines starting with `#` and blank lines are ignored. Whitespace around `=` is trimmed. If the replacement is wrapped in slashes (`/hɜːmˈaɪəni/`), it is treated as IPA and emitted as Kokoro's inline syntax `[word](/ipa/)`. Otherwise it is plain respelling.

- [ ] **Step 1: Write failing tests:**
  - `Hermione = her-MY-oh-nee`: `"Hermione's wand"` → `"her-MY-oh-nee's wand"` (whole-word, case-insensitive match, possessive kept). `"Hermiones"` is not touched.
  - IPA entry `Nguyen = /wˈɪn/`: `"Nguyen"` → `"[Nguyen](/wˈɪn/)"`.
  - Multi-word key `Mrs. Weasley = Missus Weasley` works.
  - Comments and blank lines are ignored. The second file overrides the first for the same key. A missing path raises nothing.
  - Longer keys are applied before shorter ones (`"New York"` before `"York"`).
- [ ] **Step 2:** Run the tests. Expected: FAIL.
- [ ] **Step 3:** Implement. Build one regex alternation sorted by key length descending, with `(?<!\w)` and `(?!\w)` boundaries, and `re.IGNORECASE`.
- [ ] **Step 4:** Run the tests. Expected: PASS.
- [ ] **Step 5:** Commit: `feat: pronunciation list`

### Task 5: Chapter detection and TXT extraction

**Files:**
- Create: `src/audiobook/extract/__init__.py`, `src/audiobook/extract/chapters.py`, `src/audiobook/extract/txt.py`, `tests/test_extract_txt.py`

**Interfaces:**
- Consumes: `Book`, `Chapter`, `normalize_text`, `UnsupportedFormatError`
- Produces:
  - `HEADING_RE`: matches whole lines such as `Chapter 1`, `CHAPTER ONE`, `Chapter XII: The Storm`, `Prologue`, `Epilogue`, `Part Two`, `Interlude`, and `1.` / `I.` / `12` (a bare number on its own line only when surrounded by blank lines). It is case-insensitive and covers number words one–ninety-nine.
  - `split_by_headings(text: str) -> list[Chapter]`. Text before the first heading becomes a chapter titled `"Opening"` only if it has ≥ 200 words. Otherwise it's dropped (usually title page junk).
  - `split_evenly(text: str, target_words: int = 5000) -> list[Chapter]`: titles `Part 1..N`, with breaks only at `"\n\n"`
  - `finalize_chapters(chapters: list[Chapter]) -> list[Chapter]`: drops chapters whose text is empty after stripping. If none remain, it raises `AudiobookError("No readable text was found in this book.")`
  - `load_txt(path: Path) -> Book`: title from the file stem, author `"Unknown"`, encoding tried as utf-8 → utf-8-sig → cp1252
  - `load_book(path: Path) -> Book`: dispatches by suffix (case-insensitive). Any other suffix raises `UnsupportedFormatError` naming the supported types.

- [ ] **Step 1: Write failing tests:**
  - A TXT with `Chapter 1`, `Chapter 2: Rain`, and `CHAPTER THREE` headings yields 3 chapters with those titles (stripped). The bodies don't contain the heading line.
  - Gutenberg-style header/footer: text between `*** START OF` and `*** END OF` markers is used, and the markers and license are removed.
  - **Review Focus #1:** 12,000 words with no headings → `split_evenly` produces 3 chapters `Part 1`–`Part 3`, each 3,000–7,000 words.
  - **Review Focus #5:** `finalize_chapters([Chapter("A","  "), Chapter("B","text")])` → only B. All empty → `AudiobookError`.
  - `load_book(Path("x.docx"))` → `UnsupportedFormatError`. A cp1252-encoded file with `é` loads correctly.
- [ ] **Step 2:** Run the tests. Expected: FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run the tests. Expected: PASS.
- [ ] **Step 5:** Commit: `feat: chapter detection and TXT loading`

### Task 6: EPUB extraction

**Files:**
- Create: `src/audiobook/extract/epub.py`, `tests/test_extract_epub.py`. Add EPUB fixture builders to `tests/conftest.py` (built with `ebooklib` in `tmp_path`).

**Interfaces:**
- Consumes: `finalize_chapters`, `normalize_text`, `DrmError`
- Produces: `load_epub(path: Path) -> Book`

**Rules:**
- Walk the spine in order. Each spine document's title comes from the TOC entry that points to it, then its first `h1`/`h2`, then `"Section N"`. Remove the heading element from the spoken body. Main-content documents with no TOC entry that are under 1,500 words are appended to the previous chapter.
- Skip documents that match front or back matter by filename, TOC title, or `epub:type` (`cover`, `titlepage`, `copyright`, `toc`, `nav`, `acknowledgments`, `also-by`, `about-the-author`, `index`). Matching is case-insensitive on the words.
- HTML to text: `<p>`/`<div>`/`<br>` become paragraph breaks. Drop `<sup>` footnote refs, `<aside epub:type="footnote">`, `<script>`, `<style>`, and images.
- DRM: if `META-INF/encryption.xml` exists and lists any algorithm other than font obfuscation (`http://www.idpf.org/2008/embedding`, `http://ns.adobe.com/pdf/enc#RC`), raise `DrmError("This EPUB is copy-protected (DRM), so its text can't be read.")`
- Metadata: `dc:title`, `dc:creator` (default `"Unknown"`), and the cover image (from the `cover-image` property or `meta name="cover"`) along with its mime type.

- [ ] **Step 1: Write failing tests** using generated EPUBs:
  - 3 chapter docs + cover page + copyright page + nav → 3 chapters with their TOC titles. No chapter text contains "Copyright" or "All rights reserved".
  - Title and author are read. The cover bytes equal the embedded PNG and `cover_mime == "image/png"`.
  - `<sup><a>3</a></sup>` footnote refs and `<aside epub:type="footnote">` are not in the text.
  - An EPUB with an `encryption.xml` listing `http://www.w3.org/2001/04/xmlenc#aes128-cbc` → `DrmError`. One listing only font obfuscation loads fine.
- [ ] **Step 2:** Run the tests. Expected: FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run the tests. Expected: PASS.
- [ ] **Step 5:** Commit: `feat: EPUB loading`

### Task 7: PDF extraction

**Files:**
- Create: `src/audiobook/extract/pdf.py`, `tests/test_extract_pdf.py`. Add PDF fixture builders to `conftest.py` (generated with `pymupdf`).

**Interfaces:**
- Consumes: `split_by_headings`, `split_evenly`, `finalize_chapters`, `normalize_text`, `ScannedPdfError`
- Produces: `load_pdf(path: Path) -> Book`

**Rules:**
- Scanned check: if the average extracted characters per page is under 50 across all pages, raise `ScannedPdfError("This PDF is made of scanned images with no text layer, so it can't be read aloud.")`
- Headers and footers: for each page, take the first and last 2 text lines. Any line (with digits replaced by `#`) that appears on ≥ 30% of pages is removed everywhere. Lines that are only a page number are removed.
- Chapters: if the PDF outline (`doc.get_toc()`) has ≥ 2 top-level entries, split by those page ranges and titles. Otherwise use `split_by_headings`. If that finds fewer than 2 chapters, use `split_evenly`.
- Metadata: title and author from the PDF metadata, falling back to the file stem and `"Unknown"`. Cover is `None`.

- [ ] **Step 1: Write failing tests:**
  - A 6-page PDF with a running header `"THE BOOK"`, footer page numbers, and `Chapter 1`/`Chapter 2` headings → 2 chapters. No chapter text contains `"THE BOOK"` or a standalone page number.
  - The same PDF with an outline of 3 entries → 3 chapters titled from the outline.
  - A PDF whose pages contain only an image → `ScannedPdfError`.
  - A word hyphenated across a line break is rejoined (handled by `normalize_text`).
- [ ] **Step 2:** Run the tests. Expected: FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run the tests. Expected: PASS.
- [ ] **Step 5:** Commit: `feat: PDF loading`

### Task 8: Conversion pipeline with resume and progress

**Files:**
- Create: `src/audiobook/convert.py`, `tests/test_convert.py`

**Interfaces:**
- Consumes: `load_book`, `load_lexicon`, `apply_lexicon`, `book_lexicon_path`, `GLOBAL_LEXICON_PATH`, `split_into_chunks`, `TTSEngine`, `encode_chapter`, `assemble_m4b`
- Produces:
  - `@dataclass ConvertOptions: voice: str = "af_heart"; speed: float = 1.0; out_dir: Path | None = None; pronunciations: Path | None = None` (`out_dir` defaults to the book's folder)
  - `@dataclass Progress: chapter_index: int; chapter_count: int; chapter_title: str; fraction: float; eta_seconds: float | None; message: str`
  - `convert_book(path: Path, options: ConvertOptions, engine: TTSEngine, on_progress: Callable[[Progress], None] = lambda p: None, should_cancel: Callable[[], bool] = lambda: False) -> Path`
  - `render_preview(text: str, voice: str, speed: float, engine: TTSEngine, lexicon: dict[str, str]) -> np.ndarray`
  - `safe_filename(s: str) -> str`
  - `class Cancelled(AudiobookError)`

**Behavior:**
- The lexicon is the global file, then the book's sidecar file, then `options.pronunciations`, in that order.
- Each chunk is synthesized with `chunk.voice or options.voice`. Each chapter is spoken as its title, then 1,500 ms of silence, then its chunks with each chunk's `pause_after_ms` of silence. The lexicon is applied to the title and to the text before chunking.
- Work dir: `<out_dir>/.<safe stem>.work/` contains `manifest.json` = `{"book_sha256", "voice", "speed", "lexicon_sha256"}` and `ch{NNN}.m4a`. If the manifest differs from the current run, the work dir is wiped first. Chapters whose `.m4a` exists are skipped.
- ETA is the remaining characters ÷ the characters-per-second measured in this run. It is `None` until the first chunk finishes.
- On success, write `<out_dir>/<safe_filename(title)> - <safe_filename(author)>.m4b` and delete the work dir.
- `should_cancel` is checked between chunks and raises `Cancelled` while keeping the finished chapters.

- [ ] **Step 1: Write failing tests** (using `FakeEngine` and a 3-chapter TXT fixture):
  - `test_convert_produces_m4b`: the output exists, `ffprobe` shows 3 chapters with the right titles, and the work dir is gone.
  - `test_resume_skips_done_chapters`: the first run cancels after chapter 2 starts (via `should_cancel`) and raises `Cancelled`. The second run with a fresh `FakeEngine` makes no `calls` containing chapter 1's text.
  - **Review Focus #2:** `test_settings_change_invalidates_cache`. Cancel after chapter 1, then rerun with `voice="bm_george"`. Every recorded call uses `bm_george`.
  - `test_chunk_voice_override`: monkeypatch `split_into_chunks` to return one chunk with `voice="bm_george"`, then assert that the engine call for that chunk used `bm_george` while the others used the default.
  - `test_lexicon_applied`: with a sidecar `book.pronunciations.txt` containing `Zed = Zedd`, the engine never receives `"Zed"` and does receive `"Zedd"`.
  - **Review Focus #4:** `safe_filename('A/B: "C"?')` contains no `/ : " ?`. A book titled `Who/What?` produces a valid file, and its `title` tag equals `Who/What?`.
  - `test_progress_reported`: at least one `Progress` per chapter, the final `fraction == 1.0`, and `chapter_count == 3`.
- [ ] **Step 2:** Run the tests. Expected: FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run the tests. Expected: PASS.
- [ ] **Step 5:** Commit: `feat: conversion pipeline with resume`

### Task 9: CLI

**Files:**
- Modify: `src/audiobook/cli.py`. Add `[project.scripts] audiobook = "audiobook.cli:main"` to `pyproject.toml`.
- Create: `tests/test_cli.py`

**Interfaces:**
- Consumes: `convert_book`, `ConvertOptions`, `render_preview`, `VOICES`, `KokoroEngine`, `AudiobookError`
- Produces: `main(argv: list[str] | None = None, engine_factory: Callable[[], TTSEngine] = KokoroEngine) -> int` (argparse)
  - `audiobook convert FILE [FILE...] [--voice V] [--speed S] [--out DIR] [--pronunciations PATH]`: a one-line progress display that redraws itself (`[3/34] Chapter 3 — 41% — ~12 min left`), then prints the output path.
  - `audiobook voices`: lists id and label, marking the default.
  - `audiobook preview [--voice V] [--speed S] [--text "..."] [--pronunciations PATH]`: plays a default paragraph through `afplay` from a temp WAV.
  - `audiobook sirin-test` (from Task 2)
  - An `AudiobookError` prints `Error: <message>` to stderr and returns 1. An unknown voice returns 2 with the list of valid voices. Ctrl-C prints "Stopped — run the same command again to resume." and returns 130.

- [ ] **Step 1: Write failing tests** with `engine_factory=FakeEngine`: `convert` on the fixture TXT returns 0 and creates the `.m4b`. `convert` on `x.docx` returns 1 and stderr starts with `Error:`. `--voice nope` returns 2. `voices` output includes `af_heart`.
- [ ] **Step 2:** Run the tests. Expected: FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run the tests. Expected: PASS.
- [ ] **Step 5:** Commit: `feat: command line interface`

### Task 10: Drag-and-drop window and launcher

**Files:**
- Create: `src/audiobook/gui.py`, `tests/test_gui.py`, `Audiobook Converter.command` (executable: `cd` to its own folder, then `uv run audiobook-gui`). Add the script `audiobook-gui = "audiobook.gui:main"`.

**Interfaces:**
- Consumes: `convert_book`, `ConvertOptions`, `Progress`, `render_preview`, `VOICES`, `KokoroEngine`, `Cancelled`, `AudiobookError`
- Produces: `class MainWindow(QMainWindow)` with `__init__(self, engine_factory=KokoroEngine)`, `enqueue(paths: list[Path])`, and `main()`

**Window (about 420×360, one column):**
- A drop zone ("Drop a book here — EPUB, PDF or TXT") that also opens a file picker when clicked. It accepts multiple files and queues them.
- A voice dropdown (labels from `VOICES`, default `af_heart`), a speed slider from 0.8 to 1.3 in steps of 0.05, and a **Preview** button that plays a sample with the current settings.
- A **Pronunciations…** button that opens the global list in TextEdit, creating it with a commented example if it's missing.
- A status line plus a progress bar showing `Chapter 3 of 34 — Chapter Three` and `about 12 min left`, a **Cancel** button, and the queue count.
- When a book finishes, the status says "Done: <file>" and the output folder is revealed in Finder (`open -R`). On an error, it shows the `AudiobookError` message in the status line in red and moves on to the next queued book.
- Conversion runs on a `QThread` worker. Progress arrives via signals. Cancel sets the flag that `should_cancel` reads.

- [ ] **Step 1: Write failing tests** (`pytest-qt`, `FakeEngine`): `enqueue([fixture_txt])` → wait for the finished signal → the `.m4b` exists and the status text starts with `Done:`. `enqueue([x.docx])` → the status shows an error and the window keeps responding. Changing the voice dropdown passes that voice to `convert_book` (assert via `FakeEngine.calls`). Stub `open -R` with monkeypatch.
- [ ] **Step 2:** Run the tests. Expected: FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run the tests. Expected: PASS.
- [ ] **Step 5:** Commit: `feat: drag-and-drop window and launcher`

### Task 11: End-to-end check and README

**Files:**
- Create: `README.md`, `tests/test_e2e.py` (`@pytest.mark.slow`)

- [ ] **Step 1:** `test_e2e_real_model` converts a roughly 600-word, 2-chapter public-domain excerpt (embedded in the test as TXT) with `KokoroEngine`. It asserts that the `.m4b` has 2 chapters and a total duration between 2 and 8 minutes.
- [ ] **Step 2:** Run `uv run pytest -m slow -v`. Expected: PASS. Then run `uv run pytest -v`. Expected: all pass.
- [ ] **Step 3:** Download a short public-domain EPUB from Project Gutenberg into `~/Downloads`. Convert it from the window. Report the wall-clock time and words per minute to the owner, and point them to the file to try in Sirin.
- [ ] **Step 4:** Write the README for the owner, not developers: a one-time setup (`brew install espeak-ng`, `uv sync`), double-clicking the launcher, the CLI examples, how to write pronunciation fixes (respelling and IPA), and what isn't supported (scanned PDFs, DRM).
- [ ] **Step 5:** Commit: `docs: README and end-to-end test`
