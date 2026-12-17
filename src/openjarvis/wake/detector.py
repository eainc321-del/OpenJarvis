"""Spot "Hey Alfred" in a live 16 kHz audio stream, and double-check it."""

from __future__ import annotations

import logging
import re
from collections import deque
from pathlib import Path
from typing import Optional

import numpy as np

from openjarvis.wake.features import (
    CHUNK,
    RESOURCES,
    SAMPLE_RATE,
    StreamingFeatures,
    _session,
)

logger = logging.getLogger(__name__)

MODEL = RESOURCES / "hey_alfred.onnx"

# Whisper's spellings of "Alfred" (and close mishearings worth accepting).
_ALFRED = re.compile(
    r"\b(alfred|alfrid|alfret|elfred|al fred|all fred|alfried|alford|alf red)\b",
    re.I,
)


def sensitivity_to_threshold(sensitivity: float) -> float:
    """Map the 0–1 "sensitivity" setting to a detector score threshold.

    Higher sensitivity means a lower threshold: it wakes more easily, and
    false starts become more likely.
    """
    s = min(1.0, max(0.0, sensitivity))
    return round(0.8 - 0.6 * s, 3)  # 0 → 0.8, 0.5 → 0.5, 1 → 0.2


class WakeDetector:
    """Scores each 80 ms of audio for "Hey Alfred"."""

    def __init__(self, model_path: Path = MODEL) -> None:
        self.features = StreamingFeatures()
        self.model = _session(model_path)
        self.input = self.model.get_inputs()[0].name
        # Recent audio, for the double-check.
        self.audio: deque[np.ndarray] = deque(maxlen=int(3 * SAMPLE_RATE / CHUNK))

    def __call__(self, chunk: np.ndarray) -> float:
        self.audio.append(chunk)
        self.features(chunk)
        out = self.model.run(None, {self.input: self.features.window()})[0]
        return float(np.asarray(out).reshape(-1)[0])

    def recent_audio(self, seconds: float = 2.2) -> np.ndarray:
        audio = (
            np.concatenate(list(self.audio)) if self.audio else np.zeros(0, np.int16)
        )
        return audio[-int(seconds * SAMPLE_RATE) :]

    def reset(self) -> None:
        """Forget recent audio, e.g. after waking, so one phrase can't fire twice."""
        self.audio.clear()
        silence = np.zeros(CHUNK, dtype=np.int16)
        for _ in range(16):
            self.features(silence)


class Verifier:
    """Confirms a detection by transcribing it on this computer."""

    def __init__(self, model_size: str = "base.en") -> None:
        self.model_size = model_size
        self._model = None

    def _load(self):
        if self._model is None:
            from faster_whisper import WhisperModel

            self._model = WhisperModel(
                self.model_size, device="cpu", compute_type="int8"
            )
        return self._model

    def warm_up(self) -> None:
        try:
            self._load()
        except Exception:  # noqa: BLE001 - check() reports it later
            logger.debug("Whisper isn't available for the double-check")

    def check(self, audio: np.ndarray) -> tuple[Optional[bool], str]:
        """True if the name was heard, False if not, None if we can't tell."""
        try:
            model = self._load()
            segments, _ = model.transcribe(
                audio.astype(np.float32) / 32768.0,
                language="en",
                beam_size=1,
                vad_filter=False,
                # No prompt: hinting the name would make Whisper "hear" it.
            )
            text = " ".join(s.text for s in segments).strip()
        except Exception:
            logger.warning("Wake-word double-check unavailable", exc_info=True)
            return None, ""
        return bool(_ALFRED.search(text)), text
