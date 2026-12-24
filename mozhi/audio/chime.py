"""Subtle optional audio chime cues for listening start / stop.

Synthesizes tiny soft harmonic tones using NumPy and plays them on a daemon
thread via SoundDevice so the keyboard hook and pipeline never block.
"""

from __future__ import annotations

import threading

import numpy as np


def _play_tone(freq_hz: float, duration_s: float = 0.065, gain: float = 0.07) -> None:
    def _run() -> None:
        try:
            import sounddevice as sd
            sr = 24000
            n = int(sr * duration_s)
            t = np.arange(n, dtype=np.float32) / sr
            # Smooth attack/decay envelope (no clicks or pops)
            env = np.sin(np.pi * t / duration_s) ** 1.4
            wave = (np.sin(2.0 * np.pi * freq_hz * t) + 0.25 * np.sin(4.0 * np.pi * freq_hz * t))
            wave = (wave * env * gain).astype(np.float32)
            sd.play(wave, samplerate=sr, blocking=False)
        except Exception:
            pass

    threading.Thread(target=_run, daemon=True, name="mozhi-chime").start()


def play_start_chime() -> None:
    _play_tone(620.0, duration_s=0.06, gain=0.06)


def play_stop_chime() -> None:
    _play_tone(460.0, duration_s=0.055, gain=0.05)


__all__ = ["play_start_chime", "play_stop_chime"]
