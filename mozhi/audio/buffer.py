"""Buffer helpers (pre-allocated float32 buffers, RMS, level).

The capture module owns buffering; this is a small utility layer kept for
symmetry with the blueprint §4.4.
"""

from __future__ import annotations

import numpy as np


class RingBuffer:
    """Fixed-size ring of float32 mono samples."""

    def __init__(self, capacity_samples: int) -> None:
        self.capacity = int(capacity_samples)
        self._buf = np.zeros(self.capacity, dtype=np.float32)
        self._write = 0
        self._filled = 0

    def write(self, data: np.ndarray) -> None:
        data = np.asarray(data, dtype=np.float32).ravel()
        n = data.size
        if n >= self.capacity:
            self._buf[:] = data[-self.capacity:]
            self._write = 0
            self._filled = self.capacity
            return
        end = self._write + n
        if end <= self.capacity:
            self._buf[self._write:end] = data
        else:
            first = self.capacity - self._write
            self._buf[self._write:] = data[:first]
            self._buf[: n - first] = data[first:]
        self._write = end % self.capacity
        self._filled = min(self.capacity, self._filled + n)

    def read(self, n: int) -> np.ndarray:
        n = min(n, self._filled)
        if n == 0:
            return np.zeros(0, dtype=np.float32)
        start = (self._write - n) % self.capacity
        if start + n <= self.capacity:
            out = self._buf[start:start + n].copy()
        else:
            first = self.capacity - start
            out = np.concatenate([self._buf[start:], self._buf[: n - first]])
        self._filled -= n
        return out

    @property
    def filled(self) -> int:
        return self._filled

    def rms(self) -> float:
        if self._filled == 0:
            return 0.0
        start = (self._write - self._filled) % self.capacity
        if start + self._filled <= self.capacity:
            seg = self._buf[start:start + self._filled]
        else:
            first = self.capacity - start
            seg = np.concatenate([self._buf[start:], self._buf[: self._filled - first]])
        return float(np.sqrt(np.mean(seg ** 2))) if seg.size else 0.0
