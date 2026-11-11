"""Measure Kokoro speed on this machine: python scripts/benchmark_tts.py [words]"""

import sys
import time

from audiobook.chunk import split_into_chunks
from audiobook.tts import KokoroEngine

PARA = ("The rain had not stopped for three days, and the river beneath the old stone bridge "
        "ran high and brown. Martha pulled her coat tighter and wondered, not for the first time, "
        "whether she had made a terrible mistake. ")


def main() -> None:
    words = int(sys.argv[1]) if len(sys.argv) > 1 else 2000
    reps = max(1, words // len(PARA.split()))
    text = "\n\n".join([PARA] * reps)
    engine = KokoroEngine()
    engine.synthesize("Warm up.", "af_heart", 1.0)
    start = time.perf_counter()
    samples = sum(len(engine.synthesize(c.text, "af_heart", 1.0)) for c in split_into_chunks(text))
    elapsed = time.perf_counter() - start
    audio = samples / engine.sample_rate
    n = len(text.split())
    print(f"{n} words -> {audio/60:.1f} min audio in {elapsed:.1f}s "
          f"(x{audio/elapsed:.1f} realtime); 90k-word novel ~ {elapsed * 90000 / n / 60:.0f} min")


if __name__ == "__main__":
    main()
