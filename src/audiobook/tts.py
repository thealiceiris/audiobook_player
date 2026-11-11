"""Text-to-speech engines. Everything else talks to the TTSEngine protocol."""

from typing import Protocol

import numpy as np

DEFAULT_VOICE = "af_heart"

VOICES: dict[str, str] = {
    "af_heart": "Heart (US, female)",
    "af_bella": "Bella (US, female)",
    "af_nicole": "Nicole (US, female, soft)",
    "af_sarah": "Sarah (US, female)",
    "af_sky": "Sky (US, female)",
    "am_michael": "Michael (US, male)",
    "am_fenrir": "Fenrir (US, male)",
    "am_puck": "Puck (US, male)",
    "am_adam": "Adam (US, male)",
    "bf_emma": "Emma (UK, female)",
    "bf_isabella": "Isabella (UK, female)",
    "bm_george": "George (UK, male)",
    "bm_fable": "Fable (UK, male)",
    "bm_lewis": "Lewis (UK, male)",
}


class TTSEngine(Protocol):
    sample_rate: int

    def synthesize(self, text: str, voice: str, speed: float) -> np.ndarray: ...


class KokoroEngine:
    """Kokoro-82M via the `kokoro` package. Model loads on first use."""

    sample_rate = 24000

    def __init__(self) -> None:
        self._pipelines: dict[str, object] = {}

    def _pipeline(self, voice: str):
        lang = voice[0]  # 'a' = US English, 'b' = UK English
        if lang not in self._pipelines:
            import warnings

            warnings.filterwarnings("ignore", category=UserWarning)
            warnings.filterwarnings("ignore", category=FutureWarning)
            import os

            os.environ.setdefault("PYTORCH_ENABLE_MPS_FALLBACK", "1")
            import torch
            from kokoro import KPipeline

            device = "mps" if torch.backends.mps.is_available() else "cpu"
            self._pipelines[lang] = KPipeline(lang_code=lang, repo_id="hexgrad/Kokoro-82M", device=device)
        return self._pipelines[lang]

    def synthesize(self, text: str, voice: str, speed: float) -> np.ndarray:
        pieces = []
        for result in self._pipeline(voice)(text, voice=voice, speed=speed, split_pattern=None):
            if result.audio is not None:
                pieces.append(np.asarray(result.audio, dtype=np.float32).reshape(-1))
        if not pieces:
            return np.zeros(0, dtype=np.float32)
        return np.concatenate(pieces)
