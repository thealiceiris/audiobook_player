import numpy as np
import pytest

from audiobook.tts import VOICES, KokoroEngine


def test_voices_contains_default():
    assert "af_heart" in VOICES


@pytest.mark.slow
def test_kokoro_synthesizes_audio():
    audio = KokoroEngine().synthesize("Hello there.", "af_heart", 1.0)
    assert audio.dtype == np.float32
    assert audio.ndim == 1
    assert len(audio) > 24000 * 0.3
    assert np.abs(audio).max() > 0
