"""A soft two-note chime that says "I heard you"."""

from __future__ import annotations

import logging

import numpy as np

logger = logging.getLogger(__name__)

RATE = 24000


def chime_samples() -> np.ndarray:
    out = []
    for freq, length in ((660.0, 0.11), (990.0, 0.22)):
        t = np.arange(int(RATE * length)) / RATE
        tone = np.sin(2 * np.pi * freq * t) + 0.25 * np.sin(4 * np.pi * freq * t)
        envelope = np.minimum(1.0, t / 0.01) * np.exp(-t * 9)
        out.append(tone * envelope)
    return (np.concatenate(out) * 0.18).astype(np.float32)


def play_chime() -> None:
    try:
        import sounddevice as sd

        sd.play(chime_samples(), RATE)
    except Exception:
        logger.debug("Couldn't play the chime", exc_info=True)
