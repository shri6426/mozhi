"""Live transcription, model downloads, text guards, and Hub behaviour.

Nothing here needs a microphone, a model, or a network connection.
"""

from __future__ import annotations

import threading
import time

import numpy as np
import pytest

from mozhi.audio.capture import AudioCapture
from mozhi.core.bus import Event, EventBus
from mozhi.core.orchestrator import Orchestrator
from mozhi.speech import live, models
from mozhi.speech.live import LiveSession, join_phrases
from mozhi.speech.transcriber import strip_trailing_junk


# ---------------------------------------------------------------- text guards
@pytest.mark.parametrize("parts, expected", [
    (["If I release.", "that bob"], "If I release that bob"),
    (["I have here...", "A pendulum."], "I have here a pendulum."),
    (["I met", "Priya today."], "I met Priya today."),
    (["You'd be dead.", "150 joules is enough."], "You'd be dead. 150 joules is enough."),
    (["Done.", "The next one."], "Done. The next one."),
    (["", "Hello.", "  "], "Hello."),
])
def test_join_phrases(parts, expected):
    assert join_phrases(parts) == expected


@pytest.mark.parametrize("text, expected", [
    ("of energy. . . . . . .", "of energy."),
    ("the brothels. // // // //", "the brothels."),
    ("Wait...", "Wait..."),
    ("a - b - c", "a - b - c"),
    ("Version 2.0.", "Version 2.0."),
])
def test_strip_trailing_junk(text, expected):
    assert strip_trailing_junk(text) == expected


# ---------------------------------------------------------------- capture
def _record(cap: AudioCapture, samples: np.ndarray) -> None:
    for i in range(0, len(samples), 320):
        cap._callback(samples[i:i + 320, None], 320, None, None)


def _open(cap: AudioCapture) -> None:
    cap._frames, cap._total_samples, cap._dropped_samples = [], 0, 0
    cap._active = True


def test_read_from_does_not_consume_the_recording():
    cap = AudioCapture()
    _open(cap)
    x = np.linspace(-0.5, 0.5, 3200, dtype=np.float32)
    _record(cap, x)
    tail, end = cap.read_from(2500)
    assert end == 3200 and len(tail) == 700 * 2
    full = cap.stop()
    assert len(full) == 3200 * 2 and full.endswith(tail)
    assert cap.last_total == 3200


def test_positions_stay_correct_after_the_buffer_cap_drops_audio():
    cap = AudioCapture(max_buffer_s=0.1)  # 1600 samples
    _open(cap)
    _record(cap, np.zeros(3200, dtype=np.float32))
    tail, end = cap.read_from(3000)
    assert end == 3200 and len(tail) == 200 * 2
    assert len(cap.stop()) == 1600 * 2 and cap.last_total == 3200


# ---------------------------------------------------------------- live session
@pytest.fixture
def energy_vad(monkeypatch):
    """Loud is speech, quiet is silence: deterministic and model-free."""
    def probs(samples):
        n = len(samples) // 512
        blocks = np.asarray(samples[:n * 512]).reshape(n, 512) if n else np.zeros((0, 512))
        return (np.abs(blocks).max(axis=1) > 0.05).astype(np.float32) if n else np.zeros(0)
    monkeypatch.setattr(live, "speech_probs", probs)


def _sound(*spans):
    """(seconds, loud?) pairs to float32 audio."""
    return np.concatenate([
        np.full(int(s * 16000), 0.3 if loud else 0.0, dtype=np.float32) for s, loud in spans
    ])


class Heard:
    """Transcriber stand-in that records how much audio each call received."""

    def __init__(self):
        self.seconds: list[float] = []

    def __call__(self, pcm, *, language=None, initial_prompt=None):
        self.seconds.append(round(len(pcm) / 32000, 1))
        return f"Part{len(self.seconds)}.", {"engine_ms": 5, "language": "en"}


def test_long_phrase_is_committed_and_only_the_tail_is_left(energy_vad):
    cap, heard = AudioCapture(), Heard()
    _open(cap)
    session = LiveSession(cap, heard)
    session.start()
    _record(cap, _sound((8, True), (0.8, False)))
    deadline = time.monotonic() + 5
    while not session._parts and time.monotonic() < deadline:
        time.sleep(0.02)
    assert session._parts == ["Part1."]
    _record(cap, _sound((2, True)))
    text, meta = session.finish(cap.stop())
    assert text == "Part1. Part2."
    assert heard.seconds[0] > 8 and heard.seconds[-1] < 3
    assert meta["live_chunks"] == 1


def test_preview_is_reused_only_if_nothing_more_was_said(energy_vad):
    for extra, calls in ((_sound((0.3, False)), 1), (_sound((0.3, True)), 2)):
        cap, heard = AudioCapture(), Heard()
        _open(cap)
        session = LiveSession(cap, heard)
        _record(cap, _sound((2, True), (0.7, False)))
        session._step()
        assert session._preview is not None and heard.seconds == [2.7]
        _record(cap, extra)
        session._thread = threading.Thread(target=lambda: None)
        session._thread.start()
        text, meta = session.finish(cap.stop())
        assert len(heard.seconds) == calls
        assert text == f"Part{calls}." and meta["preview_used"] is (calls == 1)


def test_silence_never_reaches_the_engine_while_recording(energy_vad):
    cap, heard = AudioCapture(), Heard()
    _open(cap)
    session = LiveSession(cap, heard)
    _record(cap, _sound((9, False)))
    session._step()
    assert heard.seconds == []


class _Editor:
    def edit(self, raw, context=None):
        return raw, "raw", []


class _Inserter:
    def __init__(self):
        self.texts = []

    def insert(self, text):
        self.texts.append(text)
        return True, None


class _Capture(AudioCapture):
    def start(self):
        _open(self)
        _record(self, _sound((1, True)))

    def cancel(self):
        self._active = False


class _Transcriber:
    ready = True

    def is_ready(self):
        return self.ready

    def warmup(self):
        pass

    def transcribe(self, pcm, *, language=None, initial_prompt=None):
        return "whole clip", {}


def _dictate(transcriber):
    bus, ins, errors = EventBus(), _Inserter(), []
    bus.subscribe("error", lambda e: errors.append(e.payload["code"]))
    orch = Orchestrator(bus, _Capture(), transcriber, _Editor(), ins)
    orch.start()
    bus.publish(Event("ptt_down", {}))
    bus.publish(Event("ptt_up", {}))
    time.sleep(0.3)
    orch.wait_idle()
    orch.stop()
    return ins.texts, errors


def test_live_failure_falls_back_to_the_whole_recording(monkeypatch):
    def broken(self, pcm, should_stop=None):
        raise RuntimeError("boom")
    monkeypatch.setattr(LiveSession, "finish", broken)
    assert _dictate(_Transcriber()) == (["whole clip"], [])


def test_missing_model_is_reported_before_recording():
    tr = _Transcriber()
    tr.ready = False
    assert _dictate(tr) == ([], ["MODEL_MISSING"])


# ---------------------------------------------------------------- downloads
@pytest.mark.parametrize("model_id", ["base.en", models.PARAKEET_ID])
def test_download_lands_where_is_downloaded_looks(model_id, tmp_path, monkeypatch):
    """v0.2.0 saved to local_dir but checked the cache, so every download 'failed'."""
    import huggingface_hub

    monkeypatch.setattr(models, "models_dir", lambda: tmp_path)

    def fake_snapshot(repo_id, *, cache_dir=None, local_dir=None, **_kw):
        root = tmp_path if local_dir else (
            tmp_path / ("models--" + repo_id.replace("/", "--")) / "snapshots" / "abc"
        )
        assert cache_dir or local_dir
        root.mkdir(parents=True, exist_ok=True)
        for name in ("model.bin", "config.json", "tokenizer.json", "vocabulary.txt",
                     *models._PARAKEET_FILES):
            (root / name).write_bytes(b"x")
        return str(root)

    monkeypatch.setattr(huggingface_hub, "snapshot_download", fake_snapshot)
    assert not models.is_downloaded(model_id)
    models.download(model_id)
    assert models.is_downloaded(model_id)


# ---------------------------------------------------------------- Hub
@pytest.fixture
def hub(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication
    from mozhi.storage.db import connect
    from mozhi.ui.hub import main_window

    monkeypatch.setattr(main_window, "input_devices", lambda: [])
    app = QApplication.instance() or QApplication([])
    saved: dict[str, str] = {}
    conn = connect(tmp_path / "t.sqlite")
    window = main_window.HubWindow(
        app=app, bus=EventBus(), on_record_toggle=lambda: None, on_quit=lambda: None,
        settings={}, save_setting=saved.__setitem__, conn=conn,
    )
    window.saved = saved
    yield window
    window.deleteLater()
    conn.close()


def test_every_page_opens_in_every_theme(hub):
    from mozhi.ui.theme import THEMES

    for theme in (*THEMES, "system"):
        hub._apply_theme(theme, "cobalt")
        for page in range(hub._stack.count()):
            hub._switch_page(page)
            assert not hub.grab().isNull()
    assert hub.saved["theme"] == "system"


def test_words_appear_while_speaking_and_vanish_on_cancel(hub):
    hub._on_status("recording")
    hub._on_partial("hello there")
    assert hub._dictate_final.toPlainText() == "hello there"
    hub._on_status("idle")
    assert hub._dictate_final.toPlainText() == ""


def test_finished_dictation_is_shown_and_saved(hub):
    hub._on_status("recording")
    hub._on_status("idle")
    hub._on_dictation_done({"raw": "um hi", "final": "Hi.", "latency_ms": 640, "audio_s": 1.0})
    assert hub._dictate_final.toPlainText() == "Hi."
    assert hub._final_meta_badge.text() == "1 word in 0.6 s"
    hub._switch_page(hub.PAGE_HISTORY)
    assert hub._history_list.count() == 1
    assert hub._hist_raw_view.toPlainText() == "um hi"


def test_switches_save_settings(hub):
    before = len(hub.saved)
    for sw in hub._switches:
        sw.toggle()
    assert hub.saved["live_transcription"] == "false"
    assert hub.saved["flow_bar_show_style"] == "true"
    assert len(hub.saved) > before


def test_onboarding_walks_to_the_end():
    from PySide6.QtWidgets import QApplication
    from mozhi.ui.onboarding import OnboardingWizard

    _app = QApplication.instance() or QApplication([])
    wizard = OnboardingWizard(devices=[{"index": 3, "name": "Mic"}], default_device_index=3)
    for _ in range(3):
        wizard._next()
    assert wizard.result() == 1
    assert wizard.selected_mic_index() == 3
    assert wizard.selected_style_id() == "natural"
