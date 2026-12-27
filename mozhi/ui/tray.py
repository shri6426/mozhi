"""System tray icon with menu: open hub, writing style picker, settings, models, quit."""

from __future__ import annotations

from PySide6.QtCore import QObject, Signal, Qt, QRectF
from PySide6.QtGui import QAction, QActionGroup, QIcon, QPixmap, QPainter, QColor
from PySide6.QtWidgets import QSystemTrayIcon, QMenu

from ..editing.style import STYLES, get_style
from .theme import ACCENT, DANGER, FONT_FAMILY


def _bar_pixmap(size: int, color: str, *, recording: bool = False, danger_color: str = DANGER) -> QPixmap:
    """Tray icon matching the Hub BrandMark (three waveform bars)."""
    pix = QPixmap(size, size)
    pix.fill(QColor(0, 0, 0, 0))
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(danger_color if recording else color))
    p.drawRoundedRect(QRectF(2, 2, size - 4, size - 4), size * 0.28, size * 0.28)

    p.setBrush(QColor("#ffffff"))
    if recording:
        # Clean stop-dot instead of a font glyph (scales predictably at 16/20/32px).
        diameter = size * 0.36
        p.drawEllipse(
            QRectF((size - diameter) / 2.0, (size - diameter) / 2.0, diameter, diameter)
        )
    else:
        bar_w = max(2.4, size * 0.11)
        gap = max(2.0, size * 0.10)
        total = 3 * bar_w + 2 * gap
        sx = (size - total) / 2.0
        for i, frac in enumerate((0.46, 0.28, 0.46)):
            bh = size * frac
            p.drawRoundedRect(
                QRectF(sx + i * (bar_w + gap), (size - bh) / 2.0, bar_w, bh),
                bar_w / 2.0,
                bar_w / 2.0,
            )
    p.end()
    return pix


def _make_pixmap(mode: str = "idle", size: int = 32, color: str = ACCENT) -> QPixmap:
    """Backwards-compatible helper: ``mode='recording'`` shows the recording badge."""
    return _bar_pixmap(size, color, recording=mode == "recording")


def _menu_icon(color: str, size: int = 16) -> QIcon:
    return QIcon(_bar_pixmap(size, color))


class TrayIcon(QObject):
    open_hub = Signal()
    open_settings = Signal()
    open_models = Signal()
    toggle_recording = Signal()
    style_selected = Signal(str)
    quit_app = Signal()

    def __init__(
        self,
        app,
        parent=None,
        initial_style: str = "natural",
        accent_color: str = ACCENT,
        shortcut_label: str = "Win+Shift",
    ) -> None:
        super().__init__(parent)
        self._style_id = initial_style
        self._accent_color = accent_color
        self._shortcut_label = shortcut_label
        self._recording = False
        self._tray = QSystemTrayIcon(_bar_pixmap(32, accent_color), parent)
        self._tray.setToolTip(f"MOZHI — {get_style(initial_style).label} ({shortcut_label})")

        self._menu = QMenu(parent)
        # Frameless + translucent lets the rounded QSS popup render cleanly on Windows.
        self._menu.setWindowFlags(self._menu.windowFlags() | Qt.FramelessWindowHint)
        self._menu.setAttribute(Qt.WA_TranslucentBackground, True)

        self._act_hub = QAction("Open MOZHI Hub", self._menu)
        self._act_hub.triggered.connect(self.open_hub.emit)
        self._menu.addAction(self._act_hub)

        self._act_record = QAction(f"Start listening ({shortcut_label})", self._menu)
        self._act_record.triggered.connect(self.toggle_recording.emit)
        self._menu.addAction(self._act_record)

        self._menu.addSeparator()

        self._style_menu = self._menu.addMenu("Writing style")
        self._style_menu.setFont(self._style_menu.font())
        self._style_menu.setStyleSheet(f"font-family: '{FONT_FAMILY}';")
        self._style_group = QActionGroup(self._style_menu)
        self._style_group.setExclusive(True)
        self._style_actions: dict[str, QAction] = {}
        for spec in STYLES:
            act = QAction(spec.label, self._style_menu)
            act.setCheckable(True)
            act.setChecked(spec.id == initial_style)
            act.setToolTip(spec.description)
            act.triggered.connect(lambda checked, sid=spec.id: self.style_selected.emit(sid))
            self._style_group.addAction(act)
            self._style_menu.addAction(act)
            self._style_actions[spec.id] = act

        self._menu.addSeparator()

        self._act_settings = QAction("Settings…", self._menu)
        self._act_settings.triggered.connect(self.open_settings.emit)
        self._menu.addAction(self._act_settings)

        self._act_models = QAction("Models…", self._menu)
        self._act_models.triggered.connect(self.open_models.emit)
        self._menu.addAction(self._act_models)

        self._menu.addSeparator()

        self._act_quit = QAction("Quit MOZHI", self._menu)
        self._act_quit.triggered.connect(self.quit_app.emit)
        self._menu.addAction(self._act_quit)

        self._tray.setContextMenu(self._menu)
        self._tray.activated.connect(self._on_activated)
        self._tray.show()

    def _refresh_icon(self) -> None:
        self._tray.setIcon(QIcon(_bar_pixmap(32, self._accent_color, recording=self._recording)))
        self._act_hub.setIcon(_menu_icon(self._accent_color))

    def _on_activated(self, reason) -> None:
        from PySide6.QtWidgets import QSystemTrayIcon as STI
        if reason == STI.Trigger:
            self.open_hub.emit()

    def set_accent(self, color: str) -> None:
        self._accent_color = color
        self._refresh_icon()

    def set_shortcut_label(self, label: str) -> None:
        self._shortcut_label = label
        self._act_record.setText(
            "Stop listening" if self._recording else f"Start listening ({label})"
        )
        self._tray.setToolTip(f"MOZHI — {get_style(self._style_id).label} ({label})")

    def set_style_mode(self, style_id: str) -> None:
        self._style_id = style_id
        act = self._style_actions.get(style_id)
        if act is not None:
            act.setChecked(True)
        self._tray.setToolTip(f"MOZHI — {get_style(style_id).label} ({self._shortcut_label})")

    def show_message(self, title: str, text: str, msecs: int = 3000) -> None:
        self._tray.showMessage(
            title, text, QIcon(_bar_pixmap(32, self._accent_color)), msecs
        )

    def set_recording(self, recording: bool) -> None:
        self._recording = bool(recording)
        self._refresh_icon()
        self._act_record.setText(
            "Stop listening" if recording else f"Start listening ({self._shortcut_label})"
        )
        if recording:
            self._tray.setToolTip(f"MOZHI — Listening ({get_style(self._style_id).label})")
        else:
            self._tray.setToolTip(f"MOZHI — {get_style(self._style_id).label} ({self._shortcut_label})")

    def hide(self) -> None:
        self._tray.hide()
