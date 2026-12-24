"""Privacy-safe diagnostic log.

Writes session state transitions, hotkey events, error codes and timings to
%LOCALAPPDATA%\\MOZHI\\logs\\mozhi.log. It never writes transcript text,
clipboard contents or window titles, so the log is safe to share when
reporting a problem. Rotates at ~1 MB (one .old file).

Threading: ``write()`` only enqueues onto a bounded in-memory queue. A daemon
writer thread owns all disk I/O, so callbacks running on the low-level keyboard
hook thread can never stall on a slow or locked disk (Windows removes slow
low-level hooks).
"""

from __future__ import annotations

import queue
import threading
import time
from datetime import datetime
from pathlib import Path

from .paths import logs_dir

_MAX_BYTES = 1_000_000
_QUEUE_MAX = 2000


class DiagLog:
    def __init__(self, bus=None, path: Path | None = None) -> None:
        self.path = path or (logs_dir() / "mozhi.log")
        self._lock = threading.Lock()
        self._q: "queue.Queue[str]" = queue.Queue(maxsize=_QUEUE_MAX)
        self._cond = threading.Condition()
        self._pending = 0
        self._stopped = False
        self._rotate_if_needed()
        self._worker = threading.Thread(
            target=self._writer_loop, name="mozhi-diag", daemon=True
        )
        self._worker.start()
        if bus is not None:
            self.attach(bus)

    # ------------------------------------------------------------------ files
    def _rotate_if_needed(self) -> None:
        try:
            if self.path.exists() and self.path.stat().st_size > _MAX_BYTES:
                old = self.path.with_suffix(".old.log")
                try:
                    if old.exists():
                        old.unlink()
                except OSError:
                    pass
                self.path.rename(old)
        except Exception:
            pass

    def _write_batch(self, lines: list[str]) -> None:
        with self._lock:
            try:
                self._rotate_if_needed()
                with self.path.open("a", encoding="utf-8") as f:
                    f.writelines(lines)
            except Exception:
                pass

    def _writer_loop(self) -> None:
        while True:
            try:
                line = self._q.get(timeout=0.2)
            except queue.Empty:
                with self._cond:
                    if self._stopped:
                        return
                continue
            batch = [line]
            while len(batch) < 100:
                try:
                    batch.append(self._q.get_nowait())
                except queue.Empty:
                    break
            self._write_batch(batch)
            with self._cond:
                self._pending -= len(batch)
                if self._pending <= 0:
                    self._pending = 0
                    self._cond.notify_all()

    def write(self, message: str) -> None:
        """Queue a diagnostic line. Never blocks on disk I/O."""
        line = f"{datetime.now().strftime('%Y-%m-%d %H:%M:%S')} {message}\n"
        try:
            with self._cond:
                if self._stopped:
                    return
                try:
                    self._q.put_nowait(line)
                except queue.Full:
                    return
                self._pending += 1
        except Exception:
            pass

    def flush(self, timeout: float = 1.0) -> bool:
        """Wait until queued lines have been written (or the timeout expires)."""
        deadline = time.monotonic() + timeout
        with self._cond:
            while self._pending > 0:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return False
                self._cond.wait(remaining)
            return True

    def close(self, timeout: float = 1.0) -> None:
        self.flush(timeout)
        with self._cond:
            self._stopped = True
            self._cond.notify_all()
        if self._worker is not threading.current_thread():
            self._worker.join(timeout=0.4)

    # ------------------------------------------------------------------ bus
    def attach(self, bus) -> None:
        kinds = (
            "status", "ptt_down", "ptt_up", "ptt_tap", "handsfree_toggle",
            "handsfree", "esc", "recording_started", "error", "nospeech",
            "insert_failed", "dictation_done", "capture_stats", "log",
        )
        for kind in kinds:
            bus.subscribe(kind, lambda e, k=kind: self._on_event(k, e.payload))

    def _on_event(self, kind: str, payload) -> None:
        try:
            summary = ""
            if kind == "dictation_done" and isinstance(payload, dict):
                audio_s = payload.get("audio_s") or 0.0
                latency = payload.get("latency_ms") or 0.0
                engine_ms = payload.get("engine_ms")
                summary = (
                    f"inserted={payload.get('inserted')} method={payload.get('method')} "
                    f"style={payload.get('style') or 'natural'} "
                    f"device={payload.get('device') or '-'} "
                    f"audio_s={float(audio_s):.2f} latency_ms={float(latency):.0f} "
                    f"engine_ms={engine_ms if engine_ms is not None else '-'} "
                    f"auto_copied={payload.get('auto_copied', False)} "
                    f"chars={len(str(payload.get('final') or ''))}"
                )
            elif kind == "error" and isinstance(payload, dict):
                summary = f"code={payload.get('code')} message={payload.get('message')}"
            elif kind == "insert_failed" and isinstance(payload, dict):
                summary = f"code={payload.get('code')}"
            elif isinstance(payload, dict):
                summary = ",".join(f"{k}={v}" for k, v in payload.items())
            elif payload is not None:
                summary = str(payload)
            self.write(f"{kind}: {summary}".rstrip(": "))
        except Exception:
            pass


__all__ = ["DiagLog"]
