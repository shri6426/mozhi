"""NVIDIA Parakeet TDT 0.6B v2 on plain ONNX Runtime (English, CPU).

Why it is here: Whisper always encodes a padded 30-second window, so even a
two-second dictation pays the full price. Parakeet's cost scales with the audio
you actually spoke, and it is considerably more accurate than the small Whisper
models.

Only NumPy and ONNX Runtime are used, both already MOZHI dependencies, so no
second copy of onnxruntime.dll is ever loaded into the process.

Weights: nvidia/parakeet-tdt-0.6b-v2, CC-BY-4.0, exported by the sherpa-onnx
project.
"""

from __future__ import annotations

import threading
from pathlib import Path

import numpy as np

SAMPLE_RATE = 16000
_N_FFT = 512
_WIN = 400
_HOP = 160
_N_MELS = 128
_PREEMPH = 0.97
_LOG_GUARD = 2.0 ** -24
_DURATIONS = (0, 1, 2, 3, 4)
_MAX_SYMBOLS_PER_FRAME = 10


def _slaney_mel_filters() -> np.ndarray:
    """Slaney-normalised mel filterbank, identical to librosa's default."""

    def hz_to_mel(f):
        f = np.asarray(f, dtype=np.float64)
        lin = f / (200.0 / 3)
        log = 15.0 + np.log(np.maximum(f, 1e-9) / 1000.0) / (np.log(6.4) / 27.0)
        return np.where(f >= 1000.0, log, lin)

    def mel_to_hz(m):
        lin = m * (200.0 / 3)
        log = 1000.0 * np.exp((np.log(6.4) / 27.0) * (m - 15.0))
        return np.where(m >= 15.0, log, lin)

    fft_freqs = np.linspace(0.0, SAMPLE_RATE / 2, _N_FFT // 2 + 1)
    edges = mel_to_hz(np.linspace(hz_to_mel(0.0), hz_to_mel(SAMPLE_RATE / 2), _N_MELS + 2))
    widths = np.diff(edges)
    ramps = edges[:, None] - fft_freqs[None, :]
    lower = -ramps[:-2] / widths[:-1, None]
    upper = ramps[2:] / widths[1:, None]
    weights = np.maximum(0.0, np.minimum(lower, upper))
    weights *= (2.0 / (edges[2:] - edges[:-2]))[:, None]
    return weights.astype(np.float32)


class _Frontend:
    """NeMo-compatible log-mel features with per-feature normalisation."""

    def __init__(self) -> None:
        self._mel = _slaney_mel_filters()
        window = np.hanning(_WIN)
        pad = (_N_FFT - _WIN) // 2
        self._window = np.pad(window, (pad, _N_FFT - _WIN - pad)).astype(np.float32)

    def __call__(self, samples: np.ndarray) -> np.ndarray:
        x = np.asarray(samples, dtype=np.float32)
        x = np.concatenate([x[:1], x[1:] - _PREEMPH * x[:-1]])
        x = np.pad(x, _N_FFT // 2)
        frames = np.lib.stride_tricks.sliding_window_view(x, _N_FFT)[::_HOP]
        spec = np.fft.rfft(frames * self._window, n=_N_FFT, axis=1)
        power = (spec.real ** 2 + spec.imag ** 2).astype(np.float32)
        feats = np.log(power @ self._mel.T + _LOG_GUARD)
        mean = feats.mean(axis=0, keepdims=True)
        std = feats.std(axis=0, ddof=1, keepdims=True) if feats.shape[0] > 1 else 1.0
        return ((feats - mean) / (std + 1e-5)).T.astype(np.float32)


class ParakeetModel:
    """Greedy TDT decoder. `transcribe()` takes 16 kHz mono float32 in [-1, 1]."""

    def __init__(self, model_dir: str | Path, *, num_threads: int = 4) -> None:
        import onnxruntime as ort

        root = Path(model_dir)
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = max(1, int(num_threads))
        opts.inter_op_num_threads = 1
        opts.log_severity_level = 3
        # Measured: turning the arena off is both faster here and ~240 MB lighter,
        # because dictation clips never repeat the same tensor shapes.
        opts.enable_cpu_mem_arena = False
        # The decoder and joiner are tiny; one thread is fastest for them.
        small = ort.SessionOptions()
        small.intra_op_num_threads = 1
        small.inter_op_num_threads = 1
        small.log_severity_level = 3
        cpu = ["CPUExecutionProvider"]
        self._encoder = ort.InferenceSession(str(root / "encoder.int8.onnx"), opts, providers=cpu)
        self._decoder = ort.InferenceSession(str(root / "decoder.int8.onnx"), small, providers=cpu)
        self._joiner = ort.InferenceSession(str(root / "joiner.int8.onnx"), small, providers=cpu)
        # Bind inputs by position: exporter versions name them differently.
        self._enc_inputs = [i.name for i in self._encoder.get_inputs()]
        self._dec_inputs = [i.name for i in self._decoder.get_inputs()]
        self._join_inputs = [i.name for i in self._joiner.get_inputs()]
        self._frontend = _Frontend()
        self._tokens = self._load_tokens(root / "tokens.txt")
        self._blank = len(self._tokens) - 1
        self._lock = threading.Lock()

    @staticmethod
    def _load_tokens(path: Path) -> list[str]:
        table: dict[int, str] = {}
        for line in path.read_text(encoding="utf-8").splitlines():
            token, _, idx = line.rpartition(" ")
            if idx.strip().isdigit():
                table[int(idx)] = token
        return [table[i] for i in range(len(table))]

    def _predict(self, token: int, state):
        out = self._decoder.run(None, {
            self._dec_inputs[0]: np.array([[token]], dtype=np.int32),
            self._dec_inputs[1]: np.array([1], dtype=np.int32),
            self._dec_inputs[2]: state[0],
            self._dec_inputs[3]: state[1],
        })
        return out[0], (out[2], out[3])

    def transcribe(self, samples: np.ndarray) -> str:
        if samples.size < SAMPLE_RATE // 10:
            return ""
        with self._lock:
            feats = self._frontend(samples)
            encoded, lengths = self._encoder.run(None, {
                self._enc_inputs[0]: feats[None],
                self._enc_inputs[1]: np.array([feats.shape[1]], dtype=np.int64),
            })
            total = int(lengths[0])
            zeros = np.zeros((2, 1, 640), dtype=np.float32)
            pred, state = self._predict(self._blank, (zeros, zeros))
            n_vocab = self._blank + 1
            ids: list[int] = []
            t = 0
            emitted_here = 0
            while t < total:
                logits = self._joiner.run(None, {
                    self._join_inputs[0]: encoded[:, :, t:t + 1],
                    self._join_inputs[1]: pred,
                })[0].reshape(-1)
                token = int(np.argmax(logits[:n_vocab]))
                skip = _DURATIONS[int(np.argmax(logits[n_vocab:]))]
                if token != self._blank:
                    ids.append(token)
                    emitted_here += 1
                    pred, state = self._predict(token, state)
                    if skip == 0 and emitted_here >= _MAX_SYMBOLS_PER_FRAME:
                        skip = 1
                elif skip == 0:
                    skip = 1
                if skip:
                    t += skip
                    emitted_here = 0
        text = "".join(self._tokens[i] for i in ids if not self._tokens[i].startswith("<"))
        return text.replace("\u2581", " ").strip()


__all__ = ["ParakeetModel", "SAMPLE_RATE"]
