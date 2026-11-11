# Audiobook Converter

Turns a novel (EPUB, PDF or plain text) into an audiobook: one `.m4b` file with chapters, title, author and cover. Everything runs on your Mac with the open-source **Kokoro** voice model. Nothing is uploaded anywhere.

A typical novel (about 90,000 words, roughly 10 hours of listening) takes **about 30 minutes** to convert on an M5 Mac. The file comes out at about 30 MB per hour of audio.

## One-time setup

Open Terminal in this folder and run:

```sh
brew install espeak-ng ffmpeg uv   # skip any you already have
uv sync
```

The first conversion downloads the voice model (about 330 MB). After that it works offline.

## Converting a book

**With the window:** double-click **`Audiobook Converter.command`**, then drop a book onto the window (or click it to choose one).

- **Voice:** pick a narrator. Press **Preview** to hear a short sample with the current voice, speed and pronunciation fixes.
- **Speed:** 0.80× to 1.30×.
- **Cancel:** stops the current book. Drop the same book again later and it carries on from the last finished chapter.
- When it's done, Finder opens with the new `.m4b` selected, next to the original book.

You can drop several books at once. They're converted one after another.

**With Terminal:**

```sh
uv run audiobook convert "My Novel.epub"
uv run audiobook convert book1.epub book2.pdf --voice bm_george --speed 1.1
uv run audiobook convert "My Novel.epub" --out ~/Audiobooks
uv run audiobook voices                       # list voices
uv run audiobook preview --voice af_bella     # hear a sample
```

Press Ctrl-C to stop. Running the same command again resumes where it stopped.

## Getting it onto your Android phone

1. Upload the `.m4b` to Google Drive. On the phone, open it in Drive, then ⋮ → **Download** (it goes to the *Download* folder). A USB cable with [OpenMTP](https://openmtp.ganeshrvel.com) also works.
2. In Sirin, make sure the folder holding the file is in your library, then rescan.

## Fixing pronunciations

If the narrator says a name wrong, add a fix to your pronunciation list. Click **Pronunciations…** in the window, or edit `~/.config/audiobook/pronunciations.txt` directly:

```
# word = how to say it
Hermione = her-MY-oh-nee
Nguyen = /wˈɪn/          # IPA between slashes, for exact control
```

- Matching ignores upper and lower case and only matches whole words (`Hermione's` is fixed too, but `Hermiones` is not).
- **For one book only:** put a file named like the book with `.pronunciations.txt` on the end next to it, e.g. `My Novel.pronunciations.txt` beside `My Novel.epub`.
- Use **Preview** to try a fix before converting. Changing the list (or the voice or speed) makes the next conversion start that book fresh, so old and new audio are never mixed.

## What it reads, and what it skips

- **EPUB:** chapters come from the book's table of contents. The cover, copyright page, contents page, footnote markers and Project Gutenberg license text are skipped. The cover image becomes the audiobook cover.
- **PDF:** running headers, footers and page numbers are removed. Chapters come from the PDF's bookmarks, or from headings like "Chapter 1".
- **Text files:** chapters come from headings like "Chapter 1", "CHAPTER ONE", "Prologue". If there are none, the book is split into parts of about 5,000 words.

**Not supported** (you'll get a clear message):

- scanned PDFs (pages that are pictures, with no text)
- copy-protected (DRM) EPUBs
- password-protected PDFs

The narration is English only.

## Coming later

- **Character voices:** a different voice for each character, chosen as male or female.
- **More expressive delivery.**

See `docs/superpowers/specs/` for the design.

## For developers

```sh
uv run pytest            # fast tests (fake voice engine)
uv run pytest -m slow    # also runs the real Kokoro model
uv run python scripts/benchmark_tts.py 2000
```
