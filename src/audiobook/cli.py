"""Command line: `audiobook convert|voices|preview|sirin-test`."""

import argparse
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path

import numpy as np

from .tts import DEFAULT_VOICE, KokoroEngine, TTSEngine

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


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="audiobook", description="Turn novels into M4B audiobooks.")
    sub = parser.add_subparsers(dest="command", required=True)
    s = sub.add_parser("sirin-test", help="make a short 3-chapter M4B to check your phone player")
    s.add_argument("--out", type=Path, default=Path.cwd())
    return parser


def main(argv: list[str] | None = None, engine_factory: Callable[[], TTSEngine] = KokoroEngine) -> int:
    args = _build_parser().parse_args(argv)
    if args.command == "sirin-test":
        out = sirin_test(args.out, engine_factory())
        print(out)
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
