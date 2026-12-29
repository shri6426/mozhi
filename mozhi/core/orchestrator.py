"""Session orchestrator: owns the state machine, cancellation, timeouts.

Depends only on protocols (audio capture, transcriber, editor, inserter, bus).
Pure enough to unit-test with fakes.

Threading:
    Bus events (published by the keyboard hook thread, timers or the UI
    thread) are queued and processed on one dedicated worker thread. The
    Windows low-level keyboard hook must return within a few hundred
    milliseconds or the OS silently removes it, so no handler here may run
    transcription or insertion on the caller's thread.
"""

from __future__ import annotations

import math
import queue
import threading
import time
from dataclasses import dataclass
from typing import Optional, Protocol

from .bus import Event, EventBus
from .errors import lookup
from .state import Session, SessionState


class AudioCapture(Protocol):
    def start(self) -> None: ...
    def stop(self) -> bytes: ...  # returns raw PCM (16k mono, int16)
    def cancel(self) -> None: ...
    def level(self) -> float: ...  # 0..1 RMS


class Transcriber(Protocol):
    def warmup(self) -> None: ...
    def transcribe(self, pcm: bytes, *, language: str | None = None,
                   initial_prompt: str | None = None) -> tuple[str, dict]: ...
    def unload(self) -> None: ...


class Editor(Protocol):
    def edit(self, raw: str, *, context: str | None = None) -> tuple[str, str, list[str]]:
        """Returns (final_text, method, warnings)."""
        ...


class Inserter(Protocol):
    def insert(self, text: str) -> tuple[bool, str | None]:
        """Returns (ok, error_code_or_None)."""
        ...


@dataclass
class OrchestratorConfig:
    # Tap-guard and hands-free quick-toggle timing are enforced in HotkeyService
    # from real key timestamps; these fields remain accepted for compatibility
    # with callers that pass them.
    min_hold_ms: int = 250
    cancel_window_ms: int = 450
    soft_limit_s: float = 300.0     # 5 min soft stop for hands-free recording
    model: str = "base.en"
    language: str | None = None
    initial_prompt: str | None = None
    style: str = "natural"
    auto_copy_on_no_target: bool = True
    live: bool = True               # transcribe finished phrases while recording


# Sentinel pushed onto the worker queue to stop the worker.
_STOP = object()


class Orchestrator:
    def __init__(
        self,
        bus: EventBus,
        capture: AudioCapture,
        transcriber: Transcriber,
        editor: Editor,
        inserter: Inserter,
        config: OrchestratorConfig | None = None,
    ) -> None:
        self.bus = bus
        self.capture = capture
        self.transcriber = transcriber
        self.editor = editor
        self.inserter = inserter
        self.config = config or OrchestratorConfig()
        self.session = Session()
        self._armed_at: float = 0.0
        self._started_at: float = 0.0
        self._handsfree = False
        self._live = None               # LiveSession for the current recording
        self._bus_wired = False
        self._q: "queue.Queue[object]" = queue.Queue()
        self._worker: Optional[threading.Thread] = None
        self._limit_timer: Optional[threading.Timer] = None
        # Set immediately from the publisher thread (keyboard hook / session
        # notification) when Esc or desktop-lock arrives while a session is
        # live. The worker is busy inside transcribe/edit during processing, so
        # a queued Esc alone could not stop the result from being inserted.
        self._cancel_requested = threading.Event()
        self._cancellable_states = (
            SessionState.RECORDING,
            SessionState.FINALIZING,
            SessionState.TRANSCRIBING,
            SessionState.EDITING,
        )

    # ------------------------------------------------------------------ bus wiring
    def wire(self) -> None:
        if self._bus_wired:
            return
        b = self.bus
        b.subscribe("ptt_down", lambda e: self._q.put((self._on_ptt_down, e)))
        b.subscribe("ptt_up", lambda e: self._q.put((self._on_ptt_up, e)))
        b.subscribe("ptt_tap", lambda e: self._q.put((self._on_ptt_tap, e)))
        b.subscribe("handsfree_toggle", lambda e: self._q.put((self._on_handsfree_toggle, e)))
        b.subscribe("esc", self._on_control_signal)
        b.subscribe("session_desktop_lock", self._on_control_signal)
        self._bus_wired = True

    def _on_control_signal(self, event: Event) -> None:
        """Non-blocking publisher-thread handler for Esc / desktop lock."""
        try:
            # Only latch cancellation for a live, cancellable session. A lock
            # that arrives while IDLE must not poison the next dictation.
            if self.session.state in self._cancellable_states:
                self._cancel_requested.set()
        except Exception:
            pass
        handler = self._on_desktop_lock if event.kind == "session_desktop_lock" else self._on_esc
        self._q.put((handler, event))

    # ------------------------------------------------------------------ public API
    def start(self) -> None:
        self.wire()
        if self._worker is None or not self._worker.is_alive():
            self._worker = threading.Thread(target=self._loop, name="mozhi-pipeline", daemon=True)
            self._worker.start()
        self._reset_to_idle()

    def stop(self) -> None:
        self._cancel_limit_timer()
        if self._worker is not None and self._worker.is_alive():
            self._q.put(_STOP)
            self._worker.join(timeout=2.0)
        self._worker = None

    def wait_idle(self, timeout: float = 5.0) -> bool:
        """Block until the state machine is idle again (used by tests)."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.session.state == SessionState.IDLE:
                return True
            time.sleep(0.01)
        return self.session.state == SessionState.IDLE

    # ------------------------------------------------------------------ worker loop
    def _loop(self) -> None:
        while True:
            item = self._q.get()
            if item is _STOP:
                break
            handler, event = item  # type: ignore[misc]
            try:
                handler(event)
            except Exception as exc:  # pragma: no cover - defensive
                self.bus.publish(Event("error", {
                    "code": "INTERNAL", "message": f"{type(exc).__name__}: {exc}",
                }))
                try:
                    self._reset_to_idle()
                except Exception:
                    pass

    # --- helpers -----------------------------------------------------------
    def _now(self) -> float:
        return time.perf_counter()

    def _emit_status(self, label: str) -> None:
        self.bus.publish(Event("status", label))

    def _cancel_limit_timer(self) -> None:
        t = self._limit_timer
        self._limit_timer = None
        if t is not None:
            try:
                t.cancel()
            except Exception:
                pass

    def _arm_limit_timer(self) -> None:
        self._cancel_limit_timer()
        if self.config.soft_limit_s and self.config.soft_limit_s > 0:
            t = threading.Timer(self.config.soft_limit_s, self._on_soft_limit)
            t.daemon = True
            self._limit_timer = t
            t.start()

    def _on_soft_limit(self) -> None:
        # Runs on the timer thread; hand off to the worker.
        self._q.put((self._on_handsfree_toggle, Event("handsfree_toggle", {"start": False, "reason": "soft_limit"})))

    def _fail(self, code: str) -> None:
        err = lookup(code)
        self.session.state = SessionState.ERROR
        self.session.error = err.user_message
        self._emit_status("error")
        # Reset before announcing the error so the UI's error text is not
        # immediately overwritten by the following "idle" status.
        self._reset_to_idle()
        self.bus.publish(Event("error", {"code": code, "message": err.user_message}))

    def _start_live(self) -> None:
        """Begin transcribing in the background. Optional: failure is harmless."""
        self._drop_live()
        if not self.config.live or not hasattr(self.capture, "read_from"):
            return
        try:
            from ..speech.live import LiveSession

            self._live = LiveSession(
                self.capture,
                self.transcriber.transcribe,
                language=self.config.language,
                initial_prompt=self.config.initial_prompt,
                on_text=lambda text: self.bus.publish(Event("partial", text)),
            )
            self._live.start()
        except Exception:
            self._live = None

    def _drop_live(self) -> None:
        live, self._live = self._live, None
        if live is not None:
            live.cancel()

    def _reset_to_idle(self) -> None:
        self._drop_live()
        self._cancel_limit_timer()
        self._cancel_requested.clear()
        self.session = Session()
        self._armed_at = 0.0
        self._started_at = 0.0
        self._handsfree = False
        self._emit_status("idle")

    def _begin_session(self) -> bool:
        """Open the microphone and enter RECORDING. Returns True on success."""
        # A new session always starts uncancelled, regardless of any stale
        # control signal observed while idle.
        self._cancel_requested.clear()
        # Say so now rather than after the user has spoken into nothing.
        ready = getattr(self.transcriber, "is_ready", None)
        if ready is not None and not ready():
            self._fail("MODEL_MISSING")
            return False
        self.session = Session()
        self.session.transition(SessionState.ARMING)
        now = self._now()
        self._armed_at = now
        self._started_at = now
        self._handsfree = False
        # Remember the window the user is dictating into (before any MOZHI UI
        # steals focus) so clipboard/typing insertion can return there.
        if hasattr(self.inserter, "preferred_hwnd"):
            try:
                from ..platform import win as w32
                hwnd = int(w32.GetForegroundWindow() or 0)
                if hwnd and not w32.is_own_window(hwnd):
                    self.inserter.preferred_hwnd = hwnd
            except Exception:
                pass
        try:
            self.capture.start()
        except Exception:
            self._fail("MIC_UNAVAILABLE")
            return False
        self.session.transition(SessionState.RECORDING)
        self._start_live()
        self._emit_status("recording")
        self.bus.publish(Event("recording_started", {}))
        return True

    def _cancel_recording(self) -> None:
        try:
            self.capture.cancel()
        except Exception:
            pass
        self.session.transition(SessionState.CANCELLED)
        self._reset_to_idle()

    def _finish_recording(self) -> None:
        """Stop capture and run the finalize pipeline."""
        if self.session.state != SessionState.RECORDING:
            return
        self._cancel_limit_timer()
        self._handsfree = False
        self.session.release_at = self._now()
        self.session.transition(SessionState.FINALIZING)
        self._emit_status("processing")
        try:
            pcm = self.capture.stop()
        except Exception:
            self._fail("MIC_LOST")
            return
        self.session.audio_duration_s = len(pcm) / (16000 * 2)  # 16 kHz, int16 mono
        self._publish_capture_stats(pcm)
        self._finalize(pcm)

    def _publish_capture_stats(self, pcm: bytes) -> None:
        """Publish level metadata (never audio content) for the diagnostic log."""
        try:
            import numpy as np
            n = len(pcm) // 2
            if n:
                x = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
                rms = float(np.sqrt(np.mean(x * x)))
            else:
                rms = 0.0
            self.bus.publish(Event("capture_stats", {
                "bytes": len(pcm),
                "audio_s": round(len(pcm) / 32000.0, 2),
                "rms_db": round(20.0 * math.log10(max(rms, 1e-9)), 1),
            }))
        except Exception:
            pass

    # --- event handlers ----------------------------------------------------
    def _on_ptt_down(self, event: Event) -> None:
        if self.session.state != SessionState.IDLE:
            return
        self._begin_session()

    def _on_ptt_tap(self, event: Event) -> None:
        # The hotkey layer already applied the tap guard using real key press
        # timestamps. A tap event is NEVER followed by ptt_up, so always
        # cancel: re-checking elapsed time here used a worker-thread timestamp
        # (capture.start() alone takes ~250 ms on MME), which could leave the
        # orchestrator stuck in RECORDING with the microphone open.
        if self.session.state == SessionState.RECORDING and not self._handsfree:
            self._cancel_recording()

    def _on_ptt_up(self, event: Event) -> None:
        if self.session.state != SessionState.RECORDING or self._handsfree:
            return
        # HotkeyService emits ptt_tap (not ptt_up) for holds shorter than
        # tap_guard_ms, measured at the keyboard. Do not re-measure against
        # _armed_at: that timestamp is taken when this worker dequeues the
        # event, so a press queued behind the previous transcription looked
        # like a tap and the whole utterance was discarded.
        self._finish_recording()

    def _on_handsfree_toggle(self, event: Event) -> None:
        payload = event.payload or {}
        starting = bool(payload.get("start", False))
        reason = payload.get("reason")
        if starting:
            if self.session.state == SessionState.IDLE:
                if self._begin_session():
                    self._handsfree = True
                    self._arm_limit_timer()
                    self.bus.publish(Event("handsfree", {"active": True}))
            elif self.session.state == SessionState.RECORDING:
                # Upgrade an in-progress push-to-talk hold to hands-free:
                # releasing the keys no longer ends the session.
                self._handsfree = True
                self._arm_limit_timer()
                self.bus.publish(Event("handsfree", {"active": True}))
            return
        # stopping
        if self.session.state != SessionState.RECORDING:
            return
        if not self._handsfree:
            return  # a stray toggle-off must not kill a plain PTT hold
        # "quick" is measured by the hotkey layer with real key timestamps
        # (elapsed between hands-free on and off). Timing it here against
        # _armed_at would include capture.start() latency.
        if reason == "soft_limit":
            self._finish_recording()
            return
        if bool(payload.get("quick", False)):
            # accidental double-tap of the hands-free chord -> cancel silently
            self._cancel_recording()
            return
        self._finish_recording()

    def _on_esc(self, event: Event) -> None:
        if self.session.state in (SessionState.RECORDING, SessionState.FINALIZING,
                                  SessionState.TRANSCRIBING, SessionState.EDITING):
            try:
                self.capture.cancel()
            except Exception:
                pass
            self.session.transition(SessionState.CANCELLED)
            self._reset_to_idle()

    def _abort_if_cancelled(self) -> bool:
        """Exit the processing pipeline without inserting if Esc/lock arrived."""
        if not self._cancel_requested.is_set():
            return False
        try:
            self.capture.cancel()
        except Exception:
            pass
        self.session.transition(SessionState.CANCELLED)
        self._reset_to_idle()
        return True

    def _on_desktop_lock(self, event: Event) -> None:
        if self.session.state in (SessionState.RECORDING, SessionState.FINALIZING,
                                  SessionState.TRANSCRIBING, SessionState.EDITING):
            try:
                self.capture.cancel()
            except Exception:
                pass
            self.session.transition(SessionState.CANCELLED)
            self._reset_to_idle()

    # ------------------------------------------------------------------ pipeline
    def _finalize(self, pcm: bytes) -> None:
        if self._abort_if_cancelled():
            return
        self.session.transition(SessionState.TRANSCRIBING)
        self._emit_status("transcribing")
        try:
            self.transcriber.warmup()
            if self._abort_if_cancelled():
                return
            live, self._live = self._live, None
            result = None
            if live is not None:
                try:
                    result = live.finish(pcm, self._cancel_requested.is_set)
                except Exception:
                    result = None  # fall through to the ordinary full pass
                if self._abort_if_cancelled():
                    return
            if result is None:
                result = self.transcriber.transcribe(
                    pcm, language=self.config.language,
                    initial_prompt=self.config.initial_prompt,
                )
            raw, meta = result
        except Exception:  # pragma: no cover - depends on backend
            if not self._abort_if_cancelled():
                self._fail("ASR_ERROR")
            return
        # Esc / desktop lock during transcription must discard the result and
        # never paste or type it into whatever is focused now.
        if self._abort_if_cancelled():
            return
        if not raw or not raw.strip():
            self.session.transition(SessionState.NOSPEECH)
            self._emit_status("no_speech")
            self._reset_to_idle()
            self.bus.publish(Event("nospeech", {}))
            return
        self.session.raw_text = raw
        self.session.transition(SessionState.EDITING)
        self._emit_status("editing")
        active_style = getattr(self.editor, "style", self.config.style)
        try:
            final, method, warnings = self.editor.edit(raw, context=None)
        except Exception:
            final, method, warnings = raw, "rules_fallback", ["editor failed; using raw"]
        if self._abort_if_cancelled():
            return
        self.session.final_text = final
        self.session.method = method
        self.session.warnings = warnings
        self.session.transition(SessionState.INSERTING)
        self._emit_status("inserting")
        # Last-moment Esc / desktop-lock re-check: close the gap between the
        # edit return and handing text to the inserter.
        if self._abort_if_cancelled():
            return
        try:
            ok, err_code = self.inserter.insert(final)
        except Exception:
            ok, err_code = False, "INSERT_ERROR"
        auto_copied = False
        if not ok and err_code == "NO_TARGET" and self.config.auto_copy_on_no_target:
            try:
                from ..insert.inserter import Clipboard
                # Automatic transcript clips are always marked private so they
                # stay out of Windows clipboard history / cloud sync.
                Clipboard.set_text(final, private=True)
                auto_copied = True
            except Exception:
                auto_copied = False
        self.session.inserted_at = self._now()
        payload = {
            "raw": self.session.raw_text,
            "final": self.session.final_text,
            "method": self.session.method,
            "style": active_style,
            "warnings": list(self.session.warnings),
            "latency_ms": self.session.latency_ms(),
            "engine_ms": meta.get("engine_ms") if isinstance(meta, dict) else None,
            "audio_s": self.session.audio_duration_s,
            "rms_db": meta.get("rms_db") if isinstance(meta, dict) else None,
            "language": meta.get("language") if isinstance(meta, dict) else None,
            "device": meta.get("device") if isinstance(meta, dict) else None,
            "word_count": len(final.split()) if final else 0,
            "inserted": ok,
            "auto_copied": auto_copied,
            "error": None if ok else err_code,
        }
        # Reset first (emits "idle"), then announce the result, so the UI's
        # "Inserted ✓" / error text is the final visible state.
        if not ok:
            self.bus.publish(Event("insert_failed", {"code": err_code, "auto_copied": auto_copied}))
        self._reset_to_idle()
        self.bus.publish(Event("dictation_done", payload))
