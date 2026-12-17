"""Streaming audio features for wake-word detection.

A port of openWakeWord's ``AudioFeatures`` streaming path (Apache-2.0,
https://github.com/dscripka/openWakeWord). It turns 16 kHz audio into one
96-number "speech embedding" every 80 ms, using two small ONNX models
shipped in ``resources/``: a mel spectrogram and Google's speech_embedding
model (Apache-2.0). Ported rather than imported because newer openWakeWord
releases no longer bundle these models.
"""

from __future__ import annotations

from collections import deque
from pathlib import Path

import numpy as np

RESOURCES = Path(__file__).parent / "resources"
SAMPLE_RATE = 16000
CHUNK = 1280  # 80 ms: one embedding per chunk
WINDOW = 16  # embeddings the classifier looks at (about 1.3 s)


def _session(path: Path):
    import onnxruntime as ort

    opts = ort.SessionOptions()
    opts.inter_op_num_threads = 1
    opts.intra_op_num_threads = 1
    return ort.InferenceSession(
        str(path), sess_options=opts, providers=["CPUExecutionProvider"]
    )


class StreamingFeatures:
    """Feed 16-bit audio in; read the latest embeddings out."""

    def __init__(self) -> None:
        self.melspec = _session(RESOURCES / "melspectrogram.onnx")
        self.embedding = _session(RESOURCES / "embedding_model.onnx")
        self.raw: deque[int] = deque(maxlen=SAMPLE_RATE * 10)
        self.mel = np.ones((76, 32), dtype=np.float32)
        self.pending = 0
        self.features = self.embed(np.zeros(SAMPLE_RATE * 10, dtype=np.int16))

    def _melspectrogram(self, x: np.ndarray) -> np.ndarray:
        out = self.melspec.run(None, {"input": x.astype(np.float32)[None, :]})[0]
        return np.squeeze(out) / 10 + 2

    def embed(self, audio: np.ndarray) -> np.ndarray:
        """Embeddings for a whole clip, shape (frames, 96)."""
        spec = self._melspectrogram(audio)
        windows = [
            spec[i : i + 76]
            for i in range(0, spec.shape[0], 8)
            if spec[i : i + 76].shape[0] == 76
        ]
        batch = np.asarray(windows, dtype=np.float32)[..., None]
        return self.embedding.run(None, {"input_1": batch})[0].squeeze()

    def __call__(self, chunk: np.ndarray) -> None:
        """Add audio (int16, ideally 1280 samples)."""
        self.raw.extend(chunk.tolist())
        self.pending += len(chunk)
        if self.pending < CHUNK:
            return
        recent = np.fromiter(self.raw, dtype=np.int16)[-self.pending - 160 * 3 :]
        self.mel = np.vstack((self.mel, self._melspectrogram(recent)))[-970:]
        for i in range(self.pending // CHUNK - 1, -1, -1):
            end = -8 * i if i else len(self.mel)
            window = self.mel[-76 + end : end].astype(np.float32)[None, :, :, None]
            if window.shape[1] == 76:
                emb = self.embedding.run(None, {"input_1": window})[0].squeeze()
                self.features = np.vstack((self.features, emb))
        self.pending = 0
        self.features = self.features[-120:]

    def window(self) -> np.ndarray:
        """The latest classifier input, shape (1, 16, 96)."""
        return self.features[-WINDOW:][None].astype(np.float32)
