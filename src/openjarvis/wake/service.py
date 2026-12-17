"""The background listener: hear "Hey Alfred", then wake the assistant."""

from __future__ import annotations

import logging
import queue
import threading
import time
from dataclasses import dataclass, field
from typing import Callable, Optional

import numpy as np

from openjarvis.wake import launcher
from openjarvis.wake.detector import Verifier, WakeDetector, sensitivity_to_threshold
from openjarvis.wake.features import CHUNK, SAMPLE_RATE

logger = logging.getLogger(__name__)

COOLDOWN = 4.0  # seconds after waking before listening again
# The detector fires just before "…fred" ends; let this many more 80 ms chunks
# arrive so the double-check hears the whole name.
SETTLE_CHUNKS = 5
SETTINGS_EVERY = 3.0


@dataclass
class State:
    paused: bool = False  # paused from the tray menu
    enabled: bool = True  # the Wake word setting
    busy: bool = False  # a voice conversation is running
    sensitivity: float = 0.5
    name: str = "Alfred"
    last_score: float = 0.0
    listeners: list[Callable[[str], None]] = field(default_factory=list)

    @property
    def listening(self) -> bool:
        return self.enabled and not self.paused and not self.busy

    def status(self) -> str:
        if self.paused:
            return "Paused"
        if not self.enabled:
            return "Off in settings"
        if self.busy:
            return "In a conversation"
        return f"Listening for “Hey {self.name}”"


class WakeService:
    def __init__(
        self,
        detector: Optional[WakeDetector] = None,
        verifier: Optional[Verifier] = None,
        on_wake: Optional[Callable[[], None]] = None,
        chime: bool = True,
        settle_chunks: int = SETTLE_CHUNKS,
    ) -> None:
        self.detector = detector or WakeDetector()
        self.verifier = verifier or Verifier()
        self.state = State()
        self.on_wake = on_wake or (lambda: launcher.wake_up(self.state.name))
        self.chime = chime
        self.audio: "queue.Queue[np.ndarray]" = queue.Queue(maxsize=200)
        self.stop_event = threading.Event()
        self._cooldown_until = 0.0
        self._last_settings = 0.0
        self.settle_chunks = settle_chunks
        self._settle = 0  # chunks still to wait before the double-check
        self._peak = 0.0

    # -- settings ------------------------------------------------------------

    def refresh_settings(self, force: bool = False) -> None:
        now = time.monotonic()
        if not force and now - self._last_settings < SETTINGS_EVERY:
            return
        self._last_settings = now
        try:
            s = launcher.settings()
        except Exception:
            logger.debug("Couldn't read wake settings", exc_info=True)
            return
        self.state.enabled = bool(s.get("enabled", True))
        self.state.busy = bool(s.get("busy", False))
        self.state.sensitivity = float(s.get("sensitivity", 0.5))
        self.state.name = str(s.get("assistant_name") or "Alfred")
        launcher.heartbeat()

    # -- detection -----------------------------------------------------------

    def process(self, chunk: np.ndarray) -> bool:
        """Score one 80 ms chunk; returns True when the assistant was woken."""
        score = self.detector(chunk)
        self.state.last_score = score
        if not self.state.listening or time.monotonic() < self._cooldown_until:
            self._settle = 0
            return False
        if self._settle:
            self._peak = max(self._peak, score)
            self._settle -= 1
            if self._settle:
                return False
            score = self._peak
        elif score < sensitivity_to_threshold(self.state.sensitivity):
            return False
        elif self.settle_chunks:
            self._settle, self._peak = self.settle_chunks, score
            return False
        heard, text = self.verifier.check(self.detector.recent_audio(2.6))
        logger.info("Wake score %.2f, double-check %s (%r)", score, heard, text)
        # The double-check has the last word. Only if it can't run at all
        # (heard is None: Whisper not installed) does the score alone decide.
        if heard is False:
            self._cooldown_until = time.monotonic() + 1.0
            return False
        self._cooldown_until = time.monotonic() + COOLDOWN
        self.detector.reset()
        self.wake()
        return True

    def wake(self) -> None:
        if self.chime:
            from openjarvis.wake.chime import play_chime

            play_chime()
        threading.Thread(target=self.on_wake, name="wake-up", daemon=True).start()

    # -- microphone ----------------------------------------------------------

    def run(self) -> None:
        """Listen until stopped. Reopens the microphone if it disappears."""
        import sounddevice as sd

        def callback(indata, frames, _time, status):  # noqa: ANN001
            if status:
                logger.debug("Microphone: %s", status)
            try:
                self.audio.put_nowait(indata[:, 0].copy())
            except queue.Full:
                pass  # we're behind; drop audio rather than lag

        # Load the double-check now, not on the first "Hey Alfred" (saves ~2 s).
        threading.Thread(target=self.verifier.warm_up, daemon=True).start()
        self.refresh_settings(force=True)
        while not self.stop_event.is_set():
            try:
                with sd.InputStream(
                    samplerate=SAMPLE_RATE,
                    channels=1,
                    dtype="int16",
                    blocksize=CHUNK,
                    callback=callback,
                ):
                    logger.info("Listening for the wake word")
                    while not self.stop_event.is_set():
                        self.refresh_settings()
                        try:
                            chunk = self.audio.get(timeout=0.5)
                        except queue.Empty:
                            continue
                        self.process(chunk)
            except Exception:
                logger.warning(
                    "Microphone unavailable; retrying shortly", exc_info=True
                )
                self.stop_event.wait(5.0)

    def stop(self) -> None:
        self.stop_event.set()
