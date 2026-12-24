"""Privacy-safe diagnostic log.

Writes session state transitions, hotkey events, error codes and timings to
%LOCALAPPDATA%\\MOZHI\\logs\\mozhi.log. It never writes transcript text,
clipboard contents or window titles, so the log is safe to share when
reporting a problem. Rotates at ~1 MB (one .old file).
"""

from __future__ import annotations

import threading
import time
from datetime import datetime
from pathlib import Path

from .paths import logs_dir

_MAX_BYTES = 1_000_000


class DiagLog:
    def __init__(self, bus=None, path: Path | None = None) -> None:
        self.path = path or (logs_dir() / "mozhi.log")
        self._lock = threading.Lock()
        self._rotate_if_needed()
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

    def write(self, message: str) -> None:
        line = f"{datetime.now().strftime('%Y-%m-%d %H:%M:%S')} {message}\n"
        with self._lock:
            try:
                self._rotate_if_needed()
                with self.path.open("a", encoding="utf-8") as f:
                    f.write(line)
            except Exception:
                pass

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
