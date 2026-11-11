import json
import subprocess
from pathlib import Path

import numpy as np

from audiobook.m4b import assemble_m4b, encode_chapter, ffprobe_duration

SR = 24000
# 1x1 transparent PNG
PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
    "1f15c4890000000d49444154789c6360000002000100e221bc330000000049454e44ae426082"
)


def _tone(seconds: float) -> np.ndarray:
    t = np.arange(int(SR * seconds)) / SR
    return (0.2 * np.sin(2 * np.pi * 440 * t)).astype(np.float32)


def _probe(path: Path) -> dict:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_chapters", "-show_format", "-show_streams", "-of", "json", str(path)],
        capture_output=True, text=True, check=True,
    ).stdout
    return json.loads(out)


def _three_chapters(tmp_path: Path) -> list[Path]:
    files = []
    for i in range(3):
        p = tmp_path / f"ch{i:03d}.m4a"
        dur = encode_chapter(_tone(1.0), SR, p)
        assert 0.9 < dur < 1.2
        files.append(p)
    return files


def test_encode_chapter_atomic_and_duration(tmp_path):
    p = tmp_path / "x.m4a"
    dur = encode_chapter(_tone(2.0), SR, p)
    assert p.exists()
    assert not list(tmp_path.glob("*.tmp*"))
    assert abs(dur - ffprobe_duration(p)) < 0.01
    assert 1.9 < dur < 2.2


def test_assemble_has_chapters(tmp_path):
    out = assemble_m4b(_three_chapters(tmp_path), ["One", "Two", "Three"], tmp_path / "b.m4b",
                       title="T", author="A", cover=None, cover_mime=None)
    assert out.suffix == ".m4b"
    chapters = _probe(out)["chapters"]
    assert [c["tags"]["title"] for c in chapters] == ["One", "Two", "Three"]
    assert abs(float(chapters[1]["start_time"]) - 1.0) < 0.1


def test_assemble_sets_tags(tmp_path):
    out = assemble_m4b(_three_chapters(tmp_path), ["One", "Two", "Three"], tmp_path / "b.m4b",
                       title="My Book", author="Jane Doe", cover=None, cover_mime=None)
    tags = _probe(out)["format"]["tags"]
    assert tags["title"] == "My Book"
    assert tags["artist"] == "Jane Doe"


def test_assemble_with_cover(tmp_path):
    out = assemble_m4b(_three_chapters(tmp_path), ["One", "Two", "Three"], tmp_path / "b.m4b",
                       title="T", author="A", cover=PNG, cover_mime="image/png")
    video = [s for s in _probe(out)["streams"] if s["codec_type"] == "video"]
    assert video and video[0]["disposition"]["attached_pic"] == 1
