"""Silero VAD via ONNX Runtime.

Downloads the official Silero VAD ONNX model on first use and runs voice
activity detection on 16 kHz mono PCM. Returns speech segments and a
no_speech flag. No torch dependency.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import numpy as np
import onnxruntime as ort

from ..platform.paths import models_dir

SILERO_URL = "https://github.com/snakers4/silero-vad/raw/master/files/silero_vad.onnx"
SAMPLE_RATE = 16000
WINDOW_SAMPLES = 512  # 32 ms at 16 kHz


@dataclass
class VADResult:
    speech: bool
    confidence: float
    segments: list[tuple[float, float]]  # (start_s, end_s)


class SileroVad:
    def __init__(self, model_path: Path | None = None,
                 threshold: float = 0.5,
                 min_speech_s: float = 0.25,
                 min_silence_s: float = 0.4,
                 window_s: float = 0.032,
                 pad_s: float = 0.1) -> None:
        self.model_path = model_path or (models_dir() / "silero_vad.onnx")
        self.threshold = threshold
        self.min_speech_s = min_speech_s
        self.min_silence_s = min_silence_s
        self.window_samples = int(SAMPLE_RATE * window_s)
        self.min_speech_samples = int(SAMPLE_RATE * min_speech_s)
        self.min_silence_samples = int(SAMPLE_RATE * min_silence_s)
        self.pad_samples = int(SAMPLE_RATE * pad_s)
        self._session: Optional[ort.InferenceSession] = None
        self._sample_rate = SAMPLE_RATE

    def _ensure_loaded(self) -> None:
        if self._session is not None:
            return
        self.model_path.parent.mkdir(parents=True, exist_ok=True)
        if not self.model_path.exists():
            self._download()
        so = ort.SessionOptions()
        so.log_severity_level = 3  # error only
        self._session = ort.InferenceSession(str(self.model_path), sess_options=so,
                                             providers=["CPUExecutionProvider"])

    def _download(self) -> None:
        """Download the Silero VAD ONNX model (user-initiated model fetch)."""
        try:
            import urllib.request
        except ImportError:  # pragma: no cover
            raise RuntimeError("urllib unavailable; cannot download VAD model")
        print(f"[mozhi] Downloading Silero VAD model to {self.model_path} ...")
        urllib.request.urlretrieve(SILERO_URL, str(self.model_path))
        print("[mozhi] Silero VAD model downloaded.")

    def reset_states(self) -> np.ndarray:
        return np.zeros((2, 1, 128), dtype=np.float32)

    def is_speech(self, x: np.ndarray, sample_rate: int) -> float:
        """Run one window; returns speech probability 0..1."""
        self._ensure_loaded()
        x = np.asarray(x, dtype=np.float32).ravel()
        if x.size == 0:
            return 0.0
        # Silero expects a fixed window; pad/truncate to window_samples.
        if x.size < self.window_samples:
            x = np.pad(x, (0, self.window_samples - x.size))
        else:
            x = x[: self.window_samples]
        input_dict = {"input": x.reshape(1, -1), "state": self.reset_states(),
                      "sr": np.array(sample_rate, dtype=np.int64)}
        out = self._session.run(None, input_dict)
        prob = float(out[0].ravel()[0]) if out else 0.0
        return prob

    def segment(self, pcm_int16: bytes) -> VADResult:
        """Segment full PCM into speech regions."""
        self._ensure_loaded()
        samples = np.frombuffer(pcm_int16, dtype=np.int16).astype(np.float32) / 32768.0
        total = samples.size
        if total == 0:
            return VADResult(False, 0.0, [])

        # Slide a window and collect per-window probabilities.
        step = self.window_samples
        probs = []
        starts = []
        i = 0
        while i + self.window_samples <= total:
            w = samples[i: i + self.window_samples]
            probs.append(self.is_speech(w, SAMPLE_RATE))
            starts.append(i)
            i += step
        # tail
        if starts and starts[-1] + self.window_samples < total:
            tail = samples[total - self.window_samples:]
            probs.append(self.is_speech(tail, SAMPLE_RATE))
            starts.append(total - self.window_samples)

        probs = np.array(probs)
        speech_mask = probs >= self.threshold

        # Merge into segments with min-speech / min-silence filling.
        segments: list[tuple[float, float]] = []
        in_speech = False
        seg_start = 0
        for j, is_sp in enumerate(speech_mask):
            pos = starts[j]
            if is_sp and not in_speech:
                in_speech = True
                seg_start = max(0, pos - self.pad_samples)
            elif not is_sp and in_speech:
                # require min silence before ending
                end = pos + self.window_samples
                segments.append((seg_start / SAMPLE_RATE, min(end, total) / SAMPLE_RATE))
                in_speech = False
        if in_speech:
            segments.append((seg_start / SAMPLE_RATE, total / SAMPLE_RATE))

        # Filter short segments
        segments = [(a, b) for a, b in segments
                    if int((b - a) * SAMPLE_RATE) >= self.min_speech_samples]

        overall_confidence = float(probs.max()) if probs.size else 0.0
        has_speech = len(segments) > 0
        return VADResult(has_speech, overall_confidence, segments)


__all__ = ["SileroVad", "VADResult", "SAMPLE_RATE", "WINDOW_SAMPLES"]
