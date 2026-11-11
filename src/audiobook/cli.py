"""Command line: `audiobook convert|voices|preview|sirin-test`."""

import argparse
import subprocess
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path

from .errors import AudiobookError
from .tts import DEFAULT_VOICE, VOICES, KokoroEngine, TTSEngine

_SIRIN_WORDS = ["one", "two", "three"]


def _sirin_text(word: str) -> str:
    return (
        f"This is chapter {word} of the Sirin test. "
        "If you can see a list of three chapters in your player, called One, Two and Three, "
        "and you can skip between them, then this audiobook format works on your phone. "
        f"Try jumping to another chapter now. Once again, this is chapter {word}. "
        "The rest of this chapter is a short passage so it lasts long enough to test. "
        "The morning was cool and bright, and the path along the river was empty except for a heron, "
        "standing perfectly still at the water's edge, waiting for something only it could see. "
        f"That is the end of chapter {word}."
    )


def sirin_test(out_dir: Path, engine: TTSEngine) -> Path:
    from .m4b import assemble_m4b, encode_chapter

    with tempfile.TemporaryDirectory() as td:
        files = []
        for i, word in enumerate(_SIRIN_WORDS):
            audio = engine.synthesize(_sirin_text(word), DEFAULT_VOICE, 1.0)
            f = Path(td) / f"ch{i:03d}.m4a"
            encode_chapter(audio, engine.sample_rate, f)
            files.append(f)
        return assemble_m4b(files, [w.title() for w in _SIRIN_WORDS],
                            out_dir / "Sirin Test - Audiobook Converter.m4b",
                            title="Sirin Test", author="Audiobook Converter", cover=None, cover_mime=None)


PREVIEW_TEXT = (
    "The rain had not stopped for three days, and the river beneath the old stone bridge ran high and brown. "
    "“Are you coming?” Martha called. Nobody answered."
)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="audiobook", description="Turn novels (EPUB, PDF, TXT) into M4B audiobooks.")
    sub = parser.add_subparsers(dest="command", required=True)

    def voice_opts(p: argparse.ArgumentParser) -> None:
        p.add_argument("--voice", default=DEFAULT_VOICE, help=f"voice id (default {DEFAULT_VOICE}); see `audiobook voices`")
        p.add_argument("--speed", type=float, default=1.0, help="speaking speed, e.g. 0.9 or 1.2 (default 1.0)")
        p.add_argument("--pronunciations", type=Path, help="extra pronunciation list file")

    c = sub.add_parser("convert", help="convert one or more books to .m4b")
    c.add_argument("files", nargs="+", type=Path)
    c.add_argument("--out", type=Path, help="folder for the .m4b (default: next to the book)")
    voice_opts(c)

    sub.add_parser("voices", help="list available voices")

    p = sub.add_parser("preview", help="hear a short sample with a voice")
    p.add_argument("--text", default=PREVIEW_TEXT)
    voice_opts(p)

    s = sub.add_parser("sirin-test", help="make a short 3-chapter M4B to check your phone player")
    s.add_argument("--out", type=Path, default=Path.cwd())
    return parser


def _fmt_eta(seconds: float | None) -> str:
    if seconds is None:
        return "estimating time"
    if seconds < 90:
        return "under 2 min left"
    return f"~{round(seconds / 60)} min left"


def _print_progress(p: "Progress") -> None:
    line = f"[{p.chapter_index + 1}/{p.chapter_count}] {p.chapter_title} — {p.fraction:.0%} — {_fmt_eta(p.eta_seconds)}"
    sys.stdout.write("\r\033[K" + line[:110])
    sys.stdout.flush()


def _convert(args, engine_factory) -> int:
    from .convert import ConvertOptions, convert_book

    engine = engine_factory()
    options = ConvertOptions(voice=args.voice, speed=args.speed, out_dir=args.out, pronunciations=args.pronunciations)
    failures = 0
    for f in args.files:
        print(f"Converting {f.name}")
        try:
            out = convert_book(f, options, engine, on_progress=_print_progress)
        except AudiobookError as e:
            sys.stdout.write("\r\033[K")
            print(f"Error: {e}", file=sys.stderr)
            failures += 1
            continue
        sys.stdout.write("\r\033[K")
        print(f"Saved {out}")
    return 1 if failures else 0


def _preview(args, engine_factory) -> int:
    import soundfile as sf

    from .convert import render_preview
    from .pronounce import GLOBAL_LEXICON_PATH, load_lexicon

    engine = engine_factory()
    audio = render_preview(args.text, args.voice, args.speed, engine,
                           load_lexicon([GLOBAL_LEXICON_PATH, args.pronunciations]))
    with tempfile.TemporaryDirectory() as td:
        wav = Path(td) / "preview.wav"
        sf.write(wav, audio, engine.sample_rate)
        subprocess.run(["afplay", str(wav)], check=False)
    return 0


def main(argv: list[str] | None = None, engine_factory: Callable[[], TTSEngine] = KokoroEngine) -> int:
    args = _build_parser().parse_args(argv)
    if args.command == "voices":
        for vid, label in VOICES.items():
            print(f"{vid:14} {label}{'  (default)' if vid == DEFAULT_VOICE else ''}")
        return 0
    if getattr(args, "voice", None) and args.voice not in VOICES:
        print(f"Unknown voice “{args.voice}”. Choose one of: {', '.join(VOICES)}", file=sys.stderr)
        return 2
    try:
        if args.command == "convert":
            return _convert(args, engine_factory)
        if args.command == "preview":
            return _preview(args, engine_factory)
        if args.command == "sirin-test":
            print(sirin_test(args.out, engine_factory()))
            return 0
    except KeyboardInterrupt:
        print("\nStopped — run the same command again to resume.", file=sys.stderr)
        return 130
    except AudiobookError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    return 2


if __name__ == "__main__":
    sys.exit(main())
