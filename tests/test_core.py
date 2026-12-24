"""MOZHI unit tests — rules engine, editor, storage, and core engine fakes."""

from __future__ import annotations

import sys
import time
import re
import ctypes
import threading
from pathlib import Path
import tempfile
import os

# Make `mozhi` importable
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from mozhi.editing.rules import apply_rules, RuleConfig
from mozhi.editing.formatter import TextEditor
from mozhi.editing.llm import OllamaEditor, OllamaConfig, CircuitBreaker
from mozhi.core.bus import EventBus, Event
from mozhi.core.state import SessionState
from mozhi.core.orchestrator import Orchestrator, OrchestratorConfig
from mozhi.storage.db import connect, SCHEMA


# ------------------------------------------------------------------ rules tests
def test_rules_fillers():
    r = apply_rules("Um, I think, uh, we should meet.")
    assert "um" not in r.final_text.lower()
    assert "uh" not in r.final_text.lower()
    assert r.final_text.strip().startswith("I think")


def test_rules_self_correction():
    r = apply_rules("Meet on Tuesday, no wait, Wednesday.")
    assert "no wait" not in r.final_text.lower()
    assert "Wednesday" in r.final_text


def test_rules_repeated_words():
    r = apply_rules("This is is the final version.")
    assert re.search(r"\b(\w+)\s+\1\b", r.final_text) is None


def test_rules_spoken_punctuation():
    r = apply_rules("today comma and call me tomorrow period")
    assert "," in r.final_text
    assert r.final_text.endswith(".")


def test_rules_preserves_technical_terms():
    r = apply_rules("TLS, OAuth, HTTP/2, and gRPC")
    assert "TLS" in r.final_text
    assert "gRPC" in r.final_text


def test_rules_raw_mode_disabled():
    r = apply_rules("Um, hello there.", RuleConfig(fillers=False))
    assert "um" in r.final_text.lower()


def test_rules_filler_after_sentence_no_orphan_comma():
    # Regression: real Whisper output "application. Um, please" became "application. , please"
    r = apply_rules("This is a test. Um, please insert this text.")
    assert " ," not in r.final_text
    assert r.final_text == "This is a test. Please insert this text."


def test_rules_keeps_real_words():
    # "like", "right", "well", "so" are ordinary words outside disfluency positions
    for s in ["I like pizza.", "Turn right at the corner.", "I am well today.", "It is so good."]:
        assert apply_rules(s).final_text == s, (s, apply_rules(s).final_text)


def test_rules_discourse_filler_comma_set_off():
    r = apply_rules("Well, I think, actually, we should go.")
    assert r.final_text == "I think, we should go.", r.final_text


def test_rules_keeps_urls_decimals_times():
    r = apply_rules("Visit example.com at 4:30 and check 3.14 exactly.")
    for token in ("example.com", "4:30", "3.14"):
        assert token in r.final_text, (token, r.final_text)


def test_rules_spoken_punctuation_newline_and_exclamation():
    r = apply_rules("hello exclamation mark new line world")
    assert r.final_text == "Hello!\nWorld", repr(r.final_text)


def test_rules_real_whisper_sample():
    raw = "Hello, this is a test of the Markedictation application. Um, please insert this text."
    r = apply_rules(raw)
    assert "Um" not in r.final_text
    assert " ," not in r.final_text
    assert r.final_text.endswith("Please insert this text."), r.final_text


# ------------------------------------------------------------------ editor tests
class FakeLLM:
    def __init__(self, text=None, should_fail=False):
        self.text = text or ""
        self.should_fail = should_fail
        self.calls = 0
    def available(self):
        return not self.should_fail
    def edit(self, text, context=None):
        self.calls += 1
        if self.should_fail:
            raise RuntimeError("down")
        return self.text


def test_editor_rules_only():
    ed = TextEditor(enable_llm=False)
    final, method, warnings = ed.edit("Um, hello there.")
    assert method == "rules"
    assert "hello there" in final.lower()


def test_editor_llm_fallback_to_rules():
    ed = TextEditor(enable_llm=True, llm=FakeLLM(should_fail=True))
    final, method, warnings = ed.edit("Um, hello there.")
    assert method in ("rules", "rules_fallback")


def test_editor_rules_disabled_with_llm_down():
    # Regression: rules disabled + LLM enabled crashed with UnboundLocalError
    ed = TextEditor(enable_llm=True, rules_enabled=False, llm=FakeLLM(should_fail=True))
    final, method, warnings = ed.edit("Um, hello there.")
    assert method == "raw" and "Um" in final


def test_editor_no_fabrication():
    long_text = "This is a completely different story about cats and dogs and the moon and the stars and everything under the sun that has nothing to do with the original short input at all whatsoever."
    ed = TextEditor(enable_llm=True, llm=FakeLLM(text=long_text))
    final, method, warnings = ed.edit("hello.")
    # Suspiciously long -> fallback
    assert method == "rules_fallback"


# ------------------------------------------------------------------ storage tests
def test_storage_save_and_list():
    tmp = tempfile.NamedTemporaryFile(suffix=".sqlite", delete=False)
    tmp.close()
    try:
        conn = connect(Path(tmp.name))
        from mozhi.storage.repositories import DictationRepository
        repo = DictationRepository(conn)
        rid = repo.save("raw hello", "final hello", "rules", 123, 1.5, "inserted")
        assert rid == 1
        rows = repo.list()
        assert len(rows) == 1
        assert rows[0].final_text == "final hello"
        assert rows[0].latency_ms == 123
        assert repo.count() == 1
        repo.delete(rid)
        assert repo.count() == 0
        conn.close()
    finally:
        os.unlink(tmp.name)


def test_retention_never():
    tmp = tempfile.NamedTemporaryFile(suffix=".sqlite", delete=False)
    tmp.close()
    try:
        conn = connect(Path(tmp.name))
        from mozhi.storage.repositories import DictationRepository
        from mozhi.storage.retention import enforce_retention
        repo = DictationRepository(conn)
        repo.save("raw", "final", "rules")
        assert repo.count() == 1
        deleted = enforce_retention("never", conn)
        assert deleted == 1
        assert repo.count() == 0
        conn.close()
    finally:
        os.unlink(tmp.name)


def test_retention_24h_boundary():
    # Regression: cutoff used ISO 'T' format while created_at uses a space, so
    # same-day rows compared as older and up to 48h of history was deleted.
    from datetime import datetime, timezone, timedelta
    tmp = tempfile.NamedTemporaryFile(suffix=".sqlite", delete=False)
    tmp.close()
    try:
        conn = connect(Path(tmp.name))
        from mozhi.storage.retention import enforce_retention
        fmt = "%Y-%m-%d %H:%M:%S"
        now = datetime.now(timezone.utc)
        old = (now - timedelta(hours=25)).strftime(fmt)
        recent = (now - timedelta(hours=23)).strftime(fmt)
        today = now.strftime(fmt)
        for i, ts in enumerate((old, recent, today)):
            conn.execute(
                "INSERT INTO dictations (raw_text, final_text, created_at) VALUES (?,?,?)",
                (f"r{i}", f"f{i}", ts),
            )
        deleted = enforce_retention("24h", conn)
        assert deleted == 1, deleted
        left = [r[0] for r in conn.execute("SELECT final_text FROM dictations").fetchall()]
        assert left == ["f1", "f2"], left
        conn.close()
    finally:
        os.unlink(tmp.name)


def test_errors_known_codes_have_specific_messages():
    from mozhi.core.errors import lookup, ERRORS
    for code in ("HOTKEY_FAILED", "EMPTY_TEXT", "NO_TARGET", "INSERT_ERROR", "INTERNAL",
                 "MIC_UNAVAILABLE", "MIC_LOST", "ASR_ERROR", "MODEL_LOAD_FAILED",
                 "PASTE_FAILED", "SECURE_FIELD", "ELEVATED_TARGET"):
        assert code in ERRORS, code
        assert lookup(code).user_message != "An error occurred."


def test_capture_resample_48k_to_16k():
    import numpy as np
    from mozhi.audio.capture import AudioCapture
    cap = AudioCapture()
    cap._capture_rate = 48000
    t = np.arange(48000, dtype=np.float32) / 48000.0
    sig = np.sin(2 * np.pi * 440 * t).astype(np.float32).reshape(-1, 1)
    out = cap._resample_to_16k(sig)
    assert out.shape == (16000, 1), out.shape
    assert float(np.max(np.abs(out))) > 0.9


# ------------------------------------------------------------------ core engine fakes
class FakeCapture:
    def __init__(self, pcm=b"\x00\x00" * 100):
        self.pcm = pcm
        self.started = False
        self.cancelled = False
    def start(self): self.started = True
    def stop(self): return self.pcm
    def cancel(self): self.cancelled = True
    def level(self): return 0.0


class FakeTranscriber:
    def __init__(self, text="hello world"):
        self.text = text
        self.warmed = False
    def warmup(self): self.warmed = True
    def transcribe(self, pcm, *, language=None, initial_prompt=None):
        return self.text, {"language": "en", "duration_ms": 120, "engine_ms": 120, "segments": []}
    def unload(self): pass


class FakeEditor:
    def edit(self, raw, context=None):
        return raw.upper(), "rules", []


class FakeInserter:
    def __init__(self):
        self.inserted = None
        self.calls = 0
    def insert(self, text):
        self.calls += 1
        self.inserted = text
        return True, None


def _wait_for(pred, timeout=3.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if pred():
            return True
        time.sleep(0.01)
    return bool(pred())


def test_orchestrator_e2e():
    bus = EventBus()
    results = []
    bus.subscribe("dictation_done", lambda e: results.append(e.payload))
    errors = []
    bus.subscribe("error", lambda e: errors.append(e.payload))

    capture = FakeCapture()
    transcriber = FakeTranscriber("The quick brown fox")
    editor = FakeEditor()
    inserter = FakeInserter()

    orch = Orchestrator(bus, capture, transcriber, editor, inserter,
                        config=OrchestratorConfig(min_hold_ms=250))
    orch.start()

    bus.publish(Event("ptt_down", {}))
    assert _wait_for(lambda: orch.session.state == SessionState.RECORDING), orch.session.state
    assert capture.started
    time.sleep(0.4)  # hold longer than tap guard
    bus.publish(Event("ptt_up", {}))
    assert _wait_for(lambda: len(results) == 1), "dictation did not finish"
    assert orch.wait_idle(2.0)

    assert not capture.cancelled
    assert transcriber.warmed
    assert inserter.calls == 1
    assert inserter.inserted == "THE QUICK BROWN FOX"
    assert len(results) == 1
    assert results[0]["method"] == "rules"
    assert results[0]["latency_ms"] is not None
    assert results[0]["latency_ms"] >= 0
    assert len(errors) == 0
    orch.stop()


def test_tap_guard_cancels():
    bus = EventBus()
    events = []
    bus.subscribe("dictation_done", lambda e: events.append(e.payload))
    capture = FakeCapture()
    transcriber = FakeTranscriber("x")
    editor = FakeEditor()
    inserter = FakeInserter()
    orch = Orchestrator(bus, capture, transcriber, editor, inserter,
                        config=OrchestratorConfig(min_hold_ms=250))
    orch.start()
    bus.publish(Event("ptt_down", {}))
    assert _wait_for(lambda: orch.session.state == SessionState.RECORDING)
    # The hotkey layer emits ptt_tap (never ptt_up) for holds below the guard.
    bus.publish(Event("ptt_tap", {}))
    assert _wait_for(lambda: capture.cancelled)
    assert orch.wait_idle(2.0)
    assert len(events) == 0
    orch.stop()


class FakeAudioCaptureSlow(FakeCapture):
    """Slow capture start to prove the hook caller is never blocked."""
    def start(self):
        time.sleep(0.3)
        super().start()


def test_tap_with_slow_capture_start_still_cancels():
    # Regression: capture.start() can take ~250-300 ms (> tap guard). The
    # orchestrator used to re-check elapsed time on the worker thread, so a
    # real tap left it stuck in RECORDING with the mic open forever.
    bus = EventBus()
    results = []
    errors = []
    bus.subscribe("dictation_done", lambda e: results.append(e.payload))
    bus.subscribe("error", lambda e: errors.append(e.payload))
    capture = FakeAudioCaptureSlow()
    orch = Orchestrator(bus, capture, FakeTranscriber("x"), FakeEditor(), FakeInserter(),
                        config=OrchestratorConfig(min_hold_ms=250))
    orch.start()
    bus.publish(Event("ptt_down", {}))
    bus.publish(Event("ptt_tap", {}))   # queued behind the slow start
    assert _wait_for(lambda: capture.cancelled), "tap was not cancelled"
    assert orch.wait_idle(2.0), orch.session.state
    assert capture.started
    assert not results and not errors
    orch.stop()


def test_queued_hold_during_previous_transcription_is_not_discarded():
    # Regression: a PTT press made while the previous dictation is still
    # transcribing waits in the worker queue. When dequeued, _armed_at was
    # stamped just before capture.start(), so ptt_up looked like a <250 ms tap
    # and the new utterance was silently cancelled.
    class SlowTranscriber(FakeTranscriber):
        def transcribe(self, pcm, *, language=None, initial_prompt=None):
            time.sleep(0.6)
            return super().transcribe(pcm, language=language, initial_prompt=initial_prompt)

    bus = EventBus()
    results = []
    bus.subscribe("dictation_done", lambda e: results.append(e.payload))
    capture = FakeCapture()
    inserter = FakeInserter()
    orch = Orchestrator(bus, capture, SlowTranscriber("hello world"),
                        FakeEditor(), inserter,
                        config=OrchestratorConfig(min_hold_ms=250))
    orch.start()
    bus.publish(Event("ptt_down", {}))
    assert _wait_for(lambda: orch.session.state == SessionState.RECORDING)
    bus.publish(Event("ptt_up", {}))          # first dictation starts transcribing
    assert _wait_for(lambda: orch.session.state == SessionState.TRANSCRIBING)
    bus.publish(Event("ptt_down", {}))        # second press while still transcribing
    time.sleep(0.05)
    bus.publish(Event("ptt_up", {}))          # released well after 250 ms in real life
    assert _wait_for(lambda: len(results) == 2, timeout=5.0), results
    assert not capture.cancelled, "queued hold was wrongly treated as a tap"
    assert inserter.calls == 2
    assert orch.wait_idle(2.0)
    orch.stop()


def test_handsfree_quick_off_cancels():
    bus = EventBus()
    results = []
    bus.subscribe("dictation_done", lambda e: results.append(e.payload))
    capture = FakeCapture()
    orch = Orchestrator(bus, capture, FakeTranscriber("x"), FakeEditor(), FakeInserter(),
                        config=OrchestratorConfig(cancel_window_ms=450))
    orch.start()
    bus.publish(Event("handsfree_toggle", {"start": True, "quick": False}))
    assert _wait_for(lambda: orch.session.state == SessionState.RECORDING)
    bus.publish(Event("handsfree_toggle", {"start": False, "quick": True}))
    assert _wait_for(lambda: capture.cancelled)
    assert orch.wait_idle(2.0)
    assert not results
    orch.stop()


def test_hook_publisher_never_blocked_by_pipeline():
    bus = EventBus()
    capture = FakeAudioCaptureSlow()
    orch = Orchestrator(bus, capture, FakeTranscriber("hi there"),
                        FakeEditor(), FakeInserter(),
                        config=OrchestratorConfig(min_hold_ms=10))
    orch.start()
    t0 = time.perf_counter()
    bus.publish(Event("ptt_down", {}))   # must return immediately
    elapsed = time.perf_counter() - t0
    assert elapsed < 0.15, f"publish blocked for {elapsed:.2f}s"
    assert _wait_for(lambda: orch.session.state == SessionState.RECORDING)
    orch.stop()


def test_handsfree_toggle_keeps_recording_after_release():
    bus = EventBus()
    results = []
    bus.subscribe("dictation_done", lambda e: results.append(e.payload))
    capture = FakeCapture()
    inserter = FakeInserter()
    orch = Orchestrator(bus, capture, FakeTranscriber("hello hands free"),
                        FakeEditor(), inserter,
                        config=OrchestratorConfig(min_hold_ms=10, cancel_window_ms=10))
    orch.start()
    bus.publish(Event("handsfree_toggle", {"start": True}))
    assert _wait_for(lambda: orch.session.state == SessionState.RECORDING)
    time.sleep(0.05)
    bus.publish(Event("ptt_up", {}))   # key releases after starting hands-free
    time.sleep(0.1)
    assert orch.session.state == SessionState.RECORDING  # still listening
    bus.publish(Event("handsfree_toggle", {"start": False}))
    assert _wait_for(lambda: len(results) == 1)
    assert inserter.inserted == "HELLO HANDS FREE"
    orch.stop()


def test_esc_cancels_handsfree_without_insert():
    bus = EventBus()
    results = []
    bus.subscribe("dictation_done", lambda e: results.append(e.payload))
    capture = FakeCapture()
    inserter = FakeInserter()
    orch = Orchestrator(bus, capture, FakeTranscriber("nope"), FakeEditor(), inserter,
                        config=OrchestratorConfig(min_hold_ms=10))
    orch.start()
    bus.publish(Event("handsfree_toggle", {"start": True}))
    assert _wait_for(lambda: orch.session.state == SessionState.RECORDING)
    bus.publish(Event("esc", {}))
    assert _wait_for(lambda: capture.cancelled)
    assert orch.wait_idle(2.0)
    assert len(results) == 0 and inserter.calls == 0
    orch.stop()


def _cancel_during_processing(kind: str):
    """Esc or desktop lock arriving mid-transcription must suppress insertion."""
    started = threading.Event()
    release = threading.Event()

    class BlockingTranscriber(FakeTranscriber):
        def transcribe(self, pcm, *, language=None, initial_prompt=None):
            started.set()
            release.wait(3.0)
            return super().transcribe(pcm, language=language, initial_prompt=initial_prompt)

    bus = EventBus()
    results = []
    errors = []
    bus.subscribe("dictation_done", lambda e: results.append(e.payload))
    bus.subscribe("error", lambda e: errors.append(e.payload))
    capture = FakeCapture()
    inserter = FakeInserter()
    orch = Orchestrator(bus, capture, BlockingTranscriber("secret text"),
                        FakeEditor(), inserter,
                        config=OrchestratorConfig(min_hold_ms=10))
    orch.start()
    try:
        bus.publish(Event("ptt_down", {}))
        assert _wait_for(lambda: orch.session.state == SessionState.RECORDING)
        bus.publish(Event("ptt_up", {}))
        assert started.wait(2.0), "transcription never started"
        t0 = time.perf_counter()
        bus.publish(Event(kind, {}))
        elapsed = time.perf_counter() - t0
        assert elapsed < 0.15, f"{kind} handler blocked for {elapsed:.2f}s"
        release.set()
        assert orch.wait_idle(2.0), orch.session.state
        assert inserter.calls == 0, "cancelled dictation was inserted"
        assert not results, results
        assert not errors, errors
        # The next dictation must still work after an aborted pipeline.
        bus.publish(Event("ptt_down", {}))
        assert _wait_for(lambda: orch.session.state == SessionState.RECORDING)
        bus.publish(Event("ptt_up", {}))
        assert _wait_for(lambda: len(results) == 1, timeout=3.0), results
        assert inserter.inserted == "SECRET TEXT"
    finally:
        release.set()
        orch.stop()


def test_esc_during_transcription_suppresses_insertion():
    _cancel_during_processing("esc")


def test_desktop_lock_during_transcription_suppresses_insertion():
    _cancel_during_processing("session_desktop_lock")


def test_cli_meta_flags():
    import contextlib
    import io
    import mozhi
    from mozhi.app import main

    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        assert main(["--version"]) == 0
    assert mozhi.__version__ in buf.getvalue(), buf.getvalue()

    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        assert main(["--help"]) == 0
    assert "--self-test" in buf.getvalue(), buf.getvalue()
    assert "--version" in buf.getvalue(), buf.getvalue()


# ------------------------------------------------------------------ circuit breaker
def test_circuit_breaker_opens():
    cb = CircuitBreaker(max_failures=2, cooldown_s=60)
    assert cb.allow()
    cb.record_failure()
    assert cb.allow()
    cb.record_failure()
    assert not cb.allow()


# ------------------------------------------------------------------ hotkey regressions
def _hook_proc(events, *, ptt=None, hf=None):
    """Build a HotkeyService whose HOOKPROC we can call directly with real
    Win32 hook arguments (no hook installed, no message loop)."""
    import ctypes
    from mozhi.hotkeys.win_hook import HotkeyService
    from mozhi.platform import win as w32
    bus = EventBus()
    for k in ("ptt_down", "ptt_up", "ptt_tap", "handsfree_toggle", "esc"):
        bus.subscribe(k, lambda e, k=k: events.append((k, e.payload)))
    kwargs = {"tap_guard_ms": 250, "hf_cancel_window_ms": 450}
    if ptt is not None:
        kwargs["ptt_chord"] = ptt
    if hf is not None:
        kwargs["handsfree_chord"] = hf
    svc = HotkeyService(bus, **kwargs)
    proc = w32.HOOKPROC(svc._callback)

    # Flags are the REAL hardware values from winuser.h, deliberately written
    # as raw numbers (not w32 constants) so a wrong constant cannot hide:
    #   key-up = 0x80, injected = 0x10, extended (Win/right-modifier) = 0x01.
    _EXTENDED = {w32.VK_WIN, 0x5C, w32.VK_RCONTROL, w32.VK_RMENU, 0x21, 0x22, 0x23, 0x24}

    def key(vk, up=False, injected=False, extended=None, tagged=True):
        kbd = w32.KBDLLHOOKSTRUCT()
        kbd.vkCode = vk
        if extended is None:
            extended = vk in _EXTENDED
        flags = 0
        if extended:
            flags |= 0x01
        if injected:
            flags |= 0x10
        if up:
            flags |= 0x80
        kbd.flags = flags
        # MOZHI stamps its own SendInput events (paste / typing) with a tag.
        kbd.dwExtraInfo = w32.MOZHI_INJECT_TAG if (injected and tagged) else 0
        return proc(0, 0x0101 if up else 0x0100, ctypes.byref(kbd))

    return svc, key, w32


def test_hook_callback_accepts_win32_signature():
    events = []
    from mozhi.platform import win as _w
    svc, key, w32 = _hook_proc(events, ptt={_w.VK_CONTROL, _w.VK_WIN}, hf={_w.VK_CONTROL, _w.VK_WIN, _w.VK_SPACE})
    key(w32.VK_LCONTROL, up=False)
    key(w32.VK_WIN, up=False)
    assert [e[0] for e in events] == ["ptt_down"]          # no TypeError raised
    key(w32.VK_WIN, up=True)                                # quick release -> tap
    assert [e[0] for e in events] == ["ptt_down", "ptt_tap"]


def test_hook_default_win_shift_chord():
    """Default shortcut is now Win + Shift (PTT) and Win + Shift + Space (hands-free)."""
    events = []
    svc, key, w32 = _hook_proc(events)
    key(w32.VK_WIN, up=False)
    key(w32.VK_LSHIFT, up=False)
    assert [e[0] for e in events] == ["ptt_down"], events
    time.sleep(0.3)
    key(w32.VK_LSHIFT, up=True)
    assert [e[0] for e in events] == ["ptt_down", "ptt_up"], events
    key(w32.VK_WIN, up=True)
    # Right Shift + Right Win also works
    key(0x5C, up=False)
    key(w32.VK_RSHIFT, up=False)
    assert [e[0] for e in events] == ["ptt_down", "ptt_up", "ptt_down"], events
    # Upgrading to hands-free with Space
    key(w32.VK_SPACE, up=False)
    assert ("handsfree_toggle", {"start": True}) in events, events


def test_hook_hold_emits_ptt_up():
    events = []
    from mozhi.platform import win as _w
    svc, key, w32 = _hook_proc(events, ptt={_w.VK_CONTROL, _w.VK_WIN}, hf={_w.VK_CONTROL, _w.VK_WIN, _w.VK_SPACE})
    key(w32.VK_LCONTROL); key(w32.VK_WIN)
    time.sleep(0.3)
    key(w32.VK_LCONTROL, up=True)      # releasing either chord key ends the hold
    assert [e[0] for e in events] == ["ptt_down", "ptt_up"]


def test_hook_right_win_and_right_ctrl():
    events = []
    from mozhi.platform import win as _w
    svc, key, w32 = _hook_proc(events, ptt={_w.VK_CONTROL, _w.VK_WIN}, hf={_w.VK_CONTROL, _w.VK_WIN, _w.VK_SPACE})
    key(0xA3)          # right Ctrl
    key(0x5C)          # right Win
    assert [e[0] for e in events] == ["ptt_down"], events
    time.sleep(0.3)
    key(0x5C, up=True)
    assert [e[0] for e in events] == ["ptt_down", "ptt_up"], events


def test_hook_ignores_own_injected_keys():
    # MOZHI's own paste/typing events carry MOZHI_INJECT_TAG and are ignored.
    events = []
    from mozhi.platform import win as _w
    svc, key, w32 = _hook_proc(events, ptt={_w.VK_CONTROL, _w.VK_WIN}, hf={_w.VK_CONTROL, _w.VK_WIN, _w.VK_SPACE})
    key(w32.VK_LCONTROL, injected=True)
    key(w32.VK_WIN, injected=True)
    key(w32.VK_WIN, up=True, injected=True)
    assert events == []


def test_hook_accepts_foreign_injected_keys():
    # Remote Desktop, On-Screen Keyboard, PowerToys/OEM remaps inject keys
    # without MOZHI's tag; they are real user input and must trigger the chord.
    events = []
    from mozhi.platform import win as _w
    svc, key, w32 = _hook_proc(events, ptt={_w.VK_CONTROL, _w.VK_WIN}, hf={_w.VK_CONTROL, _w.VK_WIN, _w.VK_SPACE})
    key(w32.VK_LCONTROL, injected=True, tagged=False)
    key(w32.VK_WIN, injected=True, tagged=False)
    assert [e[0] for e in events] == ["ptt_down"], events
    key(w32.VK_WIN, up=True, injected=True, tagged=False)
    assert [e[0] for e in events] == ["ptt_down", "ptt_tap"], events


def test_hook_new_press_during_previous_processing_not_clobbered():
    events = []
    from mozhi.platform import win as _w
    svc, key, w32 = _hook_proc(events, ptt={_w.VK_CONTROL, _w.VK_WIN}, hf={_w.VK_CONTROL, _w.VK_WIN, _w.VK_SPACE})
    key(w32.VK_LCONTROL); key(w32.VK_WIN)
    time.sleep(0.3)
    key(w32.VK_WIN, up=True); key(w32.VK_LCONTROL, up=True)     # ptt_down, ptt_up
    assert [e[0] for e in events] == ["ptt_down", "ptt_up"]
    # New press while the previous dictation is still finishing.
    key(w32.VK_LCONTROL); key(w32.VK_WIN)
    assert [e[0] for e in events] == ["ptt_down", "ptt_up", "ptt_down"]
    # Trailing "idle" of the previous dictation arrives: must NOT clear the hold.
    svc._on_status(Event("status", "idle"))
    assert svc._ptt_active is True
    # Pipeline accepts the new press ("recording"), then user releases.
    svc._on_status(Event("status", "recording"))
    time.sleep(0.3)
    key(w32.VK_WIN, up=True)
    assert [e[0] for e in events] == ["ptt_down", "ptt_up", "ptt_down", "ptt_up"], events
    key(w32.VK_LCONTROL, up=True)
    # Now the new session's idle does clear the state as usual.
    svc._on_status(Event("status", "idle"))
    assert svc._ptt_active is False and svc._hf_active is False


def test_hook_recovers_from_lost_keyup():
    events = []
    from mozhi.platform import win as _w
    svc, key, w32 = _hook_proc(events, ptt={_w.VK_CONTROL, _w.VK_WIN}, hf={_w.VK_CONTROL, _w.VK_WIN, _w.VK_SPACE})
    key(w32.VK_LCONTROL)          # down; key-up is never delivered
    key(w32.VK_LCONTROL)          # repeated down, but OS says the key is up
    key(w32.VK_WIN)               # extended Win key down
    assert [e[0] for e in events] == ["ptt_down"], events
    key(w32.VK_WIN, up=True)
    assert [e[0] for e in events] == ["ptt_down", "ptt_tap"], events


def test_hook_real_hardware_flags_ctrl_win_hold():
    import ctypes
    from mozhi.hotkeys.win_hook import HotkeyService
    from mozhi.platform import win as w32
    events = []
    bus = EventBus()
    for k in ("ptt_down", "ptt_up", "ptt_tap"):
        bus.subscribe(k, lambda e, k=k: events.append(k))
    svc = HotkeyService(bus, ptt_chord={w32.VK_CONTROL, w32.VK_WIN}, handsfree_chord={w32.VK_CONTROL, w32.VK_WIN, w32.VK_SPACE}, tap_guard_ms=250)
    proc = w32.HOOKPROC(svc._callback)

    def raw(vk, flags):
        kbd = w32.KBDLLHOOKSTRUCT()
        kbd.vkCode = vk
        kbd.flags = flags
        return proc(13, 0x0100 if not (flags & 0x80) else 0x0101, ctypes.byref(kbd))

    raw(0xA2, 0x00)            # left Ctrl down
    raw(0x5B, 0x01)            # left Win down (extended)
    assert events == ["ptt_down"], events
    time.sleep(0.3)
    raw(0x5B, 0x81)            # Win up (extended + up)
    assert events == ["ptt_down", "ptt_up"], events
    raw(0xA2, 0x80)            # Ctrl up
    assert events == ["ptt_down", "ptt_up"], events
    # Everything released: the same press works again (no stuck state).
    raw(0x5B, 0x01); raw(0xA2, 0x00)
    assert events == ["ptt_down", "ptt_up", "ptt_down"], events
    time.sleep(0.3)
    raw(0xA2, 0x80); raw(0x5B, 0x81)
    assert events == ["ptt_down", "ptt_up", "ptt_down", "ptt_up"], events


def test_hook_real_hardware_flags_handsfree():
    import ctypes
    from mozhi.hotkeys.win_hook import HotkeyService
    from mozhi.platform import win as w32
    events = []
    bus = EventBus()
    for k in ("ptt_down", "ptt_up", "handsfree_toggle"):
        bus.subscribe(k, lambda e, k=k: events.append((k, e.payload)))
    svc = HotkeyService(bus, ptt_chord={w32.VK_CONTROL, w32.VK_WIN}, handsfree_chord={w32.VK_CONTROL, w32.VK_WIN, w32.VK_SPACE}, tap_guard_ms=250)
    proc = w32.HOOKPROC(svc._callback)

    def raw(vk, flags):
        kbd = w32.KBDLLHOOKSTRUCT()
        kbd.vkCode = vk
        kbd.flags = flags
        return proc(13, 0x0100 if not (flags & 0x80) else 0x0101, ctypes.byref(kbd))

    raw(0xA2, 0x00); raw(0x5B, 0x01)                     # Ctrl, Win -> ptt_down
    raw(0x20, 0x00)                                      # Space -> hands-free ON
    assert ("handsfree_toggle", {"start": True}) in events, events
    raw(0x20, 0x80); raw(0x5B, 0x81); raw(0xA2, 0x80)    # release all: stays on
    assert not any(k == "ptt_up" for k, _ in events), events
    time.sleep(0.5)
    raw(0x20, 0x00); raw(0x5B, 0x01); raw(0xA2, 0x00)    # Space, Win, Ctrl again
    assert events[-1][0] == "handsfree_toggle" and events[-1][1]["start"] is False, events
    assert events[-1][1]["quick"] is False, events       # held > cancel window
    raw(0xA2, 0x80); raw(0x5B, 0x81); raw(0x20, 0x80)
    assert events[-1][0] == "handsfree_toggle" and events[-1][1]["start"] is False, events


def test_hook_handsfree_is_a_toggle():
    events = []
    from mozhi.platform import win as _w
    svc, key, w32 = _hook_proc(events, ptt={_w.VK_CONTROL, _w.VK_WIN}, hf={_w.VK_CONTROL, _w.VK_WIN, _w.VK_SPACE})
    key(w32.VK_LCONTROL); key(w32.VK_WIN); key(w32.VK_SPACE)   # chord press
    assert ("ptt_down", {}) in events
    assert ("handsfree_toggle", {"start": True}) in events
    # Releasing all keys must NOT stop hands-free.
    key(w32.VK_SPACE, up=True); key(w32.VK_WIN, up=True); key(w32.VK_CONTROL, up=True)
    assert not any(e[0] in ("ptt_up", "ptt_tap") for e in events)
    assert not any(e[0] == "handsfree_toggle" and e[1].get("start") is False for e in events)
    # Pressing the chord again toggles it off (right Ctrl works too).
    key(w32.VK_RCONTROL); key(w32.VK_WIN); key(w32.VK_SPACE)
    last_kind, last_payload = events[-1]
    assert last_kind == "handsfree_toggle" and last_payload["start"] is False, events
    # Pressed again within the 450 ms cancel window -> orchestrator cancels
    # silently instead of transcribing near-empty audio.
    assert last_payload["quick"] is True, events


# ------------------------------------------------------------------ Win32 / inserter regressions
def test_input_struct_abi():
    import ctypes
    from mozhi.platform import win as w32
    expected = 40 if ctypes.sizeof(ctypes.c_void_p) == 8 else 28
    assert ctypes.sizeof(w32.INPUT) == expected, ctypes.sizeof(w32.INPUT)


def test_clipboard_roundtrip_restores_previous():
    from mozhi.insert.inserter import Clipboard
    # Never destroy rich/non-text clipboard contents just to run a test.
    safe, previous = Clipboard.snapshot_text_only()
    if not safe:
        print("  (skipped: clipboard holds rich/non-text content)")
        return
    try:
        Clipboard.set_text("mozhi clipboard test ✓", private=True)
        assert Clipboard.get_text() == "mozhi clipboard test ✓"
    finally:
        if previous:
            Clipboard.set_text(previous)
        else:
            Clipboard.clear()


def test_clipboard_safe_format_classifier_and_private_clip():
    import win32clipboard
    import win32con
    from mozhi.insert.inserter import (
        Clipboard, _is_safe_text_formats, _PRIVATE_CLIPBOARD_FORMATS,
    )
    # Pure classifier cases
    assert _is_safe_text_formats([]) is True
    assert _is_safe_text_formats([
        win32con.CF_UNICODETEXT, win32con.CF_LOCALE,
        win32con.CF_TEXT, win32con.CF_OEMTEXT,
    ]) is True
    assert _is_safe_text_formats([win32con.CF_UNICODETEXT, win32con.CF_HDROP]) is False
    assert _is_safe_text_formats([win32con.CF_UNICODETEXT, 49161]) is False  # HTML Format
    assert _is_safe_text_formats([win32con.CF_DIB]) is False

    safe, previous = Clipboard.snapshot_text_only()
    if not safe:
        print("  (skipped live clipboard check: clipboard holds rich/non-text content)")
        return
    try:
        Clipboard.set_text("mozhi private clip probe", private=True)
        assert Clipboard.get_text() == "mozhi private clip probe"
        win32clipboard.OpenClipboard()
        try:
            names = set()
            fmt = 0
            while True:
                fmt = win32clipboard.EnumClipboardFormats(fmt)
                if not fmt:
                    break
                try:
                    names.add(win32clipboard.GetClipboardFormatName(fmt))
                except Exception:
                    pass
        finally:
            win32clipboard.CloseClipboard()
        for expected in _PRIVATE_CLIPBOARD_FORMATS:
            assert expected in names, (expected, names)
    finally:
        if previous:
            Clipboard.set_text(previous)
        else:
            Clipboard.clear()


def test_diag_log_writes_asynchronously_and_flushes():
    from mozhi.platform.diag import DiagLog
    tmp = tempfile.NamedTemporaryFile(suffix=".log", delete=False)
    tmp.close()
    path = Path(tmp.name)
    log = DiagLog(path=path)
    try:
        log.write("status: async diag probe")
        assert log.flush(2.0), "writer thread did not flush in time"
        text = path.read_text(encoding="utf-8")
        assert "status: async diag probe" in text, text
    finally:
        log.close()
        try:
            os.unlink(path)
        except OSError:
            pass


def test_rules_do_not_corrupt_ordinary_period_and_comma_phrases():
    cases = [
        "The training period was hard.",
        "This is a comma-separated list.",
        "We are launching a new line of products.",
        "She got her period.",
        "The training period.",
        "Put this in column a colon b.",
    ]
    for s in cases:
        out = apply_rules(s).final_text
        assert out == s, (s, out)


def test_styles_preserve_meaning_in_ambiguous_phrases():
    from mozhi.editing.style import apply_style
    # Formal: "cause" as a noun and "kind of" / "a bit of" as noun phrases.
    for s in (
        "We need to find the root cause.",
        "What kind of car is that?",
        "We have a bit of time.",
    ):
        out = apply_style(s, "formal")
        assert out == s, (s, out)
    # Concise: "literally" is real emphasis unless comma-set-off.
    out = apply_style("I literally ran five miles.", "concise")
    assert "literally" in out, out
    out = apply_style("Basically, I literally ran five miles.", "concise")
    assert out.startswith("I literally ran"), out
    # Unambiguous casual reductions still expand in formal mode.
    out = apply_style("I am tired cuz I ran.", "formal")
    assert "because" in out.lower(), out
    out = apply_style("I am tired 'cause I ran.", "formal")
    assert "because" in out.lower(), out


def test_single_instance_show_event_roundtrip():
    from mozhi.platform.win import (
        CloseHandle, create_show_event, signal_existing_instance, wait_show_event,
    )
    name = f"Local\\MOZHI_TestShowEvent_{os.getpid()}"
    handle = create_show_event(name)
    assert handle, "could not create named show event"
    try:
        assert wait_show_event(handle, 0) is False
        assert signal_existing_instance(name) is True
        assert wait_show_event(handle, 1000) is True
        # Auto-reset event is consumed by the wait above.
        assert wait_show_event(handle, 0) is False
    finally:
        CloseHandle(handle)


def test_elevation_check_runs():
    import os
    from mozhi.platform import win as w32
    # Own process must be queryable and return a bool
    val = w32.is_process_elevated(os.getpid())
    assert isinstance(val, bool)


# ------------------------------------------------------------------ style / formal tests
def test_style_formal_transforms_casual_speech():
    from mozhi.editing.style import apply_style
    from mozhi.editing.rules import apply_rules
    raw = "hey yeah um i'm gonna check that doc asap, no wait, tomorrow morning and i'll get back to you btw thanks bro"
    cleaned = apply_rules(raw).final_text
    formal = apply_style(cleaned, "formal")
    low = formal.lower()
    assert "i am going to" in low, formal
    assert "gonna" not in low, formal
    assert "i'm" not in low, formal
    assert "i'll" not in low, formal
    assert "as soon as possible" in low, formal
    assert "by the way" in low, formal
    assert "thank you" in low, formal
    assert "bro" not in low, formal
    assert formal.endswith("."), formal


def test_style_formal_expands_contractions_and_questions():
    from mozhi.editing.style import apply_style
    out = apply_style("can you check if it's ready because we don't wanna miss the deadline", "formal")
    assert "Could you" in out, out
    assert "it is" in out, out
    assert "do not want to" in out, out
    assert out.endswith("?"), out


def test_style_concise_trims_wordiness():
    from mozhi.editing.style import apply_style
    out = apply_style("I just wanted to reach out and say in order to finish due to the fact that we are able to start", "concise")
    assert "due to the fact that" not in out.lower(), out
    assert "in order to" not in out.lower(), out
    assert "because" in out.lower(), out
    assert "can start" in out.lower(), out


def test_style_email_breaks_greeting_and_signoff():
    from mozhi.editing.style import apply_style
    out = apply_style("hey Sarah i'm gonna send the report tomorrow best regards", "email")
    assert "\n\n" in out, repr(out)
    assert out.startswith("Hello Sarah,"), repr(out)
    assert "I am going to" in out, repr(out)
    assert "Best regards" in out, repr(out)


def test_rules_spoken_punctuation_guards_real_phrases():
    r = apply_rules("we have a grace period of two weeks during this time period")
    assert "period" in r.final_text.lower(), r.final_text
    assert ". of" not in r.final_text, r.final_text


def test_rules_capitalizes_pronoun_i_and_after_newline():
    r = apply_rules("i think i'm ready new line i will start now")
    assert r.final_text == "I think I'm ready\nI will start now", repr(r.final_text)


def test_custom_replacements():
    ed = TextEditor(style="natural", replacements={"cube net ease": "Kubernetes", "postgres": "PostgreSQL"})
    final, method, _w = ed.edit("we run cube net ease and postgres.")
    assert "Kubernetes" in final and "PostgreSQL" in final, final


# ------------------------------------------------------------------ audio & ASR guard tests
def test_preprocess_pcm_boosts_quiet_mic_not_silence():
    import numpy as np
    from mozhi.speech.transcriber import preprocess_pcm
    t = np.arange(16000, dtype=np.float32) / 16000.0
    # Quiet speech-level tone (~-34 dBFS)
    quiet = (0.02 * np.sin(2 * np.pi * 440 * t) * 32767).astype(np.int16).tobytes()
    out_q, raw_db = preprocess_pcm(quiet, normalize=True)
    rms_out = float(np.sqrt(np.mean(out_q ** 2)))
    assert raw_db < -30.0, raw_db
    assert rms_out > 0.08, rms_out
    # Pure near-silence must NOT be amplified into noise
    silent = (0.0005 * np.sin(2 * np.pi * 440 * t) * 32767).astype(np.int16).tobytes()
    out_s, _ = preprocess_pcm(silent, normalize=True)
    assert float(np.sqrt(np.mean(out_s ** 2))) < 0.002


def test_hallucination_guard():
    from mozhi.speech.transcriber import is_likely_hallucination
    # Low-confidence silence hallucination -> dropped
    assert is_likely_hallucination("Thank you.", no_speech_prob=0.8, avg_logprob=-1.2) is True
    assert is_likely_hallucination("[BLANK_AUDIO]", no_speech_prob=0.1, avg_logprob=-0.2) is True
    # Clear genuine "Thank you." -> kept!
    assert is_likely_hallucination("Thank you.", no_speech_prob=0.05, avg_logprob=-0.25, rms_db=-20.0) is False
    # Normal sentence -> kept!
    assert is_likely_hallucination("Please send me the deck.", no_speech_prob=0.1, avg_logprob=-0.3, rms_db=-22.0) is False


def test_ollama_loopback_validation():
    from mozhi.editing.llm import is_loopback_url
    assert is_loopback_url("http://127.0.0.1:11434") is True
    assert is_loopback_url("http://localhost:11434") is True
    assert is_loopback_url("https://example.com") is False
    assert is_loopback_url("http://192.168.1.5:11434") is False


def test_bus_error_subscriber_no_recursion():
    bus = EventBus()
    calls = []
    def bad(_e):
        calls.append(1)
        raise RuntimeError("boom")
    bus.subscribe("error", bad)
    bus.publish(Event("error", {"code": "X"}))
    assert len(calls) == 1


def test_dictionary_upsert_and_history_stats():
    from mozhi.storage.repositories import DictationRepository, DictionaryRepository
    tmp = tempfile.NamedTemporaryFile(suffix=".sqlite", delete=False)
    tmp.close()
    try:
        conn = connect(Path(tmp.name))
        drepo = DictionaryRepository(conn)
        drepo.add("cube net ease", "kubernetes-old")
        drepo.add("cube net ease", "Kubernetes")  # must upsert cleanly, not raise IntegrityError
        assert drepo.all_map()["cube net ease"] == "Kubernetes"
        hrepo = DictationRepository(conn)
        hrepo.save("one two", "One two.", "rules:formal", 100, 1.0)
        hrepo.save("three four five", "Three four five.", "rules:natural", 200, 2.0)
        st = hrepo.stats()
        assert st["count"] == 2 and st["total_words"] == 5 and st["avg_latency_ms"] == 150
        found = hrepo.search("three")
        assert len(found) == 1 and "Three" in found[0].final_text
        conn.close()
    finally:
        os.unlink(tmp.name)


if __name__ == "__main__":
    import traceback
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    passed = failed = 0
    for t in tests:
        try:
            t()
            passed += 1
            print(f"PASS {t.__name__}")
        except Exception:
            failed += 1
            print(f"FAIL {t.__name__}")
            traceback.print_exc()
    print(f"\n{passed} passed, {failed} failed")
    sys.exit(1 if failed else 0)
