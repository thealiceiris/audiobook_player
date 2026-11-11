import json
import subprocess

import pytest

import audiobook.convert as convert_mod
from audiobook.convert import ConvertOptions, convert_book
from audiobook.tts import KokoroEngine

# Public domain: opening of "The Gift of the Magi" by O. Henry (1905), lightly trimmed.
TEXT = """Chapter 1

One dollar and eighty-seven cents. That was all. And sixty cents of it was in pennies. Pennies saved one and two at a time by bulldozing the grocer and the vegetable man and the butcher until one's cheeks burned with the silent imputation of parsimony that such close dealing implied. Three times Della counted it. One dollar and eighty-seven cents. And the next day would be Christmas.

There was clearly nothing to do but flop down on the shabby little couch and howl. So Della did it. Which instigates the moral reflection that life is made up of sobs, sniffles, and smiles, with sniffles predominating.

While the mistress of the home is gradually subsiding from the first stage to the second, take a look at the home. A furnished flat at eight dollars per week. It did not exactly beggar description, but it certainly had that word on the lookout for the mendicancy squad.

Chapter 2

Della finished her cry and attended to her cheeks with the powder rag. She stood by the window and looked out dully at a gray cat walking a gray fence in a gray backyard. Tomorrow would be Christmas Day, and she had only one dollar and eighty-seven cents with which to buy Jim a present. She had been saving every penny she could for months, with this result.

Twenty dollars a week doesn't go far. Expenses had been greater than she had calculated. They always are. Only one dollar and eighty-seven cents to buy a present for Jim. Her Jim. Many a happy hour she had spent planning for something nice for him. Something fine and rare and sterling, something just a little bit near to being worthy of the honor of being owned by Jim.
"""


@pytest.mark.slow
def test_e2e_real_model(tmp_path, monkeypatch):
    monkeypatch.setattr(convert_mod, "GLOBAL_LEXICON_PATH", tmp_path / "none.txt")
    book = tmp_path / "Magi.txt"
    book.write_text(TEXT, encoding="utf-8")
    out = convert_book(book, ConvertOptions(), KokoroEngine())
    info = json.loads(subprocess.run(
        ["ffprobe", "-v", "error", "-show_chapters", "-show_format", "-of", "json", str(out)],
        capture_output=True, text=True, check=True).stdout)
    assert [c["tags"]["title"] for c in info["chapters"]] == ["Chapter 1", "Chapter 2"]
    words = len(TEXT.split())
    minutes = float(info["format"]["duration"]) / 60
    assert 130 <= words / minutes <= 250  # normal narration pace
    vol = subprocess.run(["ffmpeg", "-v", "info", "-i", str(out), "-af", "volumedetect", "-f", "null", "-"],
                         capture_output=True, text=True).stderr
    mean_db = float(vol.split("mean_volume:")[1].split("dB")[0])
    assert mean_db > -40  # real speech, not silence
