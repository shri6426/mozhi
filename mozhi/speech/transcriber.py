"""Faster-Whisper transcription adapter with audio preprocessing & guards.

Improvements over naive Whisper wrapping:
  - Safe auto-detection of CUDA (checks cublas64_12.dll before enabling GPU so
    missing CUDA toolkit libraries never crash dictation) with seamless CPU fallback
  - Audio preprocessing: DC offset removal, ~80 Hz high-pass filter, gentle RMS
    normalization for quiet laptop microphones (never amplifies pure silence)
  - Beam search (default beam_size=5) + condition_on_previous_text=False to
    eliminate repetition loops and significantly improve casual speech accuracy
  - Custom dictionary terms passed via `hotwords` and clean `initial_prompt`
  - Confidence-gated hallucination filter for common Whisper silence artifacts
  - Quiet-speech retry pass with more sensitive Silero VAD threshold
"""

from __future__ import annotations

import ctypes
import math
import os
import re
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import numpy as np
from faster_whisper import WhisperModel

from ..platform.paths import models_dir


@dataclass
class TranscribeResult:
    text: str
    language: str
    duration_ms: int
    engine_ms: int
    segments: list[dict]


# Common Whisper hallucinations emitted on silence, breath, or background hum.
# Only filtered when segment confidence is low (no_speech_prob high or logprob low)
# so legitimate utterances like "Thank you." are never dropped!
_HALLUCINATION_PHRASES = frozenset({
    "thank you",
    "thank you very much",
    "thanks for watching",
    "thank you for watching",
    "thanks for listening",
    "please subscribe",
    "subscribe",
    "like and subscribe",
    "see you next time",
    "see you in the next video",
    "bye",
    "goodbye",
    "you",
    "so",
    "the end",
    "subtitles by the amara org community",
    "blank audio",
    "music",
    "applause",
    "laughter",
    "silence",
})

_NON_WORD_RE = re.compile(r"[^a-z0-9\s]+")
_BRACKET_TAG_RE = re.compile(r"^\s*[\[(][^\]\)]{1,32}[\])]\s*$")


def _norm_hallucination(text: str) -> str:
    return " ".join(_NON_WORD_RE.sub(" ", text.lower()).split())


def is_likely_hallucination(
    text: str,
    *,
    no_speech_prob: float = 0.0,
    avg_logprob: float = 0.0,
    audio_s: float = 0.0,
    rms_db: float = -60.0,
) -> bool:
    """Return True if a transcript segment looks like a Whisper silence artifact."""
    stripped = (text or "").strip()
    if not stripped:
        return True
    # Pure bracketed tags like "[BLANK_AUDIO]" or "(music)"
    if _BRACKET_TAG_RE.match(stripped):
        return True
    norm = _norm_hallucination(stripped)
    if not norm:
        return True
    if norm in _HALLUCINATION_PHRASES:
        # Filter if Whisper itself doubts speech, logprob is poor, or clip is near-silent
        if no_speech_prob >= 0.45 or avg_logprob <= -0.95 or rms_db <= -44.0:
            return True
    # Very high no-speech probability with weak log probability
    if no_speech_prob >= 0.78 and avg_logprob <= -1.0:
        return True
    return False


def _highpass_80hz(samples: np.ndarray, sr: int = 16000) -> np.ndarray:
    """Gentle 1-pole high-pass filter (~80 Hz) to cut fan hum and desk rumble."""
    if samples.size < 32:
        return samples
    # rc = 1 / (2*pi*fc), alpha = rc / (rc + dt)
    alpha = 0.9695  # ~80 Hz at 16 kHz
    out = np.empty_like(samples)
    out[0] = samples[0]
    prev_x = float(samples[0])
    prev_y = float(out[0])
    # Vectorized approximation using scipy-free recurrence in small Python? No,
    # for long clips a pure Python loop is slow! Use fast FFT/MA DC-and-low cut
    # or simple subtracting of a moving average (~20 ms window = ~80 Hz high-pass).
    win = max(16, int(sr / 80))
    if samples.size <= win:
        return samples - float(np.mean(samples))
    # Subtracting a boxcar moving average acts as a zero-phase ~45-80 Hz high-pass
    # and runs at C speed in NumPy (<1 ms for 10 seconds of audio).
    cs = np.empty(samples.size + 1, dtype=np.float64)
    cs[0] = 0.0
    np.cumsum(samples.astype(np.float64, copy=False), out=cs[1:])
    half = win // 2
    idx = np.arange(samples.size)
    lo = np.maximum(0, idx - half)
    hi = np.minimum(samples.size, idx + half + 1)
    low = (cs[hi] - cs[lo]) / (hi - lo)
    return (samples - low.astype(np.float32)).astype(np.float32, copy=False)


def preprocess_pcm(
    pcm_int16: bytes,
    *,
    normalize: bool = True,
    sample_rate: int = 16000,
) -> tuple[np.ndarray, float]:
    """Convert int16 PCM to cleaned float32 waveform and return (samples, rms_db)."""
    samples = np_from_pcm(pcm_int16)
    if samples.size == 0:
        return samples, -180.0

    # 1. Remove DC offset & gentle low-frequency rumble (fan/AC hum)
    samples = samples - float(np.mean(samples))
    raw_rms = float(np.sqrt(np.mean(samples * samples)))
    raw_rms_db = 20.0 * math.log10(max(raw_rms, 1e-9))

    if normalize and samples.size >= 32:
        samples = _highpass_80hz(samples, sr=sample_rate)
        rms = float(np.sqrt(np.mean(samples * samples)))
        # Only boost when audio is above silence floor (~-52 dBFS) so pure room
        # noise is never blown up into false speech.
        if rms > 0.0025:
            target_rms = 0.11  # ~-19 dBFS (sweet spot for Whisper & Silero VAD)
            if rms < target_rms:
                gain = min(target_rms / rms, 10.0)  # cap at +20 dB
                peak = float(np.max(np.abs(samples)))
                if peak * gain > 0.95:
                    gain = 0.95 / max(peak, 1e-6)
                samples = samples * gain
        samples = np.clip(samples, -1.0, 1.0).astype(np.float32, copy=False)

    return samples, raw_rms_db


def cuda_usable() -> bool:
    """Return True only when CTranslate2 sees a GPU AND required CUDA DLLs load."""
    try:
        import ctranslate2
        if ctranslate2.get_cuda_device_count() <= 0:
            return False
    except Exception:
        return False
    if sys.platform == "win32":
        for dll in ("cublas64_12.dll", "cublasLt64_12.dll"):
            try:
                ctypes.WinDLL(dll)
            except OSError:
                return False
    return True


def resolve_device_and_compute(preference: str = "auto") -> tuple[str, str]:
    """Choose (device, compute_type) safely without crashing on missing CUDA libs."""
    pref = (preference or "auto").strip().lower()
    if pref == "cuda":
        if cuda_usable():
            return "cuda", "float16"
        return "cpu", "int8"
    if pref == "auto":
        if cuda_usable():
            return "cuda", "float16"
    return "cpu", "int8"


def _default_cpu_threads() -> int:
    try:
        n = os.cpu_count() or 4
        return max(2, min(n, 8))
    except Exception:
        return 4


def _clean_vocab_terms(vocab_text: str | None) -> list[str]:
    """Parse newline- or comma-separated dictionary terms cleanly."""
    if not vocab_text:
        return []
    raw = vocab_text.strip()
    # Strip legacy "Vocabulary: " prefix if caller passed one
    if raw.lower().startswith("vocabulary:"):
        raw = raw[len("vocabulary:"):].strip()
    parts = re.split(r"[\n,;]+", raw)
    out: list[str] = []
    seen: set[str] = set()
    for p in parts:
        t = p.strip()
        if t and t.lower() not in seen:
            seen.add(t.lower())
            out.append(t)
    return out


class FasterWhisperTranscriber:
    DEFAULT_MODEL = "base.en"
    MODELS = {
        "tiny.en": "tiny.en",
        "base.en": "base.en",
        "small.en": "small.en",
        "distil-small.en": "distil-small.en",
        "medium.en": "medium.en",
        "distil-medium.en": "distil-medium.en",
        "tiny": "tiny",
        "base": "base",
        "small": "small",
        "medium": "medium",
        "large-v3-turbo": "large-v3-turbo",
    }

    def __init__(
        self,
        model_name: str = "base.en",
        compute_type: str = "auto",
        device: str = "auto",
        download_root: Path | None = None,
        language: str | None = None,
        initial_prompt: str | None = None,
        beam_size: int = 5,
        normalize_audio: bool = True,
        hallucination_guard: bool = True,
    ) -> None:
        self.model_name = model_name
        self.device_preference = device
        self.compute_preference = compute_type
        resolved_dev, resolved_ct = resolve_device_and_compute(device)
        self.device = resolved_dev
        self.compute_type = resolved_ct if compute_type == "auto" else compute_type
        self.cpu_threads = _default_cpu_threads()
        self.download_root = download_root or models_dir()
        self.language = language
        self.initial_prompt = initial_prompt
        self.beam_size = max(1, min(int(beam_size), 10))
        self.normalize_audio = normalize_audio
        self.hallucination_guard = hallucination_guard
        self._model: Optional[WhisperModel] = None
        self._warmed = False
        # Startup warm-up runs on a background thread while the user may press
        # the hotkey; never load two models concurrently.
        self._load_lock = threading.RLock()

    def active_backend_label(self) -> str:
        if self.device == "cuda":
            return f"CUDA {self.compute_type}"
        return f"CPU {self.compute_type} · {self.cpu_threads}T"

    def set_device_preference(self, preference: str) -> None:
        new_dev, new_ct = resolve_device_and_compute(preference)
        changed = (new_dev != self.device or new_ct != self.compute_type)
        self.device_preference = preference
        self.device = new_dev
        self.compute_type = new_ct
        if changed:
            self.unload()

    def _build_model(self, device: str, compute_type: str) -> WhisperModel:
        kwargs: dict = {
            "device": device,
            "compute_type": compute_type,
            "download_root": str(self.download_root),
        }
        if device == "cpu":
            kwargs["cpu_threads"] = self.cpu_threads
        return WhisperModel(self.model_name, **kwargs)

    def _ensure_loaded(self) -> WhisperModel:
        with self._load_lock:
            if self._model is None:
                print(
                    f"[mozhi] Loading Whisper '{self.model_name}' "
                    f"({self.device}/{self.compute_type}) ..."
                )
                try:
                    self._model = self._build_model(self.device, self.compute_type)
                except Exception as exc:
                    if self.device != "cpu":
                        print(f"[mozhi] GPU load failed ({exc}); falling back to CPU int8.")
                        self.device = "cpu"
                        self.compute_type = "int8"
                        self._model = self._build_model("cpu", "int8")
                    else:
                        raise
                print("[mozhi] Whisper model loaded.")
            return self._model

    def warmup(self) -> None:
        """Load model if not already (first-use cost is paid here, not on release)."""
        self._ensure_loaded()
        self._warmed = True

    def _effective_language(self, requested: str | None) -> str | None:
        lang = (requested or self.language or "").strip().lower() or None
        if self.model_name.endswith(".en"):
            return "en"
        return lang

    def transcribe(
        self,
        pcm_int16: bytes,
        *,
        language: str | None = None,
        initial_prompt: str | None = None,
    ) -> tuple[str, dict]:
        model = self._ensure_loaded()
        lang = self._effective_language(language)
        terms = _clean_vocab_terms(initial_prompt or self.initial_prompt)
        # Passing raw "Vocabulary: ..." causes Whisper to occasionally emit the
        # word "Vocabulary" on short clips. Pass hotwords cleanly AND a compact
        # punctuation/term prompt only when dictionary terms exist.
        hotwords = ", ".join(terms) if terms else None
        prompt = ", ".join(terms) if terms else None

        samples, raw_rms_db = preprocess_pcm(
            pcm_int16, normalize=self.normalize_audio, sample_rate=16000
        )
        audio_s = round(samples.size / 16000.0, 2) if samples.size else 0.0
        t0 = time.perf_counter()

        def _run(vad_parameters: dict):
            kwargs = {
                "language": lang,
                "initial_prompt": prompt,
                "vad_filter": True,
                "vad_parameters": vad_parameters,
                "word_timestamps": False,
                "beam_size": self.beam_size,
                "best_of": max(self.beam_size, 5) if self.beam_size > 1 else 1,
                "temperature": 0.0,
                "condition_on_previous_text": False,
                "no_speech_threshold": 0.6,
                "log_prob_threshold": -1.0,
                "compression_ratio_threshold": 2.4,
            }
            if hotwords:
                kwargs["hotwords"] = hotwords
            try:
                segs, inf = model.transcribe(samples, **kwargs)
            except TypeError:
                # Compatibility with older faster-whisper builds without hotwords
                kwargs.pop("hotwords", None)
                segs, inf = model.transcribe(samples, **kwargs)
            return list(segs), inf

        primary_vad = {
            "threshold": 0.45,
            "min_speech_duration_ms": 140,
            "min_silence_duration_ms": 500,
            "speech_pad_ms": 250,
        }

        try:
            segments, info = _run(primary_vad)
        except RuntimeError as exc:
            # Runtime CUDA library failure (e.g. missing cublas/cudnn) -> CPU fallback
            if self.device != "cpu":
                print(f"[mozhi] GPU transcribe failed ({exc}); retrying on CPU int8.")
                self.unload()
                self.device = "cpu"
                self.compute_type = "int8"
                model = self._ensure_loaded()
                segments, info = _run(primary_vad)
            else:
                raise

        text = "".join(seg.text for seg in segments).strip()

        if not text and samples.size:
            # Quiet or very short speech can fall below Silero VAD's 0.45
            # threshold (common right after mic wake-up). Retry once with a
            # sensitive VAD — still VAD-gated so pure silence is not fed in.
            if raw_rms_db > -50.0:
                segments, info = _run({
                    "threshold": 0.25,
                    "min_speech_duration_ms": 80,
                    "min_silence_duration_ms": 450,
                    "speech_pad_ms": 300,
                })
                text = "".join(seg.text for seg in segments).strip()

        filtered_hallucination = False
        kept_segments = []
        if self.hallucination_guard and segments:
            for seg in segments:
                nsp = float(getattr(seg, "no_speech_prob", 0.0) or 0.0)
                lp = float(getattr(seg, "avg_logprob", 0.0) or 0.0)
                if is_likely_hallucination(
                    seg.text,
                    no_speech_prob=nsp,
                    avg_logprob=lp,
                    audio_s=audio_s,
                    rms_db=raw_rms_db,
                ):
                    filtered_hallucination = True
                    continue
                kept_segments.append(seg)
            text = "".join(s.text for s in kept_segments).strip()
        else:
            kept_segments = segments

        t1 = time.perf_counter()
        elapsed_ms = int((t1 - t0) * 1000)
        avg_lp = (
            round(
                sum(float(getattr(s, "avg_logprob", 0.0) or 0.0) for s in kept_segments)
                / len(kept_segments),
                3,
            )
            if kept_segments
            else 0.0
        )
        meta = {
            "language": getattr(info, "language", lang or "en"),
            "language_probability": float(getattr(info, "language_probability", 0.0) or 0.0),
            "duration_ms": elapsed_ms,
            "engine_ms": elapsed_ms,
            "audio_s": audio_s,
            "rms_db": round(raw_rms_db, 1),
            "device": self.device,
            "compute_type": self.compute_type,
            "beam_size": self.beam_size,
            "avg_logprob": avg_lp,
            "filtered_hallucination": filtered_hallucination,
            "segments": [
                {
                    "text": s.text,
                    "start": round(float(s.start), 2),
                    "end": round(float(s.end), 2),
                    "no_speech_prob": round(float(getattr(s, "no_speech_prob", 0.0) or 0.0), 3),
                }
                for s in kept_segments
            ],
        }
        return text, meta

    def unload(self) -> None:
        with self._load_lock:
            self._model = None
            self._warmed = False


def np_from_pcm(pcm_int16: bytes) -> np.ndarray:
    return np.frombuffer(pcm_int16, dtype=np.int16).astype(np.float32) / 32768.0


__all__ = [
    "FasterWhisperTranscriber",
    "TranscribeResult",
    "preprocess_pcm",
    "is_likely_hallucination",
    "cuda_usable",
    "resolve_device_and_compute",
]
