"""MOZHI Studio Hub — bespoke minimalist dictation workspace & live customizer.

Features a tactile voice orb visualizer, editorial split transcript workspace,
tiny morphing Flow Bar configurator, live theme & accent engine (Obsidian,
Parchment light, Midnight, Graphite × 6 accents), and live shortcut presets.
"""

from __future__ import annotations

import math
import os
import threading
import time
from typing import Optional

from PySide6.QtCore import Qt, QTimer, Slot, Signal, QRectF, QPointF, QEvent
from PySide6.QtGui import QColor, QPainter, QFont, QPen, QBrush
from PySide6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QStackedWidget,
    QLabel, QPushButton, QFrame, QScrollArea, QTableWidget, QTableWidgetItem,
    QHeaderView, QMessageBox, QTextEdit, QCheckBox, QComboBox,
    QProgressBar, QLineEdit, QButtonGroup, QSlider,
    QAbstractItemView,
)

from ... import __version__
from ...core.bus import EventBus, Event
from ...core.state import SessionState
from ...audio.capture import AudioCapture
from ...audio.devices import input_devices
from ...editing.style import STYLES, get_style, normalize_style
from ...hotkeys.chords import list_shortcut_presets, get_shortcut_preset, DEFAULT_PRESET_ID
from ...platform.paths import logs_dir, models_dir
from ...storage import (
    connect,
    DictationRepository,
    DictionaryRepository,
    enforce_retention,
    save_with_retention,
    delete_all as delete_all_history,
)
from ..flow_bar import FlowBar, WORK_LABELS, SIZE_PRESETS, dimensions_for
from ..icons import make_nav_icon
from ..tray import TrayIcon
from ..theme import (
    THEMES, ACCENTS, DEFAULT_THEME_ID, DEFAULT_ACCENT_ID,
    resolve_theme, apply_palette, build_stylesheet, ActiveTheme, FONT_FAMILY,
)


_DEFAULT_DICTATE_SUB = (
    "Hold your shortcut and speak — the tiny Flow Bar pops open while you talk."
)
_WORK_SUBS = {
    "processing": "Transcribing locally — press Esc to cancel.",
    "transcribing": "Transcribing locally — press Esc to cancel.",
    "editing": "Applying punctuation, cleanup, and writing style — press Esc to cancel.",
    "inserting": "Sending the finished text to your focused app.",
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


def _format_history_method(value: str) -> str:
    head, _, style_id = (value or "").partition(":")
    labels = {"rules": "Rules", "style": "Style", "llm": "LLM", "raw": "Raw"}
    head_label = labels.get(head.lower(), head.replace("_", " ").title())
    if style_id:
        return f"{head_label} · {get_style(style_id).label}"
    return head_label or "—"


def _open_folder(path) -> None:
    try:
        p = str(path)
        if os.name == "nt":
            os.startfile(p)  # type: ignore[attr-defined]
    except Exception:
        pass


def _make_keycaps(keys: tuple[str, ...]) -> QWidget:
    wrap = QWidget()
    row = QHBoxLayout(wrap)
    row.setSpacing(4)
    row.setContentsMargins(0, 0, 0, 0)
    for i, k in enumerate(keys):
        if i:
            plus = QLabel("+")
            plus.setObjectName("Muted")
            row.addWidget(plus)
        cap = QLabel(k)
        cap.setObjectName("Keycap")
        row.addWidget(cap)
    return wrap


# ------------------------------------------------------------------ custom widgets
class BrandMark(QWidget):
    """Minimal geometric MOZHI emblem (matte square + signal waveform dot)."""

    def __init__(self, size: int = 30, parent=None) -> None:
        super().__init__(parent)
        self.setFixedSize(size, size)
        self._accent = "#ff5c35"

    def set_accent(self, hex_color: str) -> None:
        self._accent = hex_color
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(self._accent))
        p.drawRoundedRect(QRectF(0, 0, w, h), 8, 8)
        # 3 crisp minimalist bars forming an abstract 'M' soundwave
        p.setBrush(QColor("#ffffff"))
        bw = max(2.6, w * 0.11)
        gap = max(2.4, w * 0.10)
        total = 3 * bw + 2 * gap
        sx = (w - total) / 2.0
        for i, frac in enumerate((0.46, 0.28, 0.46)):
            bh = h * frac
            p.drawRoundedRect(QRectF(sx + i * (bw + gap), (h - bh) / 2.0, bw, bh), bw / 2.0, bw / 2.0)
        p.end()


class VoiceOrb(QWidget):
    """Clickable minimalist hardware-style voice orb with live radial equalizer."""

    clicked = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFixedSize(84, 84)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("Click to start listening — click again to stop")
        self._state = "idle"
        self._level = 0.0
        self._phase = 0.0
        self._theme = resolve_theme(DEFAULT_THEME_ID, DEFAULT_ACCENT_ID)

    def set_theme(self, active: ActiveTheme) -> None:
        self._theme = active
        self.update()

    def set_state(self, state: str, level: float = 0.0, phase: float = 0.0) -> None:
        self._state = state
        self._level = level
        self._phase = phase
        self.update()

    def enterEvent(self, event) -> None:
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        t = self._theme.palette
        accent = QColor(self._theme.accent.hex)
        cx, cy = self.width() / 2.0, self.height() / 2.0
        recording = self._state == "recording"
        working = self._state in ("arming", "processing", "transcribing", "editing", "inserting")

        if recording:
            boosted = min(1.0, math.sqrt(max(self._level, 0.0) * 14.0))
            # Soft outer halo
            halo = QColor(accent)
            halo.setAlpha(int(26 + boosted * 45))
            p.setPen(Qt.NoPen)
            p.setBrush(halo)
            hr = 34.0 + boosted * 6.0
            p.drawEllipse(QPointF(cx, cy), hr, hr)

            # 16 subtle radial bars
            p.setPen(QPen(accent, 2.2, Qt.SolidLine, Qt.RoundCap))
            for i in range(16):
                ang = (i / 16.0) * 2.0 * math.pi + self._phase * 0.25
                amp = 4.0 + boosted * 9.0 * (0.55 + 0.45 * math.sin(self._phase * 2.0 + i * 1.1))
                r1 = 24.5
                r2 = min(40.0, r1 + amp)
                p.drawLine(
                    QPointF(cx + math.cos(ang) * r1, cy + math.sin(ang) * r1),
                    QPointF(cx + math.cos(ang) * r2, cy + math.sin(ang) * r2),
                )

            # Solid center button
            p.setPen(Qt.NoPen)
            p.setBrush(accent)
            p.drawEllipse(QPointF(cx, cy), 22.0, 22.0)
            # Stop square (uses the theme's high-contrast on-accent ink)
            p.setBrush(QColor(self._theme.on_accent))
            p.drawRoundedRect(QRectF(cx - 5.5, cy - 5.5, 11.0, 11.0), 2.5, 2.5)
        elif working:
            p.setPen(QPen(QColor(t.border_strong), 1.6))
            p.setBrush(QColor(t.surface_alt))
            p.drawEllipse(QPointF(cx, cy), 26.0, 26.0)
            # Spinning accent arc
            arc_pen = QPen(accent, 2.6, Qt.SolidLine, Qt.RoundCap)
            p.setPen(arc_pen)
            start = int((-self._phase * 80) * 16)
            p.drawArc(QRectF(cx - 26, cy - 26, 52, 52), start, 95 * 16)
            p.setPen(Qt.NoPen)
            p.setBrush(accent)
            p.drawEllipse(QPointF(cx, cy), 5.0, 5.0)
        else:
            # Calm minimalist hardware ring
            ring = QColor(t.border_strong)
            p.setPen(QPen(ring, 1.4))
            p.setBrush(QColor(t.surface_alt))
            p.drawEllipse(QPointF(cx, cy), 27.0, 27.0)
            # Thin inner accent hairline dot
            p.setPen(QPen(QColor(accent.red(), accent.green(), accent.blue(), 110), 1.0))
            p.setBrush(QColor(t.surface))
            p.drawEllipse(QPointF(cx, cy), 19.0, 19.0)
            p.setPen(Qt.NoPen)
            p.setBrush(accent)
            p.drawEllipse(QPointF(cx, cy), 6.0, 6.0)
            if self.underMouse():
                hover = QColor(accent)
                hover.setAlpha(130)
                p.setPen(QPen(hover, 1.4))
                p.setBrush(Qt.NoBrush)
                p.drawEllipse(QPointF(cx, cy), 31.0, 31.0)
        p.end()


class SwatchDot(QPushButton):
    """Circular live accent color swatch."""

    def __init__(self, accent_id: str, hex_color: str, tooltip: str, size: int = 22, parent=None) -> None:
        super().__init__(parent)
        self.accent_id = accent_id
        self._hex = hex_color
        self._size = size
        self.setFixedSize(size + 6, size + 6)
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(tooltip)

    def enterEvent(self, event) -> None:
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        cx, cy = self.width() / 2.0, self.height() / 2.0
        if self.isChecked():
            p.setPen(QPen(QColor(self._hex), 2.0))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(QPointF(cx, cy), self._size / 2.0 + 1.8, self._size / 2.0 + 1.8)
        elif self.underMouse():
            ring = QColor(self._hex)
            ring.setAlpha(150)
            p.setPen(QPen(ring, 1.3))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(QPointF(cx, cy), self._size / 2.0 + 1.4, self._size / 2.0 + 1.4)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(self._hex))
        r = self._size / 2.0 - (1.8 if self.isChecked() else 0.5)
        p.drawEllipse(QPointF(cx, cy), r, r)
        p.end()


class ThemeTile(QPushButton):
    """Visual mini-preview tile for selecting a base theme (Obsidian/Parchment/Midnight/Graphite)."""

    def __init__(self, theme_id: str, parent=None) -> None:
        super().__init__(parent)
        self.theme_id = theme_id
        self._pal = THEMES[theme_id]
        self._accent = "#ff5c35"
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(86)
        self.setMinimumWidth(132)
        self.setToolTip(f"{self._pal.name} — {self._pal.description}")

    def enterEvent(self, event) -> None:
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self.update()
        super().leaveEvent(event)

    def set_accent(self, hex_color: str) -> None:
        self._accent = hex_color
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        t = self._pal
        accent = QColor(self._accent)
        rect = QRectF(1.5, 1.5, self.width() - 3.0, self.height() - 3.0)
        if self.isChecked():
            border = accent
        elif self.underMouse():
            border = QColor(accent)
            border.setAlpha(160)
        else:
            border = QColor(t.border_strong)
        p.setBrush(QColor(t.bg))
        p.setPen(QPen(border, 2.0 if self.isChecked() else 1.0))
        p.drawRoundedRect(rect, 11, 11)

        # Mini rail + surface + accent pill preview
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(t.rail))
        p.drawRoundedRect(QRectF(8, 10, 26, 40), 5, 5)
        p.setBrush(QColor(t.surface))
        p.drawRoundedRect(QRectF(39, 10, self.width() - 48, 22), 5, 5)
        p.setBrush(accent)
        p.drawRoundedRect(QRectF(45, 18, 26, 6), 3, 3)
        p.setBrush(QColor(t.surface_alt))
        p.drawRoundedRect(QRectF(39, 36, self.width() - 48, 14), 5, 5)

        # Label at bottom
        f = QFont(FONT_FAMILY, 9)
        f.setWeight(QFont.DemiBold)
        p.setFont(f)
        p.setPen(QColor(t.ink))
        p.drawText(QRectF(10, 56, self.width() - 20, 22), Qt.AlignVCenter | Qt.AlignLeft, t.name)
        p.end()


class FlowBarPreview(QWidget):
    """Live embedded preview of the user's tiny morphing pill inside Customize."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFixedHeight(70)
        self._state = "recording"
        self._idle_mode = "pill"
        self._size_mode = "small"
        self._show_tag = False
        self._theme = resolve_theme(DEFAULT_THEME_ID, DEFAULT_ACCENT_ID)
        self._style_id = "formal"
        self._phase = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(65)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    def configure(self, *, state=None, idle_mode=None, size_mode=None, show_tag=None, theme=None, style_id=None) -> None:
        if state is not None:
            self._state = state
        if idle_mode is not None:
            self._idle_mode = idle_mode
        if size_mode is not None:
            self._size_mode = size_mode
        if show_tag is not None:
            self._show_tag = show_tag
        if theme is not None:
            self._theme = theme
        if style_id is not None:
            self._style_id = style_id
        self.update()

    def _tick(self) -> None:
        if self.isVisible() and self._state in ("recording", "thinking"):
            self._phase += 0.35
            self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        t = self._theme.palette
        accent = QColor(self._theme.accent.hex)

        # Subtle checkerboard-free studio backdrop
        p.setBrush(QColor(t.rail))
        p.setPen(QPen(QColor(t.border), 1.0))
        p.drawRoundedRect(QRectF(0.5, 0.5, self.width() - 1, self.height() - 1), 12, 12)

        _ah, _lw, _ww, _dw, fpt = SIZE_PRESETS.get(self._size_mode, SIZE_PRESETS["small"])
        cx, cy = self.width() / 2.0, self.height() / 2.0

        if self._state == "idle":
            if self._idle_mode == "hidden":
                f = QFont(FONT_FAMILY, 9)
                p.setFont(f)
                p.setPen(QColor(t.muted))
                p.drawText(self.rect(), Qt.AlignCenter, "Hidden when idle — pops up when you press your shortcut")
                p.end()
                return
            pw, ph = dimensions_for(self._size_mode, "idle", idle_mode=self._idle_mode)
            r = QRectF(cx - pw / 2.0, cy - ph / 2.0, pw, ph)
            # The real Flow Bar idle capsule is always a dark frosted pill, even on
            # Parchment/Midnight, so the preview intentionally uses the same colors.
            p.setBrush(QColor(24, 24, 28, 225))
            p.setPen(QPen(QColor(255, 255, 255, 60), 1.0))
            p.drawRoundedRect(r, ph / 2.0, ph / 2.0)
            p.setPen(Qt.NoPen)
            p.setBrush(accent)
            if self._idle_mode == "dot":
                p.drawEllipse(QPointF(cx, cy), 3.0, 3.0)
            else:
                p.drawEllipse(QPointF(cx, cy), 1.8, 1.8)
        elif self._state == "recording":
            pw, lh = dimensions_for(
                self._size_mode, "recording", show_tag=self._show_tag
            )
            r = QRectF(cx - pw / 2.0, cy - lh / 2.0, pw, lh)
            glow = QColor(accent); glow.setAlpha(55)
            p.setPen(Qt.NoPen); p.setBrush(glow)
            p.drawRoundedRect(r.adjusted(-3, -3, 3, 3), lh / 2.0 + 3, lh / 2.0 + 3)
            p.setBrush(QColor(12, 12, 15, 246))
            p.setPen(QPen(accent, 1.2))
            p.drawRoundedRect(r, lh / 2.0, lh / 2.0)
            ix = r.x() + 13.0
            p.setPen(Qt.NoPen); p.setBrush(accent)
            for i in range(5):
                shape = 1.0 - abs(i - 2) * 0.18
                bh = max(4.0, lh * 0.56 * shape * (0.45 + 0.55 * abs(math.sin(self._phase + i * 0.8))))
                p.drawRoundedRect(QRectF(ix, cy - bh / 2.0, 2.6, bh), 1.3, 1.3)
                ix += 5.0
            f = QFont(FONT_FAMILY, fpt); f.setWeight(QFont.DemiBold)
            p.setFont(f); p.setPen(QColor("#f6f5f2"))
            p.drawText(QRectF(ix + 6, r.y(), 90, lh), Qt.AlignVCenter | Qt.AlignLeft, "Listening")
            if self._show_tag:
                tb = QRectF(r.right() - 26, cy - 8.5, 17, 17)
                p.setBrush(QColor(accent.red(), accent.green(), accent.blue(), 42))
                p.setPen(QPen(accent, 1.0))
                p.drawRoundedRect(tb, 5, 5)
                tf = QFont(FONT_FAMILY, 8, QFont.Bold)
                p.setFont(tf); p.setPen(accent)
                p.drawText(tb, Qt.AlignCenter, get_style(self._style_id).short_label[:1])
        elif self._state == "thinking":
            pw, lh = dimensions_for(self._size_mode, "processing")
            r = QRectF(cx - pw / 2.0, cy - lh / 2.0, pw, lh)
            p.setBrush(QColor(12, 12, 15, 246))
            p.setPen(QPen(QColor(255, 255, 255, 42), 1.0))
            p.drawRoundedRect(r, lh / 2.0, lh / 2.0)
            ix = r.x() + 14.0
            p.setPen(Qt.NoPen)
            for i in range(3):
                c = QColor(accent); c.setAlpha(int(100 + 145 * (0.5 + 0.5 * math.sin(self._phase * 1.8 - i * 1.1))))
                p.setBrush(c)
                p.drawEllipse(QPointF(ix, cy), 2.5, 2.5)
                ix += 8.0
            f = QFont(FONT_FAMILY, fpt); f.setWeight(QFont.Medium)
            p.setFont(f); p.setPen(QColor("#a1a1aa"))
            p.drawText(QRectF(ix + 5, r.y(), pw - 42, lh), Qt.AlignVCenter | Qt.AlignLeft, WORK_LABELS["processing"])
        else:
            pw, lh = dimensions_for(self._size_mode, "done")
            r = QRectF(cx - pw / 2.0, cy - lh / 2.0, pw, lh)
            p.setBrush(QColor(12, 12, 15, 246))
            p.setPen(QPen(QColor(t.success), 1.2))
            p.drawRoundedRect(r, lh / 2.0, lh / 2.0)
            p.setPen(QPen(QColor(t.success), 2.0, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.drawLine(QPointF(r.x() + 15, cy), QPointF(r.x() + 18.5, cy + 3.5))
            p.drawLine(QPointF(r.x() + 18.5, cy + 3.5), QPointF(r.x() + 24.5, cy - 3.5))
            f = QFont(FONT_FAMILY, fpt); f.setWeight(QFont.DemiBold)
            p.setFont(f); p.setPen(QColor("#f6f5f2"))
            p.drawText(QRectF(r.x() + 30, r.y(), pw - 34, lh), Qt.AlignVCenter | Qt.AlignLeft, "Inserted")
        p.end()


# ------------------------------------------------------------------ main window
class HubWindow(QMainWindow):
    status_changed = Signal(str)
    dictation_finished = Signal(object)
    error_raised = Signal(object)
    no_speech = Signal(object)
    model_finished = Signal(str, bool)
    mic_test_done = Signal(str, float, float)
    insert_failed = Signal(object)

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

        self.setWindowTitle("MOZHI — Local Voice Studio")
        self.resize(1060, 700)
        self.setMinimumSize(880, 590)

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
        self._rail_swatches: dict[str, SwatchDot] = {}
        self._cust_swatches: dict[str, SwatchDot] = {}
        self._theme_tiles: dict[str, ThemeTile] = {}
        self._shortcut_chips: dict[str, QPushButton] = {}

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
        if theme_id not in THEMES:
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
        for tid, tile in self._theme_tiles.items():
            tile.setChecked(tid == theme_id)
            tile.set_accent(self._active_theme.accent.hex)
        for aid, dot in self._rail_swatches.items():
            dot.setChecked(aid == accent_id)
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

    def _refresh_nav_icons(self) -> None:
        t = self._active_theme.palette
        a = self._active_theme.accent.hex
        for icon_name, btn in self._nav_buttons:
            col = a if btn.isChecked() else t.ink_soft
            btn.setIcon(make_nav_icon(icon_name, col, 17))

    def _refresh_status_dot(self) -> None:
        t = self._active_theme.palette
        a = self._active_theme.accent.hex
        colors = {
            "idle": t.muted,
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

    # ------------------------------------------------------------------ rail
    def _build_rail(self) -> QFrame:
        rail = QFrame()
        rail.setObjectName("Rail")
        rail.setFixedWidth(202)
        lay = QVBoxLayout(rail)
        lay.setContentsMargins(14, 20, 14, 16)
        lay.setSpacing(4)

        # Brand lockup
        brand = QHBoxLayout()
        brand.setSpacing(10)
        self._brand_mark = BrandMark(30)
        brand.addWidget(self._brand_mark)
        col = QVBoxLayout()
        col.setSpacing(0)
        name = QLabel("MOZHI")
        wordmark_font = QFont(FONT_FAMILY)
        wordmark_font.setPixelSize(15)
        wordmark_font.setWeight(QFont.ExtraBold)
        wordmark_font.setLetterSpacing(QFont.AbsoluteSpacing, 1.8)
        name.setFont(wordmark_font)
        sub = QLabel("LOCAL VOICE")
        sub.setObjectName("Eyebrow")
        col.addWidget(name)
        col.addWidget(sub)
        brand.addLayout(col)
        brand.addStretch()
        lay.addLayout(brand)
        lay.addSpacing(20)

        self._nav_group = QButtonGroup(self)
        self._nav_group.setExclusive(True)
        nav_spec = (
            ("dictate", "Dictate", self.PAGE_DICTATE),
            ("history", "History", self.PAGE_HISTORY),
            ("dictionary", "Dictionary", self.PAGE_DICTIONARY),
            ("models", "Models", self.PAGE_MODELS),
            ("customize", "Customize", self.PAGE_CUSTOMIZE),
            ("settings", "Settings", self.PAGE_SETTINGS),
            ("about", "About", self.PAGE_ABOUT),
        )
        for icon_name, label, idx in nav_spec:
            btn = QPushButton(label)
            btn.setObjectName("NavBtn")
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda _c, i=idx: self._switch_page(i))
            self._nav_group.addButton(btn)
            self._nav_buttons.append((icon_name, btn))
            lay.addWidget(btn)

        lay.addStretch()

        # Quick accent dot switcher right on the rail
        sw_lbl = QLabel("ACCENT")
        sw_lbl.setObjectName("Eyebrow")
        lay.addWidget(sw_lbl)
        sw_row = QHBoxLayout()
        sw_row.setSpacing(3)
        sw_grp = QButtonGroup(self)
        sw_grp.setExclusive(True)
        for aid, spec in ACCENTS.items():
            dot = SwatchDot(aid, spec.hex, spec.name, size=16)
            dot.clicked.connect(lambda _c, a=aid: self._apply_theme(self._theme_id, a))
            sw_grp.addButton(dot)
            self._rail_swatches[aid] = dot
            sw_row.addWidget(dot)
        sw_row.addStretch()
        lay.addLayout(sw_row)
        lay.addSpacing(10)

        div = QFrame()
        div.setObjectName("Divider")
        lay.addWidget(div)
        lay.addSpacing(8)

        # Compact live status strip
        st_row = QHBoxLayout()
        st_row.setSpacing(6)
        self._rail_dot = QLabel("●")
        self._rail_state = QLabel("Ready")
        self._rail_state.setStyleSheet("font-size: 12px; font-weight: 600;")
        st_row.addWidget(self._rail_dot)
        st_row.addWidget(self._rail_state)
        st_row.addStretch()
        self._rail_shortcut = QLabel("Win+Shift")
        self._rail_shortcut.setObjectName("MonoMeta")
        st_row.addWidget(self._rail_shortcut)
        lay.addLayout(st_row)

        self._rail_model = QLabel("base.en · CPU")
        self._rail_model.setObjectName("MonoMeta")
        lay.addWidget(self._rail_model)
        return rail

    # ------------------------------------------------------------------ page chrome
    def _page_header(self, title: str, subtitle: str | None = None) -> QHBoxLayout:
        """Consistent page title + subtitle lockup used by every top-level page."""
        hdr = QHBoxLayout()
        hdr.setContentsMargins(0, 0, 0, 4)
        col = QVBoxLayout()
        col.setSpacing(3)
        t = QLabel(title)
        t.setObjectName("DisplayTitle")
        col.addWidget(t)
        if subtitle:
            st = QLabel(subtitle)
            st.setObjectName("PageSubtitle")
            st.setWordWrap(True)
            col.addWidget(st)
        hdr.addLayout(col, 1)
        return hdr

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

    # ------------------------------------------------------------------ page: Dictate
    def _build_dictate_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(34, 26, 34, 22)
        lay.setSpacing(18)

        # Top minimalist header + hairline telemetry
        hdr = QHBoxLayout()
        title_col = QVBoxLayout()
        title_col.setSpacing(4)
        t = QLabel("Dictate")
        t.setObjectName("DisplayTitle")
        self._telemetry_line = QLabel("0 dictations · 0 words · base.en")
        self._telemetry_line.setObjectName("MonoMeta")
        title_col.addWidget(t)
        title_col.addWidget(self._telemetry_line)
        hdr.addLayout(title_col, 1)

        # Quick pill: Customize shortcut / theme
        btn_cust = QPushButton("Customize")
        btn_cust.setObjectName("Ghost")
        btn_cust.clicked.connect(lambda: self._switch_page(self.PAGE_CUSTOMIZE))
        hdr.addWidget(btn_cust, alignment=Qt.AlignTop)
        lay.addLayout(hdr)

        # Minimalist centerpiece: VoiceOrb + live status + shortcut keycaps
        orb_row = QHBoxLayout()
        orb_row.setSpacing(22)
        self._orb = VoiceOrb()
        self._orb.clicked.connect(lambda: self.on_record_toggle())
        orb_row.addWidget(self._orb)

        info_col = QVBoxLayout()
        info_col.setSpacing(6)
        self._dictate_status = QLabel("Ready to listen")
        self._dictate_status.setStyleSheet("font-size: 20px; font-weight: 700;")
        self._dictate_sub = QLabel(_DEFAULT_DICTATE_SUB)
        self._dictate_sub.setObjectName("Muted")
        self._dictate_sub.setWordWrap(True)
        info_col.addWidget(self._dictate_status)
        info_col.addWidget(self._dictate_sub)

        self._keys_container = QHBoxLayout()
        self._keys_container.setSpacing(14)
        info_col.addLayout(self._keys_container)
        orb_row.addLayout(info_col, 1)

        self._rec_timer_label = QLabel("")
        self._rec_timer_label.setObjectName("MonoMeta")
        self._rec_timer_label.setStyleSheet("font-size: 16px; font-weight: 700;")
        orb_row.addWidget(self._rec_timer_label, alignment=Qt.AlignVCenter)
        lay.addLayout(orb_row)

        # Underline Writing Style bar (editorial, zero box clutter)
        tone_wrap = QWidget()
        tw_lay = QVBoxLayout(tone_wrap)
        tw_lay.setContentsMargins(0, 0, 0, 0)
        tw_lay.setSpacing(4)
        tone_row = QHBoxLayout()
        tone_row.setSpacing(2)
        self._style_group = QButtonGroup(self)
        self._style_group.setExclusive(True)
        for spec in STYLES:
            btn = QPushButton(spec.label)
            btn.setObjectName("ToneTab")
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setToolTip(spec.description)
            btn.clicked.connect(lambda _c, sid=spec.id: self._select_style(sid))
            self._style_group.addButton(btn)
            self._style_buttons[spec.id] = btn
            tone_row.addWidget(btn)
        tone_row.addStretch()
        self._style_desc = QLabel("")
        self._style_desc.setObjectName("Muted")
        tone_row.addWidget(self._style_desc)
        tw_lay.addLayout(tone_row)
        d = QFrame(); d.setObjectName("Divider")
        tw_lay.addWidget(d)
        lay.addWidget(tone_wrap)

        # Unified Editorial Split Transcript Pane (one clean surface, hairline divider)
        pane = QFrame()
        pane.setObjectName("TranscriptPane")
        pl = QHBoxLayout(pane)
        pl.setContentsMargins(0, 0, 0, 0)
        pl.setSpacing(0)

        # Left column: SPOKEN (raw)
        left_w = QWidget()
        ll = QVBoxLayout(left_w)
        ll.setContentsMargins(20, 16, 18, 14)
        ll.setSpacing(8)
        lh = QHBoxLayout()
        raw_eyebrow = QLabel("SPOKEN")
        raw_eyebrow.setObjectName("Eyebrow")
        self._raw_words_lbl = QLabel("0 words")
        self._raw_words_lbl.setObjectName("MonoMeta")
        lh.addWidget(raw_eyebrow)
        lh.addStretch()
        lh.addWidget(self._raw_words_lbl)
        ll.addLayout(lh)

        self._dictate_raw = QTextEdit()
        self._dictate_raw.setObjectName("EditorialTextRaw")
        self._dictate_raw.setPlaceholderText("Your raw voice transcript appears here — or type casual text to preview Formal mode…")
        self._dictate_raw.textChanged.connect(self._update_word_counts)
        ll.addWidget(self._dictate_raw, 1)

        lb = QHBoxLayout()
        btn_sample = QPushButton("Try sample")
        btn_sample.setObjectName("Ghost")
        btn_sample.clicked.connect(self._load_sample_text)
        btn_apply = QPushButton("Re-style →")
        btn_apply.clicked.connect(self._reformat_raw_preview)
        lb.addWidget(btn_sample)
        lb.addStretch()
        lb.addWidget(btn_apply)
        ll.addLayout(lb)

        # Right column: POLISHED (final)
        right_w = QWidget()
        rl = QVBoxLayout(right_w)
        rl.setContentsMargins(20, 16, 20, 14)
        rl.setSpacing(8)
        rh = QHBoxLayout()
        fin_eyebrow = QLabel("POLISHED")
        fin_eyebrow.setObjectName("Eyebrow")
        self._final_meta_badge = QLabel("ready")
        self._final_meta_badge.setObjectName("Pill")
        rh.addWidget(fin_eyebrow)
        rh.addStretch()
        rh.addWidget(self._final_meta_badge)
        rl.addLayout(rh)

        self._dictate_final = QTextEdit()
        self._dictate_final.setObjectName("EditorialText")
        self._dictate_final.setPlaceholderText("Polished output ready for pasting appears here.")
        rl.addWidget(self._dictate_final, 1)

        rb = QHBoxLayout()
        btn_clear = QPushButton("Clear")
        btn_clear.setObjectName("Ghost")
        btn_clear.clicked.connect(self._clear_dictate_boxes)
        btn_copy = QPushButton("Copy")
        btn_copy.clicked.connect(self._copy_final)
        btn_insert = QPushButton("Insert")
        btn_insert.setObjectName("Primary")
        btn_insert.clicked.connect(self._reinsert_final)
        btn_copy.setEnabled(False)
        btn_insert.setEnabled(False)
        self._btn_dictate_copy = btn_copy
        self._btn_dictate_insert = btn_insert
        self._dictate_final.textChanged.connect(self._update_dictate_actions)
        rb.addWidget(btn_clear)
        rb.addStretch()
        rb.addWidget(btn_copy)
        rb.addWidget(btn_insert)
        rl.addLayout(rb)

        vd = QFrame(); vd.setObjectName("VDivider")
        pl.addWidget(left_w, 1)
        pl.addWidget(vd)
        pl.addWidget(right_w, 1)
        lay.addWidget(pane, 1)
        return page

    # ------------------------------------------------------------------ page: Customize
    def _build_customize_page(self) -> QWidget:
        outer = QWidget()
        outer_lay = QVBoxLayout(outer)
        outer_lay.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        inner = QWidget()
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(34, 26, 34, 28)
        lay.setSpacing(16)

        lay.addLayout(self._page_header(
            "Customize",
            "Personalize MOZHI's theme, accent color, tiny floating indicator, and shortcuts. Changes apply live.",
        ))

        # ---- Theme & Accent
        th_card, thl = self._panel("THEME & ACCENT")
        tiles_row = QHBoxLayout()
        tiles_row.setSpacing(10)
        t_grp = QButtonGroup(self)
        t_grp.setExclusive(True)
        for tid in ("obsidian", "parchment", "midnight", "graphite"):
            tile = ThemeTile(tid)
            tile.clicked.connect(lambda _c, th=tid: self._apply_theme(th, self._accent_id))
            t_grp.addButton(tile)
            self._theme_tiles[tid] = tile
            tiles_row.addWidget(tile, 1)
        thl.addLayout(tiles_row)

        acc_row = QHBoxLayout()
        acc_row.setSpacing(8)
        acc_row.addWidget(QLabel("Signal accent"))
        acc_row.addSpacing(8)
        a_grp = QButtonGroup(self)
        a_grp.setExclusive(True)
        for aid, spec in ACCENTS.items():
            dot = SwatchDot(aid, spec.hex, spec.name, size=24)
            dot.clicked.connect(lambda _c, a=aid: self._apply_theme(self._theme_id, a))
            a_grp.addButton(dot)
            self._cust_swatches[aid] = dot
            acc_row.addWidget(dot)
        acc_row.addStretch()
        thl.addLayout(acc_row)
        lay.addWidget(th_card)

        # ---- Tiny Floating Indicator (Flow Bar)
        fb_card, fbl = self._panel("TINY FLOATING INDICATOR")
        self._fb_preview = FlowBarPreview()
        fbl.addWidget(self._fb_preview)

        prev_btns = QHBoxLayout()
        prev_btns.setSpacing(6)
        pv_lbl = QLabel("Preview state:")
        pv_lbl.setObjectName("Muted")
        prev_btns.addWidget(pv_lbl)
        pv_grp = QButtonGroup(self)
        pv_grp.setExclusive(True)
        for label, st_key in (("Idle", "idle"), ("Listening", "recording"), ("Transcribing", "thinking"), ("Inserted", "done")):
            b = QPushButton(label)
            b.setObjectName("SegBtn")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setChecked(st_key == "recording")
            b.clicked.connect(lambda _c, sk=st_key: self._fb_preview.configure(state=sk))
            pv_grp.addButton(b)
            prev_btns.addWidget(b)
        prev_btns.addStretch()
        fbl.addLayout(prev_btns)

        row1 = QHBoxLayout()
        row1.setSpacing(14)

        ic = QVBoxLayout()
        ic.addWidget(QLabel("When idle"))
        self._cb_fb_idle = QComboBox()
        self._cb_fb_idle.addItem("Micro pill (46×8)", "pill")
        self._cb_fb_idle.addItem("Tiny dot (20×20)", "dot")
        self._cb_fb_idle.addItem("Hidden until listening", "hidden")
        ii = self._cb_fb_idle.findData(self.settings.get("flow_bar_idle", "pill"))
        self._cb_fb_idle.setCurrentIndex(ii if ii >= 0 else 0)
        self._cb_fb_idle.currentIndexChanged.connect(self._on_fb_idle_changed)
        ic.addWidget(self._cb_fb_idle)
        row1.addLayout(ic, 1)

        pc = QVBoxLayout()
        pc.addWidget(QLabel("Position"))
        self._cb_flowbar = QComboBox()
        self._cb_flowbar.addItem("Bottom center", "bottom")
        self._cb_flowbar.addItem("Top center (notch)", "top")
        self._cb_flowbar.addItem("Near cursor", "cursor")
        self._cb_flowbar.addItem("Always hidden", "hidden")
        pi = self._cb_flowbar.findData(self.settings.get("flow_bar_pos", "bottom"))
        self._cb_flowbar.setCurrentIndex(pi if pi >= 0 else 0)
        self._cb_flowbar.currentIndexChanged.connect(self._on_flowbar_pos_changed)
        pc.addWidget(self._cb_flowbar)
        row1.addLayout(pc, 1)

        sc = QVBoxLayout()
        sc.addWidget(QLabel("Listening pill size"))
        self._cb_fb_size = QComboBox()
        self._cb_fb_size.addItem("Tiny", "tiny")
        self._cb_fb_size.addItem("Small (default)", "small")
        self._cb_fb_size.addItem("Medium", "medium")
        si = self._cb_fb_size.findData(self.settings.get("flow_bar_size", "small"))
        self._cb_fb_size.setCurrentIndex(si if si >= 0 else 1)
        self._cb_fb_size.currentIndexChanged.connect(self._on_fb_size_changed)
        sc.addWidget(self._cb_fb_size)
        row1.addLayout(sc, 1)
        fbl.addLayout(row1)

        op_row = QHBoxLayout()
        op_row.addWidget(QLabel("Idle opacity"))
        self._sl_fb_opacity = QSlider(Qt.Horizontal)
        self._sl_fb_opacity.setRange(25, 100)
        cur_op = int(round(self._safe_float(self.settings.get("flow_bar_opacity", "0.75"), 0.75) * 100))
        self._sl_fb_opacity.setValue(max(25, min(100, cur_op)))
        self._sl_fb_opacity.valueChanged.connect(self._on_fb_opacity_changed)
        op_row.addWidget(self._sl_fb_opacity, 1)
        self._lbl_fb_opacity = QLabel(f"{self._sl_fb_opacity.value()}%")
        self._lbl_fb_opacity.setObjectName("MonoMeta")
        self._lbl_fb_opacity.setFixedWidth(40)
        op_row.addWidget(self._lbl_fb_opacity)
        fbl.addLayout(op_row)

        self._cb_fb_tag = QCheckBox("Show style initial badge (N / F / C / E) while listening")
        self._cb_fb_tag.setChecked(self.settings.get("flow_bar_show_style", "false") == "true")
        self._cb_fb_tag.stateChanged.connect(self._on_fb_tag_changed)
        fbl.addWidget(self._cb_fb_tag)
        lay.addWidget(fb_card)

        # ---- Global Shortcut Preset
        sc_card, scl = self._panel("LISTEN SHORTCUT")
        sc_desc = QLabel("Hold your shortcut to listen and speak; add Space to toggle hands-free mode. Applies live.")
        sc_desc.setObjectName("Muted")
        sc_desc.setWordWrap(True)
        scl.addWidget(sc_desc)

        chips_row = QHBoxLayout()
        chips_row.setSpacing(8)
        sc_grp = QButtonGroup(self)
        sc_grp.setExclusive(True)
        for preset in list_shortcut_presets():
            btn = QPushButton(preset.label)
            btn.setObjectName("PresetChip")
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda _c, pid=preset.id: self._select_shortcut_preset(pid))
            sc_grp.addButton(btn)
            self._shortcut_chips[preset.id] = btn
            chips_row.addWidget(btn)
        chips_row.addStretch()
        scl.addLayout(chips_row)

        self._cb_chime = QCheckBox("Play a subtle audio chime when listening starts and stops")
        self._cb_chime.setChecked(self.settings.get("sound_chime", "true") == "true")
        self._cb_chime.stateChanged.connect(lambda s: self._save("sound_chime", "true" if s == 2 else "false"))
        scl.addWidget(self._cb_chime)
        lay.addWidget(sc_card)

        lay.addStretch()
        scroll.setWidget(inner)
        outer_lay.addWidget(scroll)
        return outer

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

    def _on_fb_idle_changed(self, _i: int) -> None:
        mode = str(self._cb_fb_idle.currentData() or "pill")
        self._save("flow_bar_idle", mode)
        if self._flow_bar is not None:
            self._flow_bar.set_idle_mode(mode)
        self._sync_preview()

    def _on_flowbar_pos_changed(self, _i: int) -> None:
        pos = str(self._cb_flowbar.currentData() or "bottom")
        self._save("flow_bar_pos", pos)
        if self._flow_bar is not None:
            self._flow_bar.set_placement(pos)

    def _on_fb_size_changed(self, _i: int) -> None:
        sz = str(self._cb_fb_size.currentData() or "small")
        self._save("flow_bar_size", sz)
        if self._flow_bar is not None:
            self._flow_bar.set_size_mode(sz)
        self._sync_preview()

    def _on_fb_opacity_changed(self, val: int) -> None:
        self._lbl_fb_opacity.setText(f"{val}%")
        op = f"{val / 100.0:.2f}"
        self._save("flow_bar_opacity", op)
        if self._flow_bar is not None:
            self._flow_bar.set_idle_opacity(val / 100.0)

    def _on_fb_tag_changed(self, state: int) -> None:
        show = state == 2
        self._save("flow_bar_show_style", "true" if show else "false")
        if self._flow_bar is not None:
            self._flow_bar.set_show_style_tag(show)
        self._sync_preview()

    def _select_shortcut_preset(self, preset_id: str) -> None:
        self._save("shortcut_preset", preset_id)
        self._apply_shortcut_ui(preset_id)

    def _apply_shortcut_ui(self, preset_id: str) -> None:
        preset = get_shortcut_preset(preset_id)
        for pid, btn in self._shortcut_chips.items():
            btn.setChecked(pid == preset.id)
        self._rail_shortcut.setText(preset.label.replace(" ", ""))
        if self._tray is not None:
            self._tray.set_shortcut_label(preset.label)
        # Rebuild Dictate keycap strip
        while self._keys_container.count():
            item = self._keys_container.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        for label, keys in (
            ("Listen:", preset.ptt_keys),
            ("Hands-free:", preset.hf_keys),
            ("Cancel:", ("Esc",)),
        ):
            grp = QWidget()
            gl = QHBoxLayout(grp)
            gl.setContentsMargins(0, 0, 0, 0)
            gl.setSpacing(6)
            l = QLabel(label)
            l.setObjectName("Muted")
            gl.addWidget(l)
            gl.addWidget(_make_keycaps(keys))
            self._keys_container.addWidget(grp)
        self._keys_container.addStretch()

    # ------------------------------------------------------------------ page: History
    def _build_history_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(34, 26, 34, 22)
        lay.setSpacing(12)

        hdr = self._page_header("History", "Search, inspect, copy, or re-insert past dictations.")
        self._btn_clear_history = QPushButton("Clear All")
        self._btn_clear_history.setObjectName("Danger")
        self._btn_clear_history.clicked.connect(self._clear_history)
        hdr.addWidget(self._btn_clear_history, alignment=Qt.AlignVCenter)
        lay.addLayout(hdr)

        bar = QHBoxLayout()
        self._history_search = QLineEdit()
        self._history_search.setPlaceholderText("Search dictations…")
        self._history_search.textChanged.connect(self._refresh_history)
        bar.addWidget(self._history_search, 1)
        btn_ref = QPushButton("Refresh")
        btn_ref.clicked.connect(self._refresh_history)
        bar.addWidget(btn_ref)
        lay.addLayout(bar)

        self._history_table = QTableWidget(0, 6)
        self._history_table.setHorizontalHeaderLabels([
            "TIME", "MODE", "WORDS", "LATENCY", "AUDIO", "OUTPUT",
        ])
        hh = self._history_table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(5, QHeaderView.Stretch)
        self._history_table.setAlternatingRowColors(True)
        self._history_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self._history_table.setSelectionMode(QAbstractItemView.SingleSelection)
        self._history_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self._history_table.verticalHeader().setVisible(False)
        self._history_table.verticalHeader().setDefaultSectionSize(38)
        self._history_table.itemSelectionChanged.connect(self._on_history_selected)
        self._history_empty = self._make_empty_state(
            self._history_table,
            "No dictations yet.\nHold your shortcut and speak — your local history will appear here.",
        )
        lay.addWidget(self._history_table, 2)

        detail, dl = self._panel("SELECTED ENTRY")
        dh = QHBoxLayout()
        dh.addStretch()
        self._btn_hist_copy = QPushButton("Copy")
        self._btn_hist_copy.clicked.connect(self._copy_selected_history)
        self._btn_hist_insert = QPushButton("Insert")
        self._btn_hist_insert.setObjectName("Primary")
        self._btn_hist_insert.clicked.connect(self._reinsert_selected_history)
        self._btn_hist_del = QPushButton("Delete")
        self._btn_hist_del.setObjectName("Danger")
        self._btn_hist_del.clicked.connect(self._delete_selected_history)
        for b in (self._btn_hist_copy, self._btn_hist_insert, self._btn_hist_del):
            b.setEnabled(False)
            dh.addWidget(b)
        dl.addLayout(dh)

        cols = QHBoxLayout(); cols.setSpacing(12)
        self._hist_raw_view = QTextEdit(); self._hist_raw_view.setReadOnly(True)
        self._hist_raw_view.setPlaceholderText("Spoken transcript"); self._hist_raw_view.setMaximumHeight(96)
        self._hist_final_view = QTextEdit(); self._hist_final_view.setReadOnly(True)
        self._hist_final_view.setPlaceholderText("Polished output"); self._hist_final_view.setMaximumHeight(96)
        cols.addWidget(self._hist_raw_view)
        cols.addWidget(self._hist_final_view)
        dl.addLayout(cols)
        lay.addWidget(detail)
        return page

    # ------------------------------------------------------------------ page: Dictionary
    def _build_dictionary_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(34, 26, 34, 22)
        lay.setSpacing(14)

        lay.addLayout(self._page_header(
            "Dictionary",
            "Bias Whisper toward your vocabulary and define automatic text replacements.",
        ))

        vc, vl = self._panel("CUSTOM VOCABULARY (HOTWORDS)")
        vd = QLabel("One word or phrase per line — boosts accuracy for names, brands, and technical terms.")
        vd.setObjectName("Muted"); vd.setWordWrap(True)
        vl.addWidget(vd)
        self._dict_vocab = QTextEdit()
        self._dict_vocab.setPlaceholderText("Kubernetes\nPostgreSQL\nTypeScript\nMOZHI")
        self._dict_vocab.setPlainText(self.settings.get("dictionary_vocab", ""))
        self._dict_vocab.setMaximumHeight(115)
        self._dict_vocab.textChanged.connect(
            lambda: self._save("dictionary_vocab", self._dict_vocab.toPlainText())
        )
        vl.addWidget(self._dict_vocab)
        lay.addWidget(vc)

        rc, rl = self._panel("TEXT REPLACEMENTS")
        add_row = QHBoxLayout(); add_row.setSpacing(8)
        self._rep_src = QLineEdit(); self._rep_src.setPlaceholderText("Heard phrase (e.g. cube net ease)")
        self._rep_dst = QLineEdit(); self._rep_dst.setPlaceholderText("Replace with (e.g. Kubernetes)")
        btn_add = QPushButton("Add")
        btn_add.setObjectName("Primary")
        btn_add.clicked.connect(self._add_replacement)
        add_row.addWidget(self._rep_src, 1)
        add_row.addWidget(QLabel("→"))
        add_row.addWidget(self._rep_dst, 1)
        add_row.addWidget(btn_add)
        rl.addLayout(add_row)

        self._rep_table = QTableWidget(0, 3)
        self._rep_table.setHorizontalHeaderLabels(["HEARD", "OUTPUT", "ACTION"])
        rh = self._rep_table.horizontalHeader()
        rh.setSectionResizeMode(0, QHeaderView.Stretch)
        rh.setSectionResizeMode(1, QHeaderView.Stretch)
        rh.setSectionResizeMode(2, QHeaderView.Fixed)
        self._rep_table.setColumnWidth(2, 108)
        self._rep_table.verticalHeader().setVisible(False)
        self._rep_table.verticalHeader().setDefaultSectionSize(42)
        self._rep_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self._rep_empty = self._make_empty_state(
            self._rep_table,
            "No replacements yet.\nAdd a heard phrase and its output above.",
        )
        rl.addWidget(self._rep_table, 1)
        lay.addWidget(rc, 1)
        return page

    # ------------------------------------------------------------------ page: Models
    def _build_models_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(34, 26, 34, 22)
        lay.setSpacing(12)

        hdr = self._page_header(
            "Models",
            "Local Faster-Whisper engines — download once, run offline forever.",
        )
        self._models_backend_badge = QLabel("CPU int8")
        self._models_backend_badge.setObjectName("PillOk")
        self._models_backend_badge.setFixedHeight(26)
        self._models_backend_badge.setAlignment(Qt.AlignCenter)
        hdr.addWidget(self._models_backend_badge, alignment=Qt.AlignVCenter)
        btn_dir = QPushButton("Open Folder")
        btn_dir.clicked.connect(lambda: _open_folder(models_dir()))
        hdr.addWidget(btn_dir, alignment=Qt.AlignVCenter)
        lay.addLayout(hdr)

        self._models_table = QTableWidget(0, 6)
        self._models_table.setHorizontalHeaderLabels([
            "MODEL", "LANG", "SIZE", "SPEED", "ACCURACY", "ACTION",
        ])
        mh = self._models_table.horizontalHeader()
        mh.setSectionResizeMode(0, QHeaderView.Stretch)
        mh.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        mh.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        mh.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        mh.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        mh.setSectionResizeMode(5, QHeaderView.Fixed)
        self._models_table.setColumnWidth(5, 118)
        self._models_table.setAlternatingRowColors(True)
        self._models_table.verticalHeader().setVisible(False)
        self._models_table.verticalHeader().setDefaultSectionSize(44)
        self._models_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        lay.addWidget(self._models_table, 1)

        self._model_progress = QProgressBar()
        self._model_progress.setRange(0, 0)
        self._model_progress.hide()
        lay.addWidget(self._model_progress)

        self._model_note = QLabel("Recommended upgrade for casual English & accents: Small English (small.en) or Distil-Small (distil-small.en).")
        self._model_note.setObjectName("Muted")
        self._model_note.setWordWrap(True)
        lay.addWidget(self._model_note)
        return page

    # ------------------------------------------------------------------ page: Settings
    def _build_settings_page(self) -> QWidget:
        outer = QWidget()
        outer_lay = QVBoxLayout(outer)
        outer_lay.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        inner = QWidget()
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(34, 26, 34, 28)
        lay.setSpacing(14)

        lay.addLayout(self._page_header(
            "Settings",
            "Speech engine, cleanup rules, writing styles, microphone calibration, and privacy.",
        ))

        # Speech recognition
        asr, al = self._panel("SPEECH RECOGNITION")
        grid = QHBoxLayout(); grid.setSpacing(12)
        p_col = QVBoxLayout(); p_col.addWidget(QLabel("Decoding accuracy"))
        self._cb_beam = QComboBox()
        self._cb_beam.addItem("Fast (beam 1)", "1")
        self._cb_beam.addItem("Balanced (beam 5)", "5")
        self._cb_beam.addItem("Accurate (beam 8)", "8")
        bi = self._cb_beam.findData(str(self.settings.get("beam_size", "5")))
        self._cb_beam.setCurrentIndex(bi if bi >= 0 else 1)
        self._cb_beam.currentIndexChanged.connect(lambda _i: self._save("beam_size", str(self._cb_beam.currentData())))
        p_col.addWidget(self._cb_beam); grid.addLayout(p_col, 1)

        l_col = QVBoxLayout(); l_col.addWidget(QLabel("Language (multilingual)"))
        self._cb_lang = QComboBox()
        for label, code in (("Auto-detect", ""), ("English", "en"), ("Hindi", "hi"), ("Spanish", "es"), ("French", "fr"), ("German", "de"), ("Japanese", "ja"), ("Chinese", "zh")):
            self._cb_lang.addItem(label, code)
        li = self._cb_lang.findData(str(self.settings.get("language", "")))
        self._cb_lang.setCurrentIndex(li if li >= 0 else 0)
        self._cb_lang.currentIndexChanged.connect(lambda _i: self._save("language", str(self._cb_lang.currentData())))
        l_col.addWidget(self._cb_lang); grid.addLayout(l_col, 1)

        d_col = QVBoxLayout(); d_col.addWidget(QLabel("Compute device"))
        self._cb_device = QComboBox()
        self._cb_device.addItem("Auto", "auto")
        self._cb_device.addItem("CPU (int8)", "cpu")
        self._cb_device.addItem("CUDA GPU", "cuda")
        di = self._cb_device.findData(str(self.settings.get("device", "auto")))
        self._cb_device.setCurrentIndex(di if di >= 0 else 0)
        self._cb_device.currentIndexChanged.connect(lambda _i: self._save("device", str(self._cb_device.currentData())))
        d_col.addWidget(self._cb_device); grid.addLayout(d_col, 1)
        al.addLayout(grid)

        self._cb_norm = QCheckBox("Normalize quiet microphones && filter low-frequency hum")
        self._cb_norm.setChecked(self.settings.get("normalize_audio", "true") == "true")
        self._cb_norm.stateChanged.connect(lambda s: self._save("normalize_audio", "true" if s == 2 else "false"))
        al.addWidget(self._cb_norm)

        self._cb_halluc = QCheckBox("Hallucination guard (drops silence artifacts like \"Thank you.\")")
        self._cb_halluc.setChecked(self.settings.get("hallucination_guard", "true") == "true")
        self._cb_halluc.stateChanged.connect(lambda s: self._save("hallucination_guard", "true" if s == 2 else "false"))
        al.addWidget(self._cb_halluc)
        lay.addWidget(asr)

        # Writing style & cleanup
        ed, el = self._panel("WRITING STYLE & CLEANUP")
        st_row = QHBoxLayout()
        st_row.addWidget(QLabel("Default style"))
        self._cb_style = QComboBox()
        for spec in STYLES:
            self._cb_style.addItem(spec.label, spec.id)
        si = self._cb_style.findData(normalize_style(self.settings.get("style", "natural")))
        self._cb_style.setCurrentIndex(si if si >= 0 else 0)
        self._cb_style.currentIndexChanged.connect(lambda _i: self._select_style(str(self._cb_style.currentData())))
        st_row.addWidget(self._cb_style, 1)
        el.addLayout(st_row)

        self._cb_rules = QCheckBox("Deterministic cleanup rules (fillers, spacing, capitalization)")
        self._cb_rules.setChecked(self.settings.get("rules_enabled", "true") == "true")
        self._cb_rules.stateChanged.connect(lambda s: self._save("rules_enabled", "true" if s == 2 else "false"))
        el.addWidget(self._cb_rules)

        self._cb_spoken_punct = QCheckBox("Spoken punctuation (\"comma\", \"period\", \"new line\")")
        self._cb_spoken_punct.setChecked(self.settings.get("spoken_punctuation", "true") == "true")
        self._cb_spoken_punct.stateChanged.connect(lambda s: self._save("spoken_punctuation", "true" if s == 2 else "false"))
        el.addWidget(self._cb_spoken_punct)

        self._cb_disfluency = QCheckBox("Clean up stutters && self-corrections (\"no wait\", repeats)")
        self._cb_disfluency.setChecked(self.settings.get("disfluency", "true") == "true")
        self._cb_disfluency.stateChanged.connect(lambda s: self._save("disfluency", "true" if s == 2 else "false"))
        el.addWidget(self._cb_disfluency)
        lay.addWidget(ed)

        # Microphone
        mic, ml = self._panel("MICROPHONE")
        mic_row = QHBoxLayout(); mic_row.setSpacing(8)
        self._cb_mic = QComboBox(); self._cb_mic.setMinimumWidth(280)
        self._fill_mic_combo()
        self._cb_mic.currentIndexChanged.connect(self._on_mic_changed)
        mic_row.addWidget(self._cb_mic, 1)
        btn_ref = QPushButton("Refresh"); btn_ref.clicked.connect(self._fill_mic_combo)
        mic_row.addWidget(btn_ref)
        self._btn_test_mic = QPushButton("Test Mic (2s)"); self._btn_test_mic.setObjectName("Primary")
        self._btn_test_mic.clicked.connect(self._test_mic)
        mic_row.addWidget(self._btn_test_mic)
        ml.addLayout(mic_row)
        self._mic_test_bar = QProgressBar(); self._mic_test_bar.setRange(0, 100); self._mic_test_bar.setValue(0)
        ml.addWidget(self._mic_test_bar)
        self._mic_note = QLabel("MOZHI opens the microphone only while you hold your shortcut.")
        self._mic_note.setObjectName("Muted")
        ml.addWidget(self._mic_note)
        lay.addWidget(mic)

        # Insertion & Privacy
        ins, il = self._panel("INSERTION & PRIVACY")
        self._cb_clipboard = QCheckBox("Use clipboard paste with save/restore (plain-text clipboards only; rich clipboards are left untouched)")
        self._cb_clipboard.setChecked(self.settings.get("clipboard_restore", "true") == "true")
        self._cb_clipboard.stateChanged.connect(lambda s: self._save("clipboard_restore", "true" if s == 2 else "false"))
        il.addWidget(self._cb_clipboard)

        self._cb_typing = QCheckBox("Enable keyboard typing fallback when paste is blocked")
        self._cb_typing.setChecked(self.settings.get("typing_fallback", "true") == "true")
        self._cb_typing.stateChanged.connect(lambda s: self._save("typing_fallback", "true" if s == 2 else "false"))
        il.addWidget(self._cb_typing)

        self._cb_autocopy = QCheckBox("Auto-copy text when no external text box is focused")
        self._cb_autocopy.setChecked(self.settings.get("auto_copy_no_target", "true") == "true")
        self._cb_autocopy.stateChanged.connect(lambda s: self._save("auto_copy_no_target", "true" if s == 2 else "false"))
        il.addWidget(self._cb_autocopy)

        ret_row = QHBoxLayout()
        ret_row.addWidget(QLabel("History retention"))
        self._cb_retention = QComboBox()
        self._cb_retention.addItem("Store locally forever", "store")
        self._cb_retention.addItem("Auto-delete after 24 hours", "24h")
        self._cb_retention.addItem("Never store history", "never")
        ri = self._cb_retention.findData(self.settings.get("retention", "store"))
        self._cb_retention.setCurrentIndex(ri if ri >= 0 else 0)
        self._cb_retention.currentIndexChanged.connect(lambda _i: self._save("retention", str(self._cb_retention.currentData())))
        ret_row.addWidget(self._cb_retention)
        ret_row.addStretch()
        btn_logs = QPushButton("Open Logs Folder")
        btn_logs.clicked.connect(lambda: _open_folder(logs_dir()))
        ret_row.addWidget(btn_logs)
        il.addLayout(ret_row)
        lay.addWidget(ins)

        lay.addStretch()
        scroll.setWidget(inner)
        outer_lay.addWidget(scroll)
        return outer

    # ------------------------------------------------------------------ page: About
    def _build_about_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(34, 26, 34, 22)
        lay.setSpacing(14)
        lay.addLayout(self._page_header("About"))

        # Brand hero
        hero = QFrame()
        hero.setObjectName("Panel")
        hl = QHBoxLayout(hero)
        hl.setContentsMargins(24, 22, 24, 22)
        hl.setSpacing(18)
        self._about_mark = BrandMark(58)
        hl.addWidget(self._about_mark, alignment=Qt.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(7)
        eyebrow = QLabel(f"MOZHI {__version__}  ·  MIT LICENSE")
        eyebrow.setObjectName("Eyebrow")
        headline = QLabel("Private voice, locally yours.")
        headline.setStyleSheet("font-size: 22px; font-weight: 700;")
        blurb = QLabel(
            "Hold a shortcut, speak, release — clean, formatted text appears in the app "
            "you are already using. No account, no cloud, no telemetry; your audio and "
            "transcripts stay on this PC."
        )
        blurb.setObjectName("PageSubtitle")
        blurb.setWordWrap(True)
        col.addWidget(eyebrow)
        col.addWidget(headline)
        col.addWidget(blurb)
        pills = QHBoxLayout()
        pills.setSpacing(8)
        for text in ("LOCAL WHISPER", "DETERMINISTIC EDITING", "ZERO TELEMETRY"):
            pill = QLabel(text)
            pill.setObjectName("Pill")
            pills.addWidget(pill)
        pills.addStretch()
        col.addSpacing(4)
        col.addLayout(pills)
        hl.addLayout(col, 1)
        lay.addWidget(hero)

        # Two-column story
        cards = QHBoxLayout()
        cards.setSpacing(14)

        how, how_l = self._panel("HOW IT WORKS")
        for step in (
            "1   Hold your shortcut and speak naturally.",
            "2   Faster-Whisper transcribes locally with Silero VAD.",
            "3   Deterministic rules apply punctuation, cleanup, and your writing style.",
            "4   MOZHI pastes into the app that was focused when you started.",
        ):
            lbl = QLabel(step)
            lbl.setWordWrap(True)
            how_l.addWidget(lbl)
        how_l.addStretch()
        cards.addWidget(how, 1)

        priv, priv_l = self._panel("PRIVACY BY DESIGN")
        for line in (
            "•  No account, no cloud, no analytics, no telemetry.",
            "•  Audio is processed in memory and never uploaded.",
            "•  Editing uses deterministic rules — no LLM or text-generation model is bundled or called.",
            "•  Logs never record transcript text, clipboard contents, or window titles.",
            "•  Native Windows password controls and elevated targets are blocked; web/Electron password boxes are not reliably detectable.",
        ):
            lbl = QLabel(line)
            lbl.setWordWrap(True)
            priv_l.addWidget(lbl)
        priv_l.addStretch()
        cards.addWidget(priv, 1)
        lay.addLayout(cards)

        sc, sl = self._panel("STACK & LICENSE")
        s_lbl = QLabel(
            f"MOZHI {__version__} · MIT License · Copyright (c) 2026 MOZHI contributors\n"
            "Python · PySide6 · SoundDevice · Silero VAD (ONNX) · Faster-Whisper (CTranslate2) · SQLite\n"
            "Third-party libraries retain their own licenses — see THIRD_PARTY_NOTICES.md."
        )
        s_lbl.setObjectName("Muted")
        s_lbl.setWordWrap(True)
        sl.addWidget(s_lbl)
        lay.addWidget(sc)
        lay.addStretch()
        return page

    # ------------------------------------------------------------------ helpers
    def _panel(self, eyebrow: str) -> tuple[QFrame, QVBoxLayout]:
        card = QFrame()
        card.setObjectName("Panel")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(20, 16, 20, 16)
        cl.setSpacing(10)
        lbl = QLabel(eyebrow)
        lbl.setObjectName("Eyebrow")
        cl.addWidget(lbl)
        return card, cl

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

    def _update_word_counts(self) -> None:
        n = len(self._dictate_raw.toPlainText().split())
        self._raw_words_lbl.setText(f"{n} word{'s' if n != 1 else ''}")

    def _update_dictate_actions(self) -> None:
        if not hasattr(self, "_btn_dictate_copy"):
            return
        has_text = bool(self._dictate_final.toPlainText().strip())
        self._btn_dictate_copy.setEnabled(has_text)
        self._btn_dictate_insert.setEnabled(has_text)

    def _load_sample_text(self) -> None:
        self._dictate_raw.setPlainText(
            "hey yeah um i'm gonna check that doc asap, no wait, tomorrow morning "
            "and i'll get back to you btw thanks bro"
        )
        self._reformat_raw_preview()

    def _reformat_raw_preview(self) -> None:
        raw = self._dictate_raw.toPlainText().strip()
        if not raw:
            return
        style_id = normalize_style(self.settings.get("style", "natural"))
        if self.orchestrator is not None and hasattr(self.orchestrator, "editor"):
            final, method, _w = self.orchestrator.editor.edit(raw, style=style_id)
        else:
            from ...editing.rules import apply_rules
            from ...editing.style import apply_style
            final = apply_style(apply_rules(raw).final_text, style_id)
            method = "rules"
        self._dictate_final.setPlainText(final)
        self._final_meta_badge.setText(f"{method} · {style_id}")

    def _clear_dictate_boxes(self) -> None:
        self._dictate_raw.clear()
        self._dictate_final.clear()
        self._final_meta_badge.setText("ready")
        self._dictate_status.setText("Ready to listen")
        self._dictate_sub.setText(_DEFAULT_DICTATE_SUB)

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
            btn.setObjectName("TableBtnDanger")
            btn.setFixedHeight(26)
            btn.clicked.connect(lambda _c, w=e.word: self._remove_replacement(w))
            self._rep_table.setCellWidget(i, 2, self._wrap_cell_btn(btn))
        if self.orchestrator is not None and hasattr(self.orchestrator, "editor"):
            self.orchestrator.editor.replacements = {e.word: e.replacement for e in rep_entries if e.replacement}
        self._set_empty_state(
            self._rep_table,
            self._rep_empty,
            "No replacements yet.\nAdd a heard phrase and its output above.",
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
            QMessageBox.warning(self, "Dictionary Error", str(exc))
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
        self._cb_mic.addItem("System default microphone", "")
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
                self._mic_note.setText("Saved microphone not found — using system default.")

    def _on_mic_changed(self, _index: int) -> None:
        if self.orchestrator is not None and self.orchestrator.session.state != SessionState.IDLE:
            self._mic_note.setText("Stop dictation before changing the microphone.")
            self._fill_mic_combo()
            return
        value = self._cb_mic.currentData() or ""
        self._save("mic_index", str(value))
        self._mic_note.setText("Microphone updated. Press Test Mic to verify input levels.")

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
        self._mic_note.setText("Recording 2 seconds — say something naturally…")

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
                    verdict = "almost silent — check Windows microphone privacy"
                elif peak < 0.02:
                    verdict = "quiet — auto-normalization will boost it"
                else:
                    verdict = "good signal"
                self.mic_test_done.emit(f"Input level {db:.0f} dBFS — {verdict}.", peak, db)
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
        from ...speech.models import list_models, is_downloaded
        current = self.settings.get("model", "base.en")
        models = list_models()
        self._models_table.setRowCount(len(models))
        for row, m in enumerate(models):
            downloaded = is_downloaded(m.id)
            rec = " ★" if m.recommended else ""
            item = QTableWidgetItem(f"{m.name} ({m.id}){rec}")
            item.setToolTip(m.notes)
            self._models_table.setItem(row, 0, item)
            self._models_table.setItem(row, 1, QTableWidgetItem("EN" if m.language == "en" else "Multi"))
            self._models_table.setItem(row, 2, QTableWidgetItem(f"~{m.size_mb} MB"))
            self._models_table.setItem(row, 3, QTableWidgetItem(m.speed))
            self._models_table.setItem(row, 4, QTableWidgetItem(m.accuracy))
            if downloaded and m.id == current:
                btn = QPushButton("Active")
                btn.setObjectName("TableBtn")
                btn.setEnabled(False)
            elif downloaded:
                btn = QPushButton("Use")
                btn.setObjectName("TableBtn")
            else:
                btn = QPushButton("Download")
                btn.setObjectName("TableBtnPrimary")
            btn.setFixedHeight(28)
            btn.setMinimumWidth(88)
            btn.clicked.connect(lambda _c, mid=m.id: self._download_model(mid))
            self._models_table.setCellWidget(row, 5, self._wrap_cell_btn(btn))
        self._refresh_stats()

    def _download_model(self, model_id: str) -> None:
        from ...speech.models import is_downloaded
        if self.orchestrator is not None and self.orchestrator.session.state != SessionState.IDLE:
            self._model_note.setText("Stop dictation before switching models.")
            return
        self._model_progress.show()
        if is_downloaded(model_id):
            self._pending_use = None
            self._model_note.setText(f"Loading {model_id}…")
            self._save("model", model_id)
            self._refresh_models()
            return
        self._pending_use = model_id
        self._model_note.setText(f"Downloading {model_id}… (one-time, fully offline after)")
        self.model_manager.ensure(model_id, callback=lambda ok: self.model_finished.emit(model_id, ok))

    def _on_model_download_done(self, model_id: str, ok: bool) -> None:
        self._model_progress.hide()
        if ok:
            if self._pending_use == model_id:
                self._pending_use = None
                busy = (
                    self.orchestrator is not None
                    and self.orchestrator.session.state != SessionState.IDLE
                )
                if busy:
                    # A dictation started while the download ran. Do not claim
                    # the model is active: the settings switch would be refused.
                    self._model_note.setText(
                        f"{model_id} downloaded. Stop dictation, then press Use to activate."
                    )
                else:
                    self._save("model", model_id)
                    self._model_note.setText(f"{model_id} downloaded and active - ready offline.")
            else:
                self._model_note.setText(f"{model_id} downloaded. Press Use to switch.")
        else:
            if self._pending_use == model_id:
                self._pending_use = None
            self._model_note.setText(f"Failed to download {model_id}. Check connection or logs.")
        self._refresh_models()

    def _on_model_status(self, status: str) -> None:
        if status == "Model ready":
            self._model_progress.hide()
            self._model_note.setText("Model loaded — ready offline.")
            self._refresh_models()
        elif status.startswith(("Downloading", "Loading")):
            self._model_progress.show()
            self._model_note.setText(status)
        elif "model" in status.lower():
            self._model_progress.hide()
            self._model_note.setText(status)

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

    # ------------------------------------------------------------------ bus handlers
    @Slot(str)
    def _on_status(self, status: str) -> None:
        if status == "Model ready" or status.startswith(("Downloading", "Loading")):
            self._on_model_status(status)
            return
        self._cur_state = status
        label_map = {
            "idle": "Ready to listen",
            "arming": "Starting…",
            "recording": "Listening…",
            "processing": "Transcribing…",
            "transcribing": "Transcribing…",
            "editing": "Cleaning up…",
            "inserting": "Inserting…",
            "no_speech": "No speech heard",
            "error": "Something went wrong",
        }
        rail_map = {
            "idle": "Ready",
            "arming": "Starting",
            "recording": "Listening",
            "processing": "Transcribing",
            "transcribing": "Transcribing",
            "editing": "Cleaning up",
            "inserting": "Inserting",
            "no_speech": "Quiet",
            "error": "Error",
        }
        self._dictate_status.setText(label_map.get(status, str(status)))
        self._rail_state.setText(rail_map.get(status, str(status)))
        if status == "arming":
            self._dictate_sub.setText("Opening the microphone…")
        elif status == "recording":
            self._dictate_sub.setText("Speak naturally — release to insert, or press Esc to cancel.")
        elif status in _WORK_SUBS:
            self._dictate_sub.setText(_WORK_SUBS[status])
        elif status == "idle":
            self._dictate_sub.setText(_DEFAULT_DICTATE_SUB)
        self._refresh_status_dot()

        recording = status == "recording"
        working = status in ("processing", "transcribing", "editing", "inserting", "arming")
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
        lat_txt = f" · {latency:.0f}ms" if latency is not None else ""
        self._final_meta_badge.setText(f"{method} · {style_id}{lat_txt}")

        if inserted:
            self._dictate_status.setText("Inserted")
            self._dictate_sub.setText(f"{len(final.split())} words · {style_id} style")
            if self._flow_bar is not None:
                self._flow_bar.flash_done()
        else:
            from ...core.errors import lookup
            code = payload.get("error") or self._pending_insert_error
            if auto_copied:
                msg = "Copied to clipboard"
                self._dictate_sub.setText("No external text box focused — press Ctrl+V wherever you want it.")
            else:
                msg = lookup(code).user_message if code else "Ready in MOZHI."
                self._dictate_sub.setText("Click inside your target app and use Insert or Copy.")
            self._dictate_status.setText(msg)
            if self._tray is not None and not auto_copied:
                try:
                    self._tray.show_message("MOZHI", msg, 5000)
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
        self._dictate_status.setText("Couldn't finish")
        self._dictate_sub.setText(str(message))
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
        self._dictate_status.setText("No speech heard")
        self._dictate_sub.setText("Try speaking closer to your mic or check Settings → Microphone.")
        if self._flow_bar is not None:
            self._flow_bar.set_state("no_speech")

    # ------------------------------------------------------------------ dictate actions
    def _copy_final(self) -> None:
        txt = self._dictate_final.toPlainText().strip()
        if txt:
            self.app.clipboard().setText(txt)
            self._dictate_status.setText("Copied")

    def _reinsert_final(self) -> None:
        txt = self._dictate_final.toPlainText().strip()
        if not txt:
            return
        if self.orchestrator is not None:
            ok, err = self.orchestrator.inserter.insert(txt)
            if ok:
                self._dictate_status.setText("Inserted")
            else:
                self.app.clipboard().setText(txt)
                self._dictate_status.setText(f"Copied ({err})")
        else:
            self.app.clipboard().setText(txt)
            self._dictate_status.setText("Copied")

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
        lat_part = f" · {st['avg_latency_ms']}ms avg" if st["avg_latency_ms"] else ""
        self._telemetry_line.setText(
            f"{st['count']} dictations · {st['total_words']} words{lat_part} · {model_id} · {backend}"
        )
        short_be = "CUDA" if "CUDA" in backend else "CPU"
        self._rail_model.setText(f"{model_id} · {short_be}")
        if hasattr(self, "_models_backend_badge"):
            self._models_backend_badge.setText(backend)

    def _refresh_history(self) -> None:
        query = self._history_search.text().strip() if hasattr(self, "_history_search") else ""
        try:
            rows = self._with_conn(lambda c: DictationRepository(c).search(query, limit=250))
        except Exception:
            rows = []
        self._history_records = rows
        self._history_table.setRowCount(len(rows))
        for i, r in enumerate(rows):
            words = len((r.final_text or "").split())
            time_item = QTableWidgetItem(_format_history_time(r.created_at))
            time_item.setToolTip(r.created_at)
            self._history_table.setItem(i, 0, time_item)
            self._history_table.setItem(i, 1, QTableWidgetItem(_format_history_method(r.method)))
            self._history_table.setItem(i, 2, QTableWidgetItem(str(words)))
            self._history_table.setItem(i, 3, QTableWidgetItem(f"{r.latency_ms}ms" if r.latency_ms is not None else "—"))
            self._history_table.setItem(i, 4, QTableWidgetItem(f"{r.audio_s:.1f}s" if r.audio_s else "—"))
            self._history_table.setItem(i, 5, QTableWidgetItem(r.final_text.replace("\n", " ")))
        self._on_history_selected()
        if rows:
            empty_msg = ""
        elif query:
            empty_msg = f'No dictations match "{query}".\nTry a different search term.'
        else:
            empty_msg = (
                "No dictations yet.\nHold your shortcut and speak — your local history will appear here."
            )
        self._set_empty_state(
            self._history_table, self._history_empty, empty_msg, not rows
        )
        self._btn_clear_history.setEnabled(bool(rows))

    def _selected_history_record(self):
        row = self._history_table.currentRow()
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
            self, "Clear history",
            "Delete all stored dictation history? This cannot be undone.",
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
            self._tray.show_message("MOZHI", "Running quietly in the tray. Right-click to quit.", 2500)


__all__ = ["HubWindow"]
