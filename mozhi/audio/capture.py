"""Audio capture via SoundDevice.

Opens the selected input device on activation, reads mono PCM, applies
anti-aliased low-pass resampling to 16 kHz when the device refuses 16 kHz
(e.g. WASAPI at 48 kHz), and stops on release/cancel. Never always-on.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass

import numpy as np
import sounddevice as sd


@dataclass
class AudioClip:
    pcm_int16: bytes
    sample_rate: int
    duration_s: float
    device_index: int | None


def _lowpass_fir_kernel(cutoff_ratio: float, num_taps: int = 31) -> np.ndarray:
    """Blackman-windowed sinc low-pass filter kernel (pure NumPy)."""
    n = np.arange(num_taps, dtype=np.float64) - (num_taps - 1) / 2.0
    # cutoff_ratio is normalized cutoff (fc / fs), e.g. 0.45 * (dst / src)
    h = np.sinc(2.0 * cutoff_ratio * n)
    w = np.blackman(num_taps)
    kernel = h * w
    s = float(kernel.sum())
    if s != 0.0:
        kernel /= s
    return kernel


def resample_mono_or_multi(pcm_float: np.ndarray, src_rate: int, dst_rate: int) -> np.ndarray:
    """Anti-aliased resample from src_rate to dst_rate (pure NumPy).

    Handles both 1D mono and 2D (frames, channels) arrays.
    """
    arr = np.asarray(pcm_float, dtype=np.float32)
    squeeze = arr.ndim == 1
    if squeeze:
        arr = arr[:, None]
    n_in = arr.shape[0]
    if src_rate == dst_rate or n_in < 2:
        return arr[:, 0] if squeeze else arr

    # Downsampling: apply a gentle low-pass FIR filter before decimation/interp
    # so high-frequency energy doesn't fold back onto speech formants/consonants.
    work = arr.astype(np.float64, copy=False)
    if dst_rate < src_rate and n_in >= 32:
        ratio = dst_rate / float(src_rate)
        cutoff = 0.45 * ratio
        taps = min(31, (n_in // 4) | 1)
        if taps >= 5:
            kernel = _lowpass_fir_kernel(cutoff, num_taps=taps)
            filtered = np.empty_like(work)
            for c in range(work.shape[1]):
                filtered[:, c] = np.convolve(work[:, c], kernel, mode="same")
            work = filtered

    n_out = max(1, int(round(n_in * dst_rate / src_rate)))
    x_old = np.arange(n_in, dtype=np.float64)
    x_new = np.linspace(0.0, n_in - 1, n_out)
    chans = [np.interp(x_new, x_old, work[:, c]) for c in range(work.shape[1])]
    out = np.stack(chans, axis=1).astype(np.float32)
    return out[:, 0] if squeeze else out


class AudioCapture:
    def __init__(
        self,
        sample_rate: int = 16000,
        channels: int = 1,
        device: int | str | None = None,
        block_ms: int = 20,
        max_buffer_s: float = 300.0,
    ) -> None:
        self.sample_rate = sample_rate
        self.channels = channels
        self.device = device
        self.block_ms = block_ms
        self.max_buffer_s = max_buffer_s
        self._stream: sd.InputStream | None = None
        self._lock = threading.Lock()
        self._frames: list[np.ndarray] = []
        self._total_samples: int = 0
        # Samples dropped from the front by the buffer cap, and the absolute
        # length of the last recording. Live transcription uses both to map
        # "already transcribed up to here" onto the audio stop() returns.
        self._dropped_samples: int = 0
        self._last_total: int = 0
        self._level = 0.0
        self._peak = 0.0
        self._active = False
        # Rate the stream is actually opened at (differs from sample_rate when
        # the device cannot do 16 kHz and we resample at stop()).
        self._capture_rate = sample_rate

    def _callback(self, indata, frames, time_info, status):
        if status:
            # Underflows are common on the first block; keep recording.
            pass
        if not self._active:
            return
        data = np.asarray(indata, dtype=np.float32).copy()
        rms = float(np.sqrt(np.mean(data ** 2))) if data.size else 0.0
        peak = float(np.max(np.abs(data))) if data.size else 0.0
        with self._lock:
            self._level = min(rms, 1.0)
            self._peak = max(self._peak, min(peak, 1.0))
            self._frames.append(data)
            self._total_samples += data.shape[0]
            # Sample-accurate cap matching max_buffer_s (aligned to soft_limit_s)
            rate = self._capture_rate or self.sample_rate
            max_samples = int(rate * self.max_buffer_s)
            while self._total_samples > max_samples and len(self._frames) > 1:
                dropped = self._frames.pop(0)
                self._total_samples -= dropped.shape[0]
                self._dropped_samples += dropped.shape[0]

    def _open(self, rate: int) -> sd.InputStream:
        blocksize = int(rate * self.block_ms / 1000)
        return sd.InputStream(
            samplerate=rate,
            channels=self.channels,
            dtype="float32",
            device=self.device,
            blocksize=blocksize,
            callback=self._callback,
        )

    def _native_rate(self) -> int:
        try:
            if self.device is None:
                d = sd.query_devices(kind="input")
            else:
                d = sd.query_devices(self.device)
            return int(round(float(d.get("default_samplerate", 0) or 0)))
        except Exception:
            return 0

    def start(self) -> None:
        with self._lock:
            self._frames = []
            self._total_samples = 0
            self._dropped_samples = 0
            self._last_total = 0
            self._level = 0.0
            self._peak = 0.0
            self._active = True
        self._capture_rate = self.sample_rate
        try:
            stream = self._open(self.sample_rate)
        except Exception:
            # Some devices (WASAPI / WDM-KS at 48 kHz) reject 16 kHz with
            # "Invalid sample rate". Open at the device's native rate instead
            # and downsample to 16 kHz in stop().
            native = self._native_rate()
            if not native or native == self.sample_rate:
                with self._lock:
                    self._active = False
                raise
            self._capture_rate = native
            try:
                stream = self._open(native)
            except Exception:
                with self._lock:
                    self._active = False
                raise
        self._stream = stream
        try:
            self._stream.start()
        except Exception:
            try:
                self._stream.close()
            except Exception:
                pass
            self._stream = None
            with self._lock:
                self._active = False
            raise

    def _resample_to_16k(self, pcm_float: np.ndarray) -> np.ndarray:
        """Anti-aliased resample from _capture_rate to sample_rate."""
        return resample_mono_or_multi(pcm_float, self._capture_rate, self.sample_rate)

    def stop(self) -> bytes:
        # Tear the stream down BEFORE marking inactive so blocks still in
        # flight are flushed into _frames; otherwise releasing the hotkey clips
        # the last ~40-120 ms (often the end of the final word).
        stream, self._stream = self._stream, None
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception:
                pass
        with self._lock:
            self._active = False
            frames = list(self._frames)
            self._last_total = self._dropped_samples + self._total_samples
            self._frames = []
            self._total_samples = 0
            self._level = 0.0
        return self._frames_to_pcm(frames)

    # ------------------------------------------------------------ live access
    @property
    def capture_rate(self) -> int:
        """Rate the stream runs at; positions below count samples at this rate."""
        return int(self._capture_rate or self.sample_rate)

    @property
    def last_total(self) -> int:
        """Absolute length, in capture-rate samples, of the last stopped recording."""
        return self._last_total

    def read_from(self, start: int) -> tuple[bytes, int]:
        """Return (16 kHz int16 PCM, absolute end) for audio after `start`.

        Non-destructive: stop() still returns the whole recording, so live
        transcription can fail at any point without losing speech.
        """
        with self._lock:
            end = self._dropped_samples + self._total_samples
            need = end - max(int(start), self._dropped_samples)
            tail: list[np.ndarray] = []
            for block in reversed(self._frames):
                if need <= 0:
                    break
                tail.append(block if block.shape[0] <= need else block[-need:])
                need -= block.shape[0]
        tail.reverse()
        return self._frames_to_pcm(tail), end

    def _frames_to_pcm(self, frames: list[np.ndarray]) -> bytes:
        if not frames:
            return b""
        pcm_float = np.concatenate(frames, axis=0)
        # Ensure mono mixdown if a driver delivered multi-channel audio.
        if pcm_float.ndim == 2 and pcm_float.shape[1] > 1:
            pcm_float = pcm_float.mean(axis=1, keepdims=True)
        pcm_float = self._resample_to_16k(pcm_float)
        # float32 [-1,1] -> int16 PCM
        pcm_int16 = (np.clip(pcm_float, -1.0, 1.0) * 32767).astype(np.int16)
        return pcm_int16.tobytes()

    def cancel(self) -> None:
        stream, self._stream = self._stream, None
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception:
                pass
        with self._lock:
            self._active = False
            self._frames = []
            self._total_samples = 0
            self._level = 0.0

    def level(self) -> float:
        with self._lock:
            return self._level

    def peak_level(self) -> float:
        with self._lock:
            return self._peak

    def devices(self) -> list[dict]:
        from .devices import input_devices
        return input_devices()

    def default_device(self) -> int | None:
        from .devices import default_input_device
        return default_input_device()
