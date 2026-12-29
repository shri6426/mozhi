"""Hub window: state, event handling and actions. Layout is in pages.py."""

from __future__ import annotations

import math
import os
import threading
import time

from PySide6.QtCore import QEvent, QTimer, Qt, Signal, Slot
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QListWidgetItem, QMainWindow, QMessageBox, QPushButton,
    QStackedWidget, QTableWidget, QTableWidgetItem, QWidget,
)

from ...core.bus import EventBus, Event
from ...core.state import SessionState
from ...audio.capture import AudioCapture
from ...audio.devices import input_devices
from ...editing.style import get_style, normalize_style
from ...hotkeys.chords import get_shortcut_preset, DEFAULT_PRESET_ID
from ...storage import (
    connect,
    DictationRepository,
    DictionaryRepository,
    enforce_retention,
    save_with_retention,
    delete_all as delete_all_history,
)
from ..flow_bar import FlowBar
from ..icons import make_nav_icon
from ..tray import TrayIcon
from ..theme import (
    ACCENTS, DEFAULT_ACCENT_ID, DEFAULT_THEME_ID, SYSTEM_THEME_ID, THEMES,
    apply_palette, build_stylesheet, resolve_theme,
)
from .pages import PagesMixin
from .widgets import WORKING_STATES, SwatchDot, Switch, ThemeTile, make_keycaps


_WORK_SUBS = {
    "processing": "Press Esc to cancel.",
    "transcribing": "Press Esc to cancel.",
    "editing": "Press Esc to cancel.",
    "inserting": "Sending the text to your app.",
}
_HERO = {
    "idle": "Hold {keys} and talk",
    "arming": "Opening the microphone",
    "recording": "Listening",
    "processing": "Writing it down",
    "transcribing": "Writing it down",
    "editing": "Tidying up",
    "inserting": "Inserting",
    "no_speech": "No speech heard",
    "error": "That didn't work",
}


def _format_history_time(value: str) -> str:
    """Render SQLite's UTC timestamp as a compact local time label."""
    from datetime import datetime, timezone

    raw = (value or "").strip()
    if not raw:
        return "—"
    try:
        parsed = datetime.strptime(raw.split(".")[0], "%Y-%m-%d %H:%M:%S")
        local = parsed.replace(tzinfo=timezone.utc).astimezone()
    except Exception:
        return raw
    now = datetime.now().astimezone()
    if local.date() == now.date():
        return f"Today {local:%H:%M}"
    if local.year == now.year:
        return f"{local:%b} {local.day}, {local:%H:%M}"
    return f"{local:%Y-%m-%d %H:%M}"


def _open_folder(path) -> None:
    try:
        p = str(path)
        if os.name == "nt":
            os.startfile(p)  # type: ignore[attr-defined]
    except Exception:
        pass


# ------------------------------------------------------------------ main window
class HubWindow(PagesMixin, QMainWindow):
    status_changed = Signal(str)
    dictation_finished = Signal(object)
    error_raised = Signal(object)
    no_speech = Signal(object)
    model_finished = Signal(str, bool)
    mic_test_done = Signal(str, float, float)
    insert_failed = Signal(object)
    partial_text = Signal(str)
    handsfree_started = Signal()
    download_progress = Signal(object)

    PAGE_DICTATE = 0
    PAGE_HISTORY = 1
    PAGE_DICTIONARY = 2
    PAGE_MODELS = 3
    PAGE_CUSTOMIZE = 4
    PAGE_SETTINGS = 5
    PAGE_ABOUT = 6

    def __init__(
        self,
        app,
        bus: EventBus,
        on_record_toggle,
        on_quit,
        model_manager=None,
        settings=None,
        save_setting=None,
        orchestrator=None,
        conn=None,
    ) -> None:
        super().__init__()
        self.app = app
        self.bus = bus
        self.on_record_toggle = on_record_toggle
        self.on_quit = on_quit
        self.model_manager = model_manager
        self.settings = settings if settings is not None else {}
        self._save_setting = save_setting or (lambda k, v: None)
        self.orchestrator = orchestrator
        self._conn = conn

        self._theme_id = self.settings.get("theme", DEFAULT_THEME_ID)
        self._accent_id = self.settings.get("accent", DEFAULT_ACCENT_ID)
        self._active_theme = resolve_theme(self._theme_id, self._accent_id)

        self.setWindowTitle("MOZHI")
        self.resize(1060, 720)
        self.setMinimumSize(900, 600)

        self._flow_bar: FlowBar | None = None
        self._tray: TrayIcon | None = None
        self._mic_thread: threading.Thread | None = None
        self._pending_use: str | None = None
        self._pending_insert_error: str | None = None
        self._rec_started_at: float = 0.0
        self._orb_phase: float = 0.0
        self._cur_state = "idle"
        self._history_records: list = []
        self._empty_overlays: list[tuple[QTableWidget, QLabel]] = []
        self._style_buttons: dict[str, QPushButton] = {}
        self._nav_buttons: list[tuple[str, QPushButton]] = []
        self._switches: list[Switch] = []
        self._model_buttons: dict[str, QPushButton] = {}
        self._downloading: str | None = None
        self._cust_swatches: dict[str, SwatchDot] = {}
        self._theme_tiles: dict[str, ThemeTile] = {}
        self._shortcut_chips: dict[str, QPushButton] = {}

        # Typing in the "As spoken" view re-runs the style after a short rest.
        self._raw_timer = QTimer(self)
        self._raw_timer.setSingleShot(True)
        self._raw_timer.setInterval(250)
        self._raw_timer.timeout.connect(self._on_raw_edited)

        # Shell
        root = QFrame()
        root.setObjectName("Canvas")
        root_lay = QHBoxLayout(root)
        root_lay.setContentsMargins(0, 0, 0, 0)
        root_lay.setSpacing(0)

        root_lay.addWidget(self._build_rail())

        self._stack = QStackedWidget()
        self._stack.addWidget(self._build_dictate_page())
        self._stack.addWidget(self._build_history_page())
        self._stack.addWidget(self._build_dictionary_page())
        self._stack.addWidget(self._build_models_page())
        self._stack.addWidget(self._build_customize_page())
        self._stack.addWidget(self._build_settings_page())
        self._stack.addWidget(self._build_about_page())
        root_lay.addWidget(self._stack, 1)

        self.setCentralWidget(root)
        root.setFocusPolicy(Qt.ClickFocus)
        root.setFocus()

        self._meter_timer = QTimer(self)
        self._meter_timer.setInterval(50)
        self._meter_timer.timeout.connect(self._update_live_meter)

        # Bus signals
        self.status_changed.connect(self._on_status)
        self.dictation_finished.connect(self._on_dictation_done)
        self.error_raised.connect(self._on_error)
        self.no_speech.connect(self._on_nospeech)
        self.model_finished.connect(self._on_model_download_done)
        self.mic_test_done.connect(self._on_mic_test_done)
        self.insert_failed.connect(self._on_insert_failed)

        self.handsfree_started.connect(self._on_handsfree)
        bus.subscribe("handsfree", lambda e: self.handsfree_started.emit())
        self.partial_text.connect(self._on_partial)
        self.download_progress.connect(self._on_download_progress)

        bus.subscribe("partial", lambda e: self.partial_text.emit(e.payload or ""))
        bus.subscribe("download_progress", lambda e: self.download_progress.emit(e.payload))
        bus.subscribe("status", lambda e: self.status_changed.emit(e.payload))
        bus.subscribe("dictation_done", lambda e: self.dictation_finished.emit(e.payload))
        bus.subscribe("error", lambda e: self.error_raised.emit(e.payload))
        bus.subscribe("nospeech", lambda e: self.no_speech.emit(e.payload))
        bus.subscribe("insert_failed", lambda e: self.insert_failed.emit(e.payload))

        self._apply_theme(self._theme_id, self._accent_id, persist=False)
        self._switch_page(self.PAGE_DICTATE)
        self._apply_style_ui(self.settings.get("style", "natural"))
        self._apply_shortcut_ui(self.settings.get("shortcut_preset", DEFAULT_PRESET_ID))
        self._refresh_stats()
        self._refresh_history()
        self._refresh_replacements()
        self._sync_preview()
        self._show_idle()
        try:
            app.styleHints().colorSchemeChanged.connect(self._on_system_scheme_changed)
        except AttributeError:
            pass

    # ------------------------------------------------------------------ db helper
    def _with_conn(self, fn):
        if self._conn is not None:
            return fn(self._conn)
        c = connect()
        try:
            return fn(c)
        finally:
            c.close()

    # ------------------------------------------------------------------ shell wiring
    def set_flow_bar(self, bar: FlowBar) -> None:
        self._flow_bar = bar
        bar.set_theme(self._theme_id, self._accent_id)
        bar.set_style_mode(self.settings.get("style", "natural"))
        bar.set_idle_mode(self.settings.get("flow_bar_idle", "pill"))
        bar.set_size_mode(self.settings.get("flow_bar_size", "small"))
        bar.set_show_style_tag(self.settings.get("flow_bar_show_style", "false") == "true")
        bar.set_idle_opacity(self._safe_float(self.settings.get("flow_bar_opacity", "0.75"), 0.75))
        bar.set_placement(self.settings.get("flow_bar_pos", "bottom"))

    def set_tray(self, tray: TrayIcon) -> None:
        self._tray = tray
        tray.set_style_mode(self.settings.get("style", "natural"))
        tray.set_accent(self._active_theme.accent.hex)
        preset = get_shortcut_preset(self.settings.get("shortcut_preset", DEFAULT_PRESET_ID))
        tray.set_shortcut_label(preset.label)

    def switch_page(self, idx: int) -> None:
        self._switch_page(idx)
        self.show()
        self.raise_()
        self.activateWindow()

    def _switch_page(self, idx: int) -> None:
        self._stack.setCurrentIndex(idx)
        for i, (_icon_name, btn) in enumerate(self._nav_buttons):
            btn.setChecked(i == idx)
        self._refresh_nav_icons()
        if idx == self.PAGE_HISTORY:
            self._refresh_history()
        elif idx == self.PAGE_DICTIONARY:
            self._refresh_replacements()
        elif idx == self.PAGE_MODELS:
            self._refresh_models()
        elif idx == self.PAGE_CUSTOMIZE:
            self._sync_preview()

    # ------------------------------------------------------------------ theme engine
    def _apply_theme(self, theme_id: str, accent_id: str, *, persist: bool = True) -> None:
        if theme_id not in THEMES and theme_id != SYSTEM_THEME_ID:
            theme_id = DEFAULT_THEME_ID
        if accent_id not in ACCENTS:
            accent_id = DEFAULT_ACCENT_ID
        self._theme_id = theme_id
        self._accent_id = accent_id
        self._active_theme = resolve_theme(theme_id, accent_id)
        apply_palette(self.app, theme_id, accent_id)
        qss = build_stylesheet(theme_id, accent_id)
        # App-level QSS themes top-level popups too (tray menu, message boxes).
        self.app.setStyleSheet(qss)
        self.setStyleSheet(qss)

        self._brand_mark.set_accent(self._active_theme.accent.hex)
        if hasattr(self, "_about_mark"):
            self._about_mark.set_accent(self._active_theme.accent.hex)
        self._orb.set_theme(self._active_theme)
        self._history_delegate.set_theme(self._active_theme)
        for sw in self._switches:
            sw.set_theme(self._active_theme)
        shown = self._active_theme.palette.id
        for tid, tile in self._theme_tiles.items():
            tile.setChecked(tid == shown)
            tile.set_accent(self._active_theme.accent.hex)
        for aid, dot in self._cust_swatches.items():
            dot.setChecked(aid == accent_id)
        self._refresh_nav_icons()
        self._refresh_status_dot()
        if self._flow_bar is not None:
            self._flow_bar.set_theme(theme_id, accent_id)
        if self._tray is not None:
            self._tray.set_accent(self._active_theme.accent.hex)
        self._sync_preview()
        if persist:
            self._save("theme", theme_id)
            self._save("accent", accent_id)

    def _pick_theme(self, theme_id: str) -> None:
        self._sw_system.blockSignals(True)
        self._sw_system.setChecked(False)
        self._sw_system.blockSignals(False)
        self._sw_system.update()
        self._apply_theme(theme_id, self._accent_id)

    def _on_system_theme_toggled(self, on: bool) -> None:
        self._apply_theme(SYSTEM_THEME_ID if on else self._active_theme.palette.id, self._accent_id)

    def _on_system_scheme_changed(self, _scheme) -> None:
        if self._theme_id == SYSTEM_THEME_ID:
            self._apply_theme(SYSTEM_THEME_ID, self._accent_id, persist=False)

    def _refresh_nav_icons(self) -> None:
        t = self._active_theme.palette
        for icon_name, btn in self._nav_buttons:
            col = t.ink if btn.isChecked() else t.muted
            btn.setIcon(make_nav_icon(icon_name, col, 18))

    def _refresh_status_dot(self) -> None:
        t = self._active_theme.palette
        a = self._active_theme.accent.hex
        colors = {
            "idle": t.success,
            "recording": a,
            "arming": a,
            "processing": t.warn,
            "transcribing": t.warn,
            "editing": a,
            "inserting": a,
            "no_speech": t.muted,
            "error": t.danger,
        }
        col = colors.get(self._cur_state, t.muted)
        self._rail_dot.setStyleSheet(f"color: {col}; font-size: 10px;")

    # ------------------------------------------------------------------ empty states
    def _make_empty_state(self, table: QTableWidget, text: str) -> QLabel:
        label = QLabel(text, table.viewport())
        label.setObjectName("EmptyState")
        label.setAlignment(Qt.AlignCenter)
        label.setWordWrap(True)
        label.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        label.hide()
        table.viewport().installEventFilter(self)
        self._empty_overlays.append((table, label))
        return label

    @staticmethod
    def _set_empty_state(table: QTableWidget, label: QLabel, text: str, show: bool) -> None:
        label.setText(text)
        if show:
            label.setGeometry(table.viewport().rect())
            label.raise_()
            label.show()
        else:
            label.hide()

    def eventFilter(self, obj, event) -> bool:
        if event.type() == QEvent.Resize:
            for table, label in getattr(self, "_empty_overlays", []):
                if obj is table.viewport():
                    label.setGeometry(table.viewport().rect())
        return super().eventFilter(obj, event)

    # ------------------------------------------------------------------ appearance actions
    _open_folder = staticmethod(_open_folder)

    def _sync_preview(self) -> None:
        if not hasattr(self, "_fb_preview"):
            return
        self._fb_preview.configure(
            idle_mode=self.settings.get("flow_bar_idle", "pill"),
            size_mode=self.settings.get("flow_bar_size", "small"),
            show_tag=self.settings.get("flow_bar_show_style", "false") == "true",
            theme=self._active_theme,
            style_id=self.settings.get("style", "natural"),
        )

    def _on_fb_opacity_changed(self, val: int) -> None:
        op = f"{val / 100.0:.2f}"
        self._save("flow_bar_opacity", op)
        if self._flow_bar is not None:
            self._flow_bar.set_idle_opacity(val / 100.0)

    def _select_shortcut_preset(self, preset_id: str) -> None:
        self._save("shortcut_preset", preset_id)
        self._apply_shortcut_ui(preset_id)

    def _apply_shortcut_ui(self, preset_id: str) -> None:
        preset = get_shortcut_preset(preset_id)
        for pid, btn in self._shortcut_chips.items():
            btn.setChecked(pid == preset.id)
        if self._tray is not None:
            self._tray.set_shortcut_label(preset.label)
        # Rebuild Dictate keycap strip
        while self._keys_container.count():
            item = self._keys_container.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        for keys, text in (
            (preset.hf_keys, "to keep listening hands-free"), (("Esc",), "to cancel"),
        ):
            self._keys_container.addWidget(make_keycaps(keys))
            hint = QLabel(text)
            hint.setObjectName("PageSubtitle")
            self._keys_container.addWidget(hint)
            self._keys_container.addSpacing(16)
        self._keys_container.addStretch()
        if self._cur_state == "idle":
            self._show_idle()

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def _safe_float(val, fallback: float) -> float:
        try:
            return float(val)
        except (TypeError, ValueError):
            return fallback

    @staticmethod
    def _wrap_cell_btn(btn: QPushButton) -> QWidget:
        box = QWidget()
        bl = QHBoxLayout(box)
        bl.setContentsMargins(6, 4, 6, 4)
        bl.setAlignment(Qt.AlignCenter)
        bl.addWidget(btn)
        return box

    def _save(self, key: str, value: str) -> None:
        self.settings[key] = value
        self._save_setting(key, value)
        if key == "retention":
            # Apply a stricter retention policy immediately, not only after the
            # next dictation. "never" also wipes any existing stored history.
            try:
                self._with_conn(lambda c: enforce_retention(value, c))
            except Exception:
                pass
            self._refresh_history()
            self._refresh_stats()
        if key in ("model", "device", "style"):
            self._refresh_stats()

    def _show_idle(self) -> None:
        """Resting state: say how to start, with the user's own shortcut."""
        preset = get_shortcut_preset(self.settings.get("shortcut_preset", DEFAULT_PRESET_ID))
        self._dictate_status.setText(_HERO["idle"].format(keys=preset.label))
        self._sub_stack.setCurrentIndex(0)

    def _say(self, title: str, detail: str) -> None:
        self._dictate_status.setText(title)
        self._dictate_sub.setText(detail)
        self._sub_stack.setCurrentIndex(1)

    def _show_view(self, index: int) -> None:
        self._views.setCurrentIndex(index)
        self._view_group.button(index).setChecked(True)

    def _on_raw_edited(self) -> None:
        if self._dictate_raw.hasFocus():
            self._reformat_raw_preview()

    def _update_dictate_actions(self) -> None:
        if not hasattr(self, "_btn_dictate_copy"):
            return
        has_text = bool(self._dictate_final.toPlainText().strip())
        self._btn_dictate_copy.setEnabled(has_text)
        self._btn_dictate_insert.setEnabled(has_text)
        self._btn_dictate_clear.setEnabled(has_text or bool(self._dictate_raw.toPlainText()))

    def _reformat_raw_preview(self) -> None:
        raw = self._dictate_raw.toPlainText().strip()
        if not raw:
            self._dictate_final.clear()
            return
        style_id = normalize_style(self.settings.get("style", "natural"))
        if self.orchestrator is not None and hasattr(self.orchestrator, "editor"):
            final, _method, _w = self.orchestrator.editor.edit(raw, style=style_id)
        else:
            from ...editing.rules import apply_rules
            from ...editing.style import apply_style
            final = apply_style(apply_rules(raw).final_text, style_id)
        self._dictate_final.setPlainText(final)
        self._final_meta_badge.setText("")

    def _clear_dictate_boxes(self) -> None:
        self._dictate_raw.clear()
        self._dictate_final.clear()
        self._final_meta_badge.setText("")
        self._show_view(0)
        self._show_idle()

    # ------------------------------------------------------------------ style actions
    def _select_style(self, style_id: str) -> None:
        sid = normalize_style(style_id)
        self._save("style", sid)
        self._apply_style_ui(sid)
        if self._dictate_raw.toPlainText().strip():
            self._reformat_raw_preview()

    def _apply_style_ui(self, style_id: str) -> None:
        sid = normalize_style(style_id)
        spec = get_style(sid)
        btn = self._style_buttons.get(sid)
        if btn is not None and not btn.isChecked():
            btn.setChecked(True)
        self._style_desc.setText(spec.description)
        if hasattr(self, "_cb_style"):
            self._cb_style.blockSignals(True)
            idx = self._cb_style.findData(sid)
            if idx >= 0:
                self._cb_style.setCurrentIndex(idx)
            self._cb_style.blockSignals(False)
        if self._flow_bar is not None:
            self._flow_bar.set_style_mode(sid)
        if self._tray is not None:
            self._tray.set_style_mode(sid)
        self._sync_preview()

    # ------------------------------------------------------------------ dictionary actions
    def _refresh_replacements(self) -> None:
        try:
            entries = self._with_conn(lambda c: DictionaryRepository(c).list())
        except Exception:
            entries = []
        rep_entries = [e for e in entries if e.replacement]
        self._rep_table.setRowCount(len(rep_entries))
        for i, e in enumerate(rep_entries):
            self._rep_table.setItem(i, 0, QTableWidgetItem(e.word))
            self._rep_table.setItem(i, 1, QTableWidgetItem(e.replacement or ""))
            btn = QPushButton("Remove")
            btn.setObjectName("Danger")
            btn.clicked.connect(lambda _c, w=e.word: self._remove_replacement(w))
            self._rep_table.setCellWidget(i, 2, self._wrap_cell_btn(btn))
        if self.orchestrator is not None and hasattr(self.orchestrator, "editor"):
            self.orchestrator.editor.replacements = {e.word: e.replacement for e in rep_entries if e.replacement}
        self._set_empty_state(
            self._rep_table,
            self._rep_empty,
            "No replacements yet. Add the first one above.",
            not rep_entries,
        )

    def _add_replacement(self) -> None:
        src = self._rep_src.text().strip()
        dst = self._rep_dst.text().strip()
        if not src or not dst:
            return
        try:
            self._with_conn(lambda c: DictionaryRepository(c).add(src, dst))
        except Exception as exc:
            QMessageBox.warning(self, "Couldn't save that", str(exc))
            return
        self._rep_src.clear()
        self._rep_dst.clear()
        self._refresh_replacements()

    def _remove_replacement(self, word: str) -> None:
        try:
            self._with_conn(lambda c: DictionaryRepository(c).remove(word))
        except Exception:
            pass
        self._refresh_replacements()

    # ------------------------------------------------------------------ mic actions
    def _fill_mic_combo(self) -> None:
        self._cb_mic.blockSignals(True)
        self._cb_mic.clear()
        self._cb_mic.addItem("Windows default", "")
        try:
            devices = input_devices()
        except Exception:
            devices = []
        for d in devices:
            label = d["name"] + (" (default)" if d.get("is_default") else "")
            self._cb_mic.addItem(label, str(d["index"]))
        current = str(self.settings.get("mic_index", "") or "")
        idx = self._cb_mic.findData(current)
        self._cb_mic.setCurrentIndex(idx if idx >= 0 else 0)
        self._cb_mic.blockSignals(False)
        if current and idx < 0:
            self._save("mic_index", "")
            if hasattr(self, "_mic_note"):
                self._mic_note.setText("Your saved microphone isn't connected, so MOZHI is using the Windows default.")

    def _on_mic_changed(self, _index: int) -> None:
        if self.orchestrator is not None and self.orchestrator.session.state != SessionState.IDLE:
            self._mic_note.setText("Stop dictation before changing the microphone.")
            self._fill_mic_combo()
            return
        value = self._cb_mic.currentData() or ""
        self._save("mic_index", str(value))
        self._mic_note.setText("Microphone changed. Press Test to check it hears you.")

    def _test_mic(self) -> None:
        if self._mic_thread is not None and self._mic_thread.is_alive():
            return
        if self.orchestrator is not None and self.orchestrator.session.state != SessionState.IDLE:
            self._mic_note.setText("Stop dictation before testing the microphone.")
            return
        data = self._cb_mic.currentData()
        device = int(data) if data not in (None, "") else None
        self._btn_test_mic.setEnabled(False)
        self._mic_test_bar.setValue(0)
        self._mic_test_bar.show()
        self._mic_note.setText("Say something. Listening for 2 seconds.")

        def work() -> None:
            import numpy as np
            try:
                cap = AudioCapture(device=device)
                cap.start()
                peak = 0.0
                end = time.time() + 2.0
                while time.time() < end:
                    time.sleep(0.05)
                    peak = max(peak, cap.level())
                pcm = cap.stop()
                if not pcm:
                    self.mic_test_done.emit("No audio arrived. Check Windows microphone access.", 0.0, -120.0)
                    return
                x = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
                rms = float(np.sqrt(np.mean(x ** 2))) if x.size else 0.0
                db = 20.0 * math.log10(max(rms, 1e-9))
                if peak < 0.003:
                    verdict = "Almost silent. Check microphone access in Windows privacy settings."
                elif peak < 0.02:
                    verdict = "Quiet, but MOZHI will boost it."
                else:
                    verdict = "Sounds good."
                self.mic_test_done.emit(verdict, peak, db)
            except Exception as exc:  # noqa: BLE001
                self.mic_test_done.emit(f"Microphone error: {exc}", 0.0, -120.0)

        self._mic_thread = threading.Thread(target=work, daemon=True, name="mozhi-mictest")
        self._mic_thread.start()

    @Slot(str, float, float)
    def _on_mic_test_done(self, text: str, peak: float, _db: float) -> None:
        self._mic_note.setText(text)
        self._mic_test_bar.setValue(int(min(100, math.sqrt(max(peak, 0.0) * 10.0) * 100)))
        self._btn_test_mic.setEnabled(True)

    # ------------------------------------------------------------------ Models
    def _refresh_models(self) -> None:
        from ...speech.models import is_downloaded

        current = self.settings.get("model", "base.en")
        for mid, btn in self._model_buttons.items():
            active = False
            if mid == self._downloading:
                btn.setText("Downloading")
            elif not is_downloaded(mid):
                btn.setText("Download")
            elif mid == current:
                btn.setText("In use")
                active = True
            else:
                btn.setText("Use")
            btn.setEnabled(not active and self._downloading is None)
        self._refresh_stats()

    @Slot(object)
    def _on_download_progress(self, payload: dict) -> None:
        pct = int(payload.get("percent") or 0)
        name = self._model_name(payload.get("model", ""))
        self._model_progress.setRange(0, 100)
        self._model_progress.setValue(pct)
        self._model_progress.show()
        self._model_note.setText(f"Downloading {name}, {pct}%. You only need to do this once.")
        if self._cur_state == "idle":
            self._rail_state.setText(f"Downloading {pct}%")

    @staticmethod
    def _model_name(model_id: str) -> str:
        from ...speech.models import get_model_entry

        entry = get_model_entry(model_id)
        return entry.name if entry else model_id

    def _download_model(self, model_id: str) -> None:
        from ...speech.models import is_downloaded

        name = self._model_name(model_id)
        if self.orchestrator is not None and self.orchestrator.session.state != SessionState.IDLE:
            self._model_note.setText("Finish dictating before switching models.")
            return
        self._model_progress.setRange(0, 0)
        self._model_progress.show()
        if is_downloaded(model_id):
            self._pending_use = None
            self._model_note.setText(f"Loading {name}…")
            self._save("model", model_id)
            self._refresh_models()
            return
        self._pending_use = model_id
        self._downloading = model_id
        self._model_note.setText(f"Downloading {name}…")
        self._refresh_models()
        self.model_manager.ensure(model_id, callback=lambda ok: self.model_finished.emit(model_id, ok))

    def _on_model_download_done(self, model_id: str, ok: bool) -> None:
        name = self._model_name(model_id)
        self._downloading = None
        self._model_progress.hide()
        self._rail_state.setText("Ready")
        wanted, self._pending_use = self._pending_use == model_id, None
        busy = (
            self.orchestrator is not None
            and self.orchestrator.session.state != SessionState.IDLE
        )
        if not ok:
            self._model_note.setText(
                f"{name} didn't download. Check your internet connection and try again."
            )
        elif wanted and not busy:
            self._save("model", model_id)
            self._model_note.setText(f"{name} is ready and works offline.")
        else:
            # A dictation is running, so the switch would be refused.
            self._model_note.setText(f"{name} is downloaded. Press Use to switch to it.")
        self._refresh_models()

    def _on_model_status(self, status: str) -> None:
        if status == "Model ready":
            self._downloading = None
            self._model_progress.hide()
            self._model_note.setText("")
            self._rail_state.setText("Ready")
            self._refresh_models()
            return
        # First-run downloads start in the app, not on this page.
        self._model_progress.setRange(0, 0)
        self._model_progress.show()
        self._rail_state.setText("Getting ready")

    # ------------------------------------------------------------------ live orb/timer
    def _update_live_meter(self) -> None:
        self._orb_phase += 0.35
        level = 0.0
        if self.orchestrator is not None:
            try:
                level = float(self.orchestrator.capture.level() or 0.0)
            except Exception:
                level = 0.0
        self._orb.set_state(self._cur_state, level=level, phase=self._orb_phase)
        if self._cur_state == "recording" and self._rec_started_at:
            secs = max(0, int(time.monotonic() - self._rec_started_at))
            self._rec_timer_label.setText(f"{secs // 60}:{secs % 60:02d}")

    @Slot()
    def _on_handsfree(self) -> None:
        if self._cur_state == "recording":
            self._dictate_sub.setText("Press Stop or the same shortcut when you're done, or Esc to cancel.")

    @Slot(str)
    def _on_partial(self, text: str) -> None:
        """Show words as they are recognised, before the shortcut is released."""
        if self._cur_state == "recording" and text:
            self._dictate_final.setPlainText(text)

    # ------------------------------------------------------------------ bus handlers
    @Slot(str)
    def _on_status(self, status: str) -> None:
        if status == "Model ready" or status.startswith(("Downloading", "Loading")):
            self._on_model_status(status)
            return
        if status == "idle" and self._cur_state in ("recording", *WORKING_STATES):
            # Cancelled, or about to be replaced by the final text.
            self._dictate_final.clear()
        self._cur_state = status
        rail_map = {
            "idle": "Ready",
            "arming": "Starting",
            "recording": "Listening",
            "processing": "Writing",
            "transcribing": "Writing",
            "editing": "Tidying",
            "inserting": "Inserting",
            "no_speech": "Quiet",
            "error": "Error",
        }
        self._rail_state.setText(rail_map.get(status, str(status)))
        if status == "idle":
            self._show_idle()
        elif status == "recording":
            self._show_view(0)
            self._dictate_final.clear()
            self._dictate_raw.clear()
            self._final_meta_badge.setText("")
            self._say(_HERO[status], "Let go when you're done, or press Esc to cancel.")
        else:
            self._say(_HERO.get(status, str(status)), _WORK_SUBS.get(status, ""))
        self._refresh_status_dot()

        recording = status == "recording"
        working = status in WORKING_STATES
        self._btn_listen.setText("Stop" if recording else "Start listening")
        self._btn_listen.setEnabled(not working)
        if recording:
            self._rec_started_at = time.monotonic()
            if not self._meter_timer.isActive():
                self._meter_timer.start()
        elif working:
            self._rec_timer_label.setText("")
            if not self._meter_timer.isActive():
                self._meter_timer.start()
        else:
            self._meter_timer.stop()
            self._rec_timer_label.setText("")
        self._orb.set_state(status, level=0.0, phase=self._orb_phase)

        if self._flow_bar is not None:
            self._flow_bar.set_state(status)
        if self._tray is not None:
            self._tray.set_recording(recording)

    @Slot(object)
    def _on_dictation_done(self, payload: dict) -> None:
        raw = payload.get("raw", "")
        final = payload.get("final", "")
        method = payload.get("method", "rules")
        style_id = payload.get("style", self.settings.get("style", "natural"))
        latency = payload.get("latency_ms")
        audio_s = payload.get("audio_s")
        inserted = payload.get("inserted", True)
        auto_copied = payload.get("auto_copied", False)

        self._dictate_raw.setPlainText(raw)
        self._dictate_final.setPlainText(final)
        n = len(final.split())
        took = f" in {latency / 1000:.1f} s" if latency is not None else ""
        self._final_meta_badge.setText(f"{n} word{'s' if n != 1 else ''}{took}")

        if inserted:
            self._show_idle()
            if self._flow_bar is not None:
                self._flow_bar.flash_done()
        else:
            from ...core.errors import lookup
            code = payload.get("error") or self._pending_insert_error
            if auto_copied:
                msg = "Copied"
                detail = "No text box was focused. Press Ctrl+V where you want it."
            else:
                msg = "Not inserted"
                detail = lookup(code).user_message if code else "Click in your app, then press Insert."
            self._say(msg, detail)
            if self._tray is not None and not auto_copied:
                try:
                    self._tray.show_message("MOZHI", detail, 5000)
                except Exception:
                    pass
        self._pending_insert_error = None

        stored_method = f"{method}:{style_id}" if style_id and ":" not in method else method
        retention = self.settings.get("retention", "store")
        try:
            def _save_hist(c):
                # save_with_retention never writes transcript text when the
                # policy is "never", and scrubs WAL pages after deletions.
                save_with_retention(
                    c, DictationRepository(c), retention,
                    raw, final, stored_method,
                    int(latency) if latency is not None else None,
                    audio_s,
                    "inserted" if inserted else ("copied" if auto_copied else "available"),
                )
            self._with_conn(_save_hist)
        except Exception as exc:  # noqa: BLE001
            self.bus.publish(Event("log", f"history_save_failed: {type(exc).__name__}"))

        self._refresh_stats()
        if self._stack.currentIndex() == self.PAGE_HISTORY:
            self._refresh_history()

    @Slot(object)
    def _on_insert_failed(self, payload: dict) -> None:
        if isinstance(payload, dict):
            self._pending_insert_error = payload.get("code")

    @Slot(object)
    def _on_error(self, payload: dict) -> None:
        message = payload.get("message", "An error occurred")
        self._say(_HERO["error"], str(message))
        self._rail_state.setText("Error")
        self._refresh_status_dot()
        if self._flow_bar is not None:
            self._flow_bar.set_state("error")
        if self._tray is not None:
            try:
                self._tray.show_message("MOZHI", message, 6000)
            except Exception:
                pass

    @Slot(object)
    def _on_nospeech(self, _payload: dict) -> None:
        self._say(_HERO["no_speech"], "Move closer to the microphone, or test it in Settings.")
        if self._flow_bar is not None:
            self._flow_bar.set_state("no_speech")

    # ------------------------------------------------------------------ dictate actions
    def _copy_final(self) -> None:
        txt = self._dictate_final.toPlainText().strip()
        if txt:
            self.app.clipboard().setText(txt)
            self._say("Copied", "Press Ctrl+V where you want it.")

    def _reinsert_final(self) -> None:
        txt = self._dictate_final.toPlainText().strip()
        if not txt:
            return
        if self.orchestrator is not None:
            ok, _err = self.orchestrator.inserter.insert(txt)
            if ok:
                self._show_idle()
            else:
                self.app.clipboard().setText(txt)
                self._say("Copied", "Couldn't insert it, so press Ctrl+V where you want it.")
        else:
            self.app.clipboard().setText(txt)
            self._say("Copied", "Press Ctrl+V where you want it.")

    # ------------------------------------------------------------------ stats & history
    def _refresh_stats(self) -> None:
        try:
            st = self._with_conn(lambda c: DictationRepository(c).stats())
        except Exception:
            st = {"count": 0, "total_words": 0, "avg_latency_ms": 0}
        model_id = self.settings.get("model", "base.en")
        backend = "CPU int8"
        if self.orchestrator is not None and hasattr(self.orchestrator.transcriber, "active_backend_label"):
            try:
                backend = self.orchestrator.transcriber.active_backend_label()
            except Exception:
                pass
        words, count = st["total_words"], st["count"]
        if count:
            line = f"{words:,} words in {count:,} dictation{'s' if count != 1 else ''}."
            saved = round(words / 40 - float(st.get("total_audio_s") or 0) / 60)
            if saved >= 1:
                line += f" About {saved} minute{'s' if saved != 1 else ''} faster than typing at 40 words a minute."
        else:
            line = "Everything you dictate is kept here, on this PC only."
        self._telemetry_line.setText(line)
        self._rail_model.setText(self._model_name(model_id))
        self._rail_model.setToolTip(backend)
        parakeet = "parakeet" in model_id
        self._vocab_note.setText(
            "Parakeet doesn't use this list. Add a replacement above instead, or switch to a Whisper model."
            if parakeet else
            "One name or term per line. MOZHI will expect to hear them."
        )

    def _refresh_history(self) -> None:
        query = self._history_search.text().strip()
        try:
            rows = self._with_conn(lambda c: DictationRepository(c).search(query, limit=250))
        except Exception:
            rows = []
        self._history_records = rows
        self._history_list.blockSignals(True)
        self._history_list.clear()
        for r in rows:
            item = QListWidgetItem(r.final_text)
            words = len((r.final_text or "").split())
            item.setData(
                Qt.UserRole, f"{_format_history_time(r.created_at)}, {words} word{'s' if words != 1 else ''}"
            )
            self._history_list.addItem(item)
        if rows:
            self._history_list.setCurrentRow(0)
        self._history_list.blockSignals(False)
        self._on_history_selected()
        self._history_empty.setText(
            f"Nothing matches “{query}”." if query else
            "Nothing here yet. Hold your shortcut and say something."
        )
        self._history_stack.setCurrentIndex(0 if rows else 1)
        self._btn_clear_history.setEnabled(bool(rows) or bool(query))

    def _selected_history_record(self):
        row = self._history_list.currentRow()
        if 0 <= row < len(self._history_records):
            return self._history_records[row]
        return None

    def _on_history_selected(self) -> None:
        rec = self._selected_history_record()
        has = rec is not None
        for b in (self._btn_hist_copy, self._btn_hist_insert, self._btn_hist_del):
            b.setEnabled(has)
        if rec is None:
            self._hist_raw_view.clear()
            self._hist_final_view.clear()
        else:
            self._hist_raw_view.setPlainText(rec.raw_text)
            self._hist_final_view.setPlainText(rec.final_text)

    def _copy_selected_history(self) -> None:
        rec = self._selected_history_record()
        if rec is not None:
            self.app.clipboard().setText(rec.final_text)

    def _reinsert_selected_history(self) -> None:
        rec = self._selected_history_record()
        if rec is None:
            return
        if self.orchestrator is not None:
            ok, _err = self.orchestrator.inserter.insert(rec.final_text)
            if not ok:
                self.app.clipboard().setText(rec.final_text)
        else:
            self.app.clipboard().setText(rec.final_text)

    def _delete_selected_history(self) -> None:
        rec = self._selected_history_record()
        if rec is None:
            return
        try:
            self._with_conn(lambda c: DictationRepository(c).delete(rec.id))
        except Exception:
            pass
        self._refresh_history()
        self._refresh_stats()

    def _clear_history(self) -> None:
        reply = QMessageBox.question(
            self, "Delete all history",
            "Delete every saved dictation? This can't be undone.",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        )
        if reply != QMessageBox.Yes:
            return
        try:
            self._with_conn(lambda c: delete_all_history(c))
        except Exception:
            pass
        self._refresh_history()
        self._refresh_stats()

    def closeEvent(self, event) -> None:
        event.ignore()
        self.hide()
        if self._tray is not None:
            self._tray.show_message("MOZHI", "Still running. Right-click the tray icon to quit.", 2500)


__all__ = ["HubWindow"]
