"""MOZHI application composition root.

Wires: event bus, orchestrator, audio capture, Faster-Whisper transcriber
(using its bundled Silero VAD asset), deterministic editor, inserter, hotkey
service (Win+Shift default + live presets), session-lock watcher, hub window,
tray, tiny morphing flow bar, themes/accents, chimes, and storage.
"""

from __future__ import annotations

import queue
import sys
import threading
from contextlib import contextmanager

from PySide6.QtCore import QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from . import __version__
from ._streams import ensure_std_streams
from .platform.diag import DiagLog
from .platform.win import (
    CloseHandle,
    create_show_event,
    create_single_instance_mutex,
    is_admin,
    signal_existing_instance,
    wait_show_event,
)
from .core.bus import EventBus, Event
from .core.state import SessionState
from .core.orchestrator import Orchestrator, OrchestratorConfig
from .hotkeys import HotkeyService, get_shortcut_preset, DEFAULT_PRESET_ID
from .audio.capture import AudioCapture as SoundDeviceCapture
from .audio.chime import play_start_chime, play_stop_chime
from .speech.transcriber import FasterWhisperTranscriber
from .speech.models import download, get_model_entry, is_downloaded, model_path
from .editing import TextEditor, RuleConfig, normalize_style
from .insert import Inserter as WinInserter
from .storage import (
    connect,
    DictationRepository,
    DictionaryRepository,
    SettingsRepository,
    enforce_retention,
)
from .ui.theme import (
    APP_ICON_PATH,
    apply_palette,
    DEFAULT_THEME_ID,
    DEFAULT_ACCENT_ID,
)
from .ui.flow_bar import FlowBar
from .ui.tray import TrayIcon
from .ui.hub.main_window import HubWindow
from .ui.onboarding import OnboardingWizard
from .ui.session_watch import SessionLockWatcher


class ModelManager:
    """One-time model download + warm-up on one background worker."""

    def __init__(self, bus: EventBus, transcriber=None) -> None:
        self.bus = bus
        self.transcriber = transcriber
        self.current_model: str = "base.en"
        self._queue: "queue.Queue[tuple[str, object]]" = queue.Queue()
        self._worker = threading.Thread(target=self._loop, daemon=True, name="mozhi-model")
        self._worker.start()

    def ensure(self, model_id: str, callback=None) -> None:
        self._queue.put((model_id, callback))

    def _loop(self) -> None:
        while True:
            model_id, callback = self._queue.get()
            ok = self._run(model_id)
            if callback:
                try:
                    callback(ok)
                except Exception:
                    pass

    @contextmanager
    def _report_progress(self, model_id: str):
        """Publish download percentage by watching the cache folder grow."""
        entry = get_model_entry(model_id)
        expected = (entry.size_mb if entry else 0) * 1_000_000
        blobs = model_path(model_id) / "blobs"
        done = threading.Event()

        def watch() -> None:
            while not done.wait(0.5):
                try:
                    size = sum(f.stat().st_size for f in blobs.iterdir() if f.is_file())
                except OSError:
                    size = 0
                pct = min(99, int(size * 100 / expected)) if expected else 0
                self.bus.publish(Event("download_progress", {"model": model_id, "percent": pct}))

        threading.Thread(target=watch, daemon=True, name="mozhi-progress").start()
        try:
            yield
        finally:
            done.set()

    def _run(self, model_id: str) -> bool:
        tr = self.transcriber
        try:
            if not is_downloaded(model_id):
                self.bus.publish(Event("status", f"Downloading {model_id} model…"))
                # Download-only: never construct a throwaway model here. The
                # real transcriber loads the weights once, after the UI
                # actually switches to it.
                with self._report_progress(model_id):
                    download(model_id)
                if not is_downloaded(model_id):
                    raise RuntimeError("Download finished but required model files are missing")
                # If this model is NOT the active transcriber's model, the
                # download is complete and the callback/UI will activate it
                # through the normal settings path. Do not load it twice.
                if tr is None or getattr(tr, "model_name", None) != model_id:
                    return True
            if tr is None or getattr(tr, "model_name", None) != model_id:
                # Downloaded for later use; nothing to load right now.
                return True
            self.bus.publish(Event("status", f"Loading {model_id}…"))
            tr.warmup()
            self.current_model = model_id
            self.bus.publish(Event("status", "Model ready"))
            return True
        except Exception as exc:  # noqa: BLE001
            self.bus.publish(Event("error", {"code": "MODEL_LOAD_FAILED", "message": str(exc)}))
            return False


class MozhiApp:
    def __init__(self) -> None:
        self._mutex = create_single_instance_mutex()
        if self._mutex is None:
            # Ask the running instance to show/focus its Hub, then exit quietly.
            signal_existing_instance()
            print("MOZHI is already running — focusing the existing window.", file=sys.stderr)
            sys.exit(0)

        self._show_event = create_show_event()
        self.app = QApplication(sys.argv)
        try:
            self.app.setWindowIcon(QIcon(APP_ICON_PATH))
        except Exception:
            pass

        self.bus = EventBus()
        self.diag = DiagLog(self.bus)

        # Storage
        self.conn = connect()
        self.dictation_repo = DictationRepository(self.conn)

        # Settings
        settings = self._load_settings()
        self.settings = settings
        # Apply saved retention at startup (e.g. 24h rows expired while MOZHI
        # was closed; "never" clears anything left from an older setting).
        try:
            enforce_retention(settings.get("retention", "store"), self.conn)
        except Exception:
            pass

        # Apply saved theme & accent before constructing widgets
        active_theme = apply_palette(
            self.app,
            settings.get("theme", DEFAULT_THEME_ID),
            settings.get("accent", DEFAULT_ACCENT_ID),
        )

        # Audio capture
        mic_index = self._parse_mic_index(settings.get("mic_index"))
        self.capture = SoundDeviceCapture(device=mic_index, max_buffer_s=300.0)

        # Transcriber (uses Faster-Whisper's bundled Silero VAD ONNX asset)
        model_id = settings.get("model", "base.en")
        beam_size = self._parse_int(settings.get("beam_size", "5"), 5)
        device_pref = settings.get("device", "auto")
        self.transcriber = FasterWhisperTranscriber(
            model_name=model_id,
            device=device_pref,
            beam_size=beam_size,
            normalize_audio=settings.get("normalize_audio", "true") == "true",
            hallucination_guard=settings.get("hallucination_guard", "true") == "true",
        )
        self.model_manager = ModelManager(self.bus, transcriber=self.transcriber)

        # Editor + writing style + custom replacements (deterministic, no LLM)
        rule_cfg = RuleConfig(
            spoken_punctuation=settings.get("spoken_punctuation", "true") == "true",
            disfluency=settings.get("disfluency", "true") == "true",
        )
        active_style = normalize_style(settings.get("style", "natural"))
        self.editor = TextEditor(
            cfg=rule_cfg,
            rules_enabled=settings.get("rules_enabled", "true") == "true",
            style=active_style,
            replacements=self._load_replacements(),
        )

        # Inserter
        self.inserter = WinInserter(
            enable_typing_fallback=settings.get("typing_fallback", "true") == "true",
            restore_clipboard=settings.get("clipboard_restore", "true") == "true",
        )

        # Orchestrator
        self.orchestrator = Orchestrator(
            bus=self.bus,
            capture=self.capture,
            transcriber=self.transcriber,
            editor=self.editor,
            inserter=self.inserter,
            config=OrchestratorConfig(
                model=model_id,
                language=settings.get("language") or None,
                initial_prompt=self._build_initial_prompt(settings),
                style=active_style,
                auto_copy_on_no_target=settings.get("auto_copy_no_target", "true") == "true",
                live=settings.get("live_transcription", "true") == "true",
            ),
        )
        self.orchestrator.start()

        # Optional subtle chime on recording start / stop
        self._chime_prev_state = "idle"
        self.bus.subscribe("status", self._maybe_chime)

        preset = get_shortcut_preset(settings.get("shortcut_preset", DEFAULT_PRESET_ID))

        self.diag.write(
            f"startup model={model_id} backend={self.transcriber.active_backend_label()} "
            f"beam={beam_size} style={active_style} shortcut={preset.id} "
            f"theme={active_theme.palette.id}/{active_theme.accent.id} "
            f"mic={mic_index if mic_index is not None else 'default'} "
            f"admin={is_admin()} retention={settings.get('retention')}"
        )

        # UI
        self.flow_bar = FlowBar(level_provider=lambda: self.capture.level())
        self.tray = TrayIcon(
            self.app,
            initial_style=active_style,
            accent_color=active_theme.accent.hex,
            shortcut_label=preset.label,
        )
        self.hub = HubWindow(
            app=self.app,
            bus=self.bus,
            on_record_toggle=self._toggle_recording,
            on_quit=self.quit,
            model_manager=self.model_manager,
            settings=self.settings,
            save_setting=self._save_setting,
            orchestrator=self.orchestrator,
            conn=self.conn,
        )
        self.hub.set_flow_bar(self.flow_bar)
        self.hub.set_tray(self.tray)

        # Real Windows session-lock/shutdown notifications. The orchestrator
        # already knows how to cancel; this is the production publisher that
        # was previously missing (tests published the event manually).
        self._session_watch = None
        try:
            self._session_watch = SessionLockWatcher(self.bus, self.hub, parent=self.hub)
        except Exception as exc:  # noqa: BLE001
            self.diag.write(f"session_watch_unavailable: {type(exc).__name__}")

        # Tray signals
        self.tray.open_hub.connect(lambda: self.hub.switch_page(HubWindow.PAGE_DICTATE))
        self.tray.open_settings.connect(lambda: self.hub.switch_page(HubWindow.PAGE_SETTINGS))
        self.tray.open_models.connect(lambda: self.hub.switch_page(HubWindow.PAGE_MODELS))
        self.tray.style_selected.connect(self.hub._select_style)
        self.tray.toggle_recording.connect(self._toggle_recording)
        self.tray.quit_app.connect(self.quit)

        # Global hotkeys (Win + Shift default, live reconfigurable via Customize)
        self.hotkeys = HotkeyService(
            bus=self.bus,
            ptt_chord=preset.ptt_vks,
            handsfree_chord=preset.hf_vks,
            tap_guard_ms=self._parse_int(settings.get("tap_guard_ms", "250"), 250),
        )
        self.hotkeys.start()

        # Shortcut changes made mid-dictation are applied once idle, so the
        # active hold/hands-free session can finish and release cleanly.
        self._pending_hotkey_chords: tuple | None = None
        self._hotkey_apply_timer = QTimer(self.app)
        self._hotkey_apply_timer.setInterval(120)
        self._hotkey_apply_timer.timeout.connect(self._apply_pending_hotkeys)
        self._hotkey_apply_timer.start()

        # Poll the single-instance show event from the UI thread so launching
        # MOZHI again focuses the existing Hub instead of silently doing nothing.
        # Started before onboarding so a second launch while the modal wizard is
        # open raises the wizard too (its exec() runs a nested event loop).
        self._show_timer = QTimer(self.app)
        self._show_timer.setInterval(300)
        self._show_timer.timeout.connect(self._poll_show_request)
        self._show_timer.start()

        # Onboarding on first run
        self._first_run = settings.get("onboarded", "false") == "false"
        if self._first_run:
            self._show_onboarding()
        else:
            self.hub.show()
            if (
                settings.get("flow_bar_pos", "bottom") != "hidden"
                and settings.get("flow_bar_idle", "pill") != "hidden"
            ):
                self.flow_bar.show()

        # Warm already-downloaded model in background
        try:
            if is_downloaded(model_id):
                self.model_manager.ensure(model_id)
        except Exception:
            pass

    # ---------------------------------------------------------------- helpers
    def _apply_pending_hotkeys(self) -> None:
        pending = self._pending_hotkey_chords
        if not pending or not hasattr(self, "hotkeys"):
            return
        if self.orchestrator.session.state != SessionState.IDLE:
            return
        try:
            if self.hotkeys.set_chords(*pending):
                self._pending_hotkey_chords = None
                self.diag.write("shortcut_preset_applied_after_idle")
        except Exception:
            pass

    def _poll_show_request(self) -> None:
        if not wait_show_event(self._show_event, 0):
            return
        try:
            self.diag.write("show_requested")
            target = QApplication.activeModalWidget() or self.hub
            if target.isMinimized():
                target.showNormal()
            else:
                target.show()
            target.raise_()
            target.activateWindow()
        except Exception:
            pass

    def _maybe_chime(self, event: Event) -> None:
        st = event.payload
        if not isinstance(st, str):
            return
        prev = self._chime_prev_state
        if st in ("recording", "processing", "idle", "no_speech", "error"):
            self._chime_prev_state = st
        if self.settings.get("sound_chime", "true") != "true":
            return
        if st == "recording" and prev != "recording":
            play_start_chime()
        elif st == "processing" and prev == "recording":
            play_stop_chime()

    @staticmethod
    def _parse_int(val, fallback: int) -> int:
        try:
            return int(val)
        except (TypeError, ValueError):
            return fallback

    @staticmethod
    def _parse_mic_index(val) -> int | None:
        if val in (None, ""):
            return None
        try:
            return int(val)
        except (TypeError, ValueError):
            return None

    def _load_replacements(self) -> dict[str, str]:
        try:
            return {k: v for k, v in DictionaryRepository(self.conn).all_map().items() if v}
        except Exception:
            return {}

    # ---------------------------------------------------------------- settings
    def _load_settings(self) -> dict:
        repo = SettingsRepository(self.conn)
        defaults = {
            "onboarded": "false",
            "model": "base.en",
            "mic_index": "",
            "language": "",
            "device": "auto",
            "beam_size": "5",
            "normalize_audio": "true",
            "hallucination_guard": "true",
            "live_transcription": "true",
            "style": "natural",
            "theme": DEFAULT_THEME_ID,
            "accent": DEFAULT_ACCENT_ID,
            "shortcut_preset": DEFAULT_PRESET_ID,
            "sound_chime": "true",
            "flow_bar_pos": "bottom",
            "flow_bar_idle": "pill",
            "flow_bar_size": "small",
            "flow_bar_opacity": "0.75",
            "flow_bar_show_style": "false",
            "rules_enabled": "true",
            "spoken_punctuation": "true",
            "disfluency": "true",
            "dictionary_vocab": "",
            "typing_fallback": "true",
            "clipboard_restore": "true",
            "auto_copy_no_target": "true",
            "tap_guard_ms": "250",
            "retention": "store",
        }
        stored = repo.all()
        return {k: stored.get(k, v) for k, v in defaults.items()}

    def _save_setting(self, key: str, value: str) -> None:
        SettingsRepository(self.conn).set(key, value)
        self.settings[key] = value
        if key == "shortcut_preset":
            preset = get_shortcut_preset(value)
            if hasattr(self, "hotkeys"):
                chords = (preset.ptt_vks, preset.hf_vks)
                active = self.orchestrator.session.state != SessionState.IDLE
                if not active and self.hotkeys.set_chords(*chords):
                    self._pending_hotkey_chords = None
                    self.diag.write(f"shortcut_changed preset={preset.id}")
                else:
                    # Never rewire chords under an active hold/hands-free
                    # session: key-up would be ignored and recording could
                    # hang until the soft limit. Apply after returning to idle.
                    self._pending_hotkey_chords = chords
                    self.diag.write(f"shortcut_change_deferred preset={preset.id}")
        elif key == "style":
            sid = normalize_style(value)
            self.editor.style = sid
            self.orchestrator.config.style = sid
            self.diag.write(f"style_changed mode={sid}")
        elif key == "rules_enabled":
            self.editor.rules_enabled = (value == "true")
        elif key == "spoken_punctuation":
            self.editor.cfg.spoken_punctuation = (value == "true")
        elif key == "disfluency":
            self.editor.cfg.disfluency = (value == "true")
        elif key == "clipboard_restore":
            self.inserter.restore_clipboard = (value == "true")
        elif key == "typing_fallback":
            self.inserter.enable_typing_fallback = (value == "true")
        elif key == "auto_copy_no_target":
            self.orchestrator.config.auto_copy_on_no_target = (value == "true")
        elif key == "language":
            self.orchestrator.config.language = value.strip() or None
        elif key == "beam_size":
            self.transcriber.beam_size = max(1, min(self._parse_int(value, 5), 10))
        elif key == "live_transcription":
            self.orchestrator.config.live = (value == "true")
        elif key == "normalize_audio":
            self.transcriber.normalize_audio = (value == "true")
        elif key == "hallucination_guard":
            self.transcriber.hallucination_guard = (value == "true")
        elif key == "device":
            if self.orchestrator.session.state == SessionState.IDLE:
                self.transcriber.set_device_preference(value)
                if is_downloaded(self.transcriber.model_name):
                    self.model_manager.ensure(self.transcriber.model_name)
        elif key == "dictionary_vocab":
            self.orchestrator.config.initial_prompt = self._build_initial_prompt(self.settings)
        elif key == "mic_index":
            try:
                try:
                    self.capture.cancel()
                except Exception:
                    pass
                self.capture = SoundDeviceCapture(
                    device=self._parse_mic_index(value), max_buffer_s=300.0
                )
                self.orchestrator.capture = self.capture
                self.flow_bar.set_level_provider(lambda: self.capture.level())
                self.diag.write(f"mic_changed device={value or 'default'}")
            except Exception:
                pass
        elif key == "model":
            if self.orchestrator.session.state == SessionState.IDLE:
                self.transcriber.model_name = value
                self.transcriber.unload()
                self.model_manager.ensure(value)

    @staticmethod
    def _build_initial_prompt(settings: dict) -> str | None:
        vocab = (settings.get("dictionary_vocab") or "").strip()
        return vocab if vocab else None

    # ---------------------------------------------------------------- lifecycle
    def _show_onboarding(self) -> None:
        dlg = OnboardingWizard(self.hub)
        if dlg.exec():
            self._save_setting("onboarded", "true")
            mic = dlg.selected_mic_index()
            if mic is not None:
                self._save_setting("mic_index", str(mic))
            style_id = dlg.selected_style_id()
            self._save_setting("style", style_id)
            self.hub._apply_style_ui(style_id)
            model = dlg.selected_model_id()
            self._save_setting("model", model)
            self.hub._refresh_models()
        self.hub.show()
        if (
            self.settings.get("flow_bar_pos", "bottom") != "hidden"
            and self.settings.get("flow_bar_idle", "pill") != "hidden"
        ):
            self.flow_bar.show()

    def _toggle_recording(self) -> None:
        state = self.orchestrator.session.state
        if state in (SessionState.RECORDING, SessionState.ARMING):
            self.bus.publish(Event("handsfree_toggle", {"start": False}))
        else:
            self.bus.publish(Event("handsfree_toggle", {"start": True}))

    def run(self) -> int:
        return self.app.exec()

    def quit(self) -> None:
        for timer_name in ("_show_timer", "_hotkey_apply_timer"):
            try:
                getattr(self, timer_name).stop()
            except Exception:
                pass
        try:
            if self._session_watch is not None:
                self._session_watch.stop()
        except Exception:
            pass
        for fn in (
            self.orchestrator.stop,
            self.hotkeys.stop,
            self.capture.cancel,
            self.transcriber.unload,
            self.conn.close,
            self.tray.hide,
        ):
            try:
                fn()
            except Exception:
                pass
        try:
            if self._show_event:
                CloseHandle(self._show_event)
                self._show_event = None
        except Exception:
            pass
        try:
            self.diag.write("shutdown")
            self.diag.close(timeout=0.5)
        except Exception:
            pass
        self.app.exit(0)


def main(argv: list[str] | None = None) -> int:
    ensure_std_streams()
    args = list(sys.argv[1:] if argv is None else argv)
    if "--version" in args or "-V" in args:
        print(f"MOZHI {__version__}", flush=True)
        return 0
    if "--self-test" in args:
        from .selftest import run_self_test

        return run_self_test()
    if "--help" in args or "-h" in args:
        print(
            "MOZHI - offline-first, privacy-first Windows dictation\n\n"
            "Usage: mozhi [--version] [--self-test]\n"
            "Launch without arguments to start the app.",
            flush=True,
        )
        return 0
    try:
        app = MozhiApp()
        return app.run()
    except Exception as exc:  # noqa: BLE001 — show a visible error instead of a silent crash
        import traceback

        tb = traceback.format_exc()
        message = f"MOZHI failed to start:\n\n{type(exc).__name__}: {exc}"
        try:
            from PySide6.QtWidgets import QApplication, QMessageBox

            # A QApplication may already exist if the failure happened late in
            # construction; if not, create a minimal one just for the dialog.
            qapp = QApplication.instance() or QApplication([])
            QMessageBox.critical(None, "MOZHI — startup error", message + "\n\n" + tb)
            qapp.quit()
        except Exception:  # pragma: no cover - last-resort fallback
            print(message, file=sys.stderr)
            print(tb, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
