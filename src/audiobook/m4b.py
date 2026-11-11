"""Encode chapter audio and assemble a chaptered .m4b with ffmpeg."""

import subprocess
import tempfile
from pathlib import Path

import numpy as np

from .errors import AudiobookError

BITRATE = "64k"


def _run(cmd: list[str], *, input: bytes | None = None) -> None:
    proc = subprocess.run(cmd, input=input, capture_output=True)
    if proc.returncode != 0:
        raise AudiobookError(
            "ffmpeg failed while writing audio: " + proc.stderr.decode(errors="replace").strip()[-500:]
        )


def ffprobe_duration(path: Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(path)],
        capture_output=True, text=True, check=True,
    ).stdout
    return float(out.strip())


def encode_chapter(audio: np.ndarray, sample_rate: int, out_path: Path) -> float:
    """Write mono AAC .m4a atomically; return its duration in seconds."""
    out_path = Path(out_path)
    tmp = out_path.with_suffix(".tmp.m4a")
    pcm = np.clip(np.asarray(audio, dtype=np.float32), -1.0, 1.0).tobytes()
    _run([
        "ffmpeg", "-y", "-v", "error", "-f", "f32le", "-ar", str(sample_rate), "-ac", "1", "-i", "pipe:0",
        "-c:a", "aac", "-b:a", BITRATE, str(tmp),
    ], input=pcm)
    tmp.replace(out_path)
    return ffprobe_duration(out_path)


def _escape_meta(value: str) -> str:
    for ch in ("\\", "=", ";", "#", "\n"):
        value = value.replace(ch, "\\" + ch)
    return value


def assemble_m4b(
    chapter_files: list[Path],
    titles: list[str],
    out_path: Path,
    *,
    title: str,
    author: str,
    cover: bytes | None,
    cover_mime: str | None,
) -> Path:
    out_path = Path(out_path).with_suffix(".m4b")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as td:
        tdp = Path(td)
        concat = tdp / "list.txt"
        concat.write_text("".join(f"file '{str(Path(f).resolve()).replace(chr(39), chr(39) + chr(92) + chr(39) + chr(39))}'\n"
                                  for f in chapter_files), encoding="utf-8")
        meta = [";FFMETADATA1", f"title={_escape_meta(title)}", f"artist={_escape_meta(author)}",
                f"album={_escape_meta(title)}", f"album_artist={_escape_meta(author)}", "genre=Audiobook"]
        start = 0
        for f, t in zip(chapter_files, titles):
            end = start + round(ffprobe_duration(Path(f)) * 1000)
            meta += ["[CHAPTER]", "TIMEBASE=1/1000", f"START={start}", f"END={end}", f"title={_escape_meta(t)}"]
            start = end
        meta_path = tdp / "meta.txt"
        meta_path.write_text("\n".join(meta) + "\n", encoding="utf-8")

        cmd = ["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(concat), "-i", str(meta_path)]
        if cover:
            ext = ".png" if cover_mime == "image/png" else ".jpg"
            cover_path = tdp / f"cover{ext}"
            cover_path.write_bytes(cover)
            cmd += ["-i", str(cover_path), "-map", "0:a", "-map", "2:v", "-c:v", "copy",
                    "-disposition:v:0", "attached_pic"]
        else:
            cmd += ["-map", "0:a"]
        tmp = out_path.with_name(out_path.stem + ".tmp.m4b")
        cmd += ["-map_metadata", "1", "-map_chapters", "1", "-c:a", "copy", "-f", "ipod", str(tmp)]
        _run(cmd)
        tmp.replace(out_path)
    return out_path
