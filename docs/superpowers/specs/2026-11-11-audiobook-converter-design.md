# Audiobook Converter — Design

Date: 2026-11-11

## Intent

The owner listens to books on their phone while out walking. They want to take any novel they own (EPUB, PDF, or plain text) and turn it into an audiobook. A local open-source text-to-speech model does the work on their Mac, and the result is saved as a single M4B audiobook file with chapter markers. They copy it to their phone and play them in the audiobook player they already use.

The project is a **converter and the wrapper around the model**, not a player.

## Goals

- Input: `.epub`, `.pdf` (with a text layer), `.txt`.
- Output: one `.m4b` audiobook file per book, with chapter markers, title, author, and cover. Their existing phone player can use it.
- Runs entirely on the Mac with open-source models. No cloud, no accounts, no cost per book.
- Two ways to start a conversion, both using the same engine:
  - **Command line:** e.g. `audiobook convert "Book.epub"`.
  - **Drag-and-drop window:** a small Mac window. Drop a book on it, watch progress, and the output folder opens when it finishes.
- The owner cares about all three of these:
  1. **Natural voice.** It must not sound robotic.
  2. **Correct pronunciation.** The owner can fix names the model gets wrong.
  3. **Reasonable speed.** A typical novel (~90k words) should take well under an hour on their machine.

## Non-goals

- A phone app or audio player.
- Automatic syncing to the phone. The owner moves the files themselves (AirDrop, Finder, etc.).
- Cloud or paid TTS services.
- Different voices for each character, and emotional or dramatic delivery, are left out of v1 (see *Later phases*).
- OCR for scanned or image-only PDFs. Detect these and say clearly that they aren't supported.
- DRM-protected EPUBs. Detect these and report a clear error.

## Anti-goals (failure even if it "works")

- Robotic or choppy narration, or audible glitches at sentence and chunk boundaries.
- Reading junk aloud: page numbers, running headers and footers from PDFs, footnote markers, tables of contents, copyright pages read as if they were the story.
- A conversion that dies at 80% and forces a restart from zero.
- Setup that requires the owner to wrangle Python environments by hand.

## Constraints

- Machine: Apple M5, 16 GB RAM, macOS 27, ~97 GB free. Homebrew, `uv`, `ffmpeg` are installed.
- System Python is 3.15, which ML libraries may not support yet. Pin a supported Python (e.g. 3.12) through `uv`.
- Project directory: `/Users/aliceiris/Documents/Development/audiobook_player` (currently empty, not a git repo).

## How it works

### Pipeline

1. **Extract** the text and split it into chapters.
   - EPUB: follow the spine order and use the TOC for chapter titles. Skip front and back matter that isn't story text (cover, copyright, TOC, "also by" pages) using simple heuristics.
   - PDF: extract the text layer. Remove repeated headers and footers and page numbers. Detect chapters from headings like "Chapter 1", "CHAPTER ONE", "Prologue", or from the PDF outline if it has one.
   - TXT: detect chapter headings with the same patterns. If none are found, split into parts of roughly equal length.
2. **Clean and normalize** the text: rejoin hyphenated line breaks, strip footnote markers, and expand things the model reads poorly.
3. **Apply the pronunciation list.** Before synthesis, replace whole words using a plain-text list of `word = how to say it` entries (e.g. `Hermione = her-MY-oh-nee`). There's one global list, plus an optional per-book list stored next to the book or passed as a flag.
4. **Synthesize** each chapter in sentence-sized chunks and join them with short, natural pauses (a longer pause between paragraphs).
5. **Encode** each finished chapter to an intermediate audio file in a work folder.
6. **Assemble** the chapters into one `.m4b` (AAC) with ffmpeg, and add chapter markers named after the chapter titles, plus title, author, and the cover image if the book has one.

### Output

One file per book, e.g. `Book Title - Author.m4b`, with a chapter marker for each chapter so the phone player shows a chapter list. *The owner chose M4B over one MP3 per chapter.*

**Compatibility check (do this first):** The owner's phone player is **Sirin**, and it's unconfirmed whether Sirin reads M4B chapter markers. Early in the build, produce a short (~2 min, 3-chapter) test M4B for the owner to load into Sirin. If the chapters don't show up, fall back to one MP3 per chapter (`01 - Title.mp3`, tagged with track numbers) before building further.

Intermediate per-chapter audio lives in a hidden work folder next to the output and is deleted after the M4B is successfully assembled.

### Resuming

Chapters whose intermediate audio already exists in the work folder get skipped if the conversion is run again, so an interrupted run picks up where it stopped.

### Voice and model

- **Model:** Kokoro-82M (Apache-2.0), which is natural-sounding and fast. On Apple Silicon, prefer an MLX-based runtime (e.g. `mlx-audio`) for speed, and fall back to the PyTorch `kokoro` package on MPS if MLX has problems. *The builder decides after a quick benchmark.*
- **Default voice:** one good English narrator voice. A setting or flag lets the owner pick another Kokoro voice and change the speaking speed.
- **Preview:** a command (and a button in the window) that reads one paragraph aloud, so the owner can try voices and pronunciation fixes without converting a whole book.
- Language: English by default. *My call. Other languages aren't required.*

### Interfaces

- **CLI:** `convert <file>` with options for voice, speed, output folder, and pronunciation file. Also `voices` (list voices) and `preview` (sample a voice).
- **Window:** a small PySide6 app with a drop zone, a voice dropdown, a progress bar showing the current chapter and time remaining, and a button to open the output folder. It uses the same engine as the CLI. *PySide6 is my call. It handles drag-and-drop natively without a web server.*
- Packaging: a `uv`-managed project. The owner installs it with one command and opens the window by double-clicking a launcher. A polished signed `.app` bundle is optional for v1.

## Left to the builder

- The exact Kokoro runtime (MLX or PyTorch), chunk sizes, pause lengths, and AAC bitrate (around 64 kbps mono is plenty for speech).
- Which libraries to use for EPUB and PDF parsing, and the details of the chapter-detection heuristics.
- The format of the pronunciation file, as long as it's plain text and easy to hand-edit.
- How much to test. At a minimum: chapter extraction on a sample EPUB, PDF, and TXT; pronunciation replacement; resume behavior; and an end-to-end conversion of a short public-domain text.

## Later phases (agreed, not part of v1)

The owner chose to build the single-narrator version first and add these afterwards:

- **Phase 2: character voices.** A local open-source language model reads each chapter first. It labels dialogue versus narration, the speaker of each line, and the speaker's gender. The tool builds an editable cast list (character → voice, men get male voices, women get female voices), and narration keeps the narrator voice. Wrong speaker guesses will happen, and the cast list or labels are how the owner corrects them. Expect roughly 2× conversion time.
- **Phase 3: expressive delivery.** Evaluate a more expressive open-source TTS (e.g. Chatterbox, Orpheus) using the delivery labels from phase 2. Adopt it only if it holds up over a full book on the owner's Mac.

**v1 must not block this:** every speech chunk carries its own voice, which in v1 is always the narrator's. The renderer synthesizes each chunk with that chunk's voice, so phase 2 only has to fill in voices per chunk.

## Output size

AAC 64 kbps mono is about 29 MB per hour, so a ~10-hour novel comes to about 300 MB.
