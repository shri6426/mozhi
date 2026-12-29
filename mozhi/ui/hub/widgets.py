"""Custom-painted widgets shared by the Hub and onboarding."""

from __future__ import annotations

import math
from collections import deque

from PySide6.QtCore import QEvent, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QCheckBox, QHBoxLayout, QLabel, QPushButton, QStyle, QStyledItemDelegate, QWidget,
)

from ..flow_bar import paint_flow_bar, dimensions_for
from ..theme import (
    ActiveTheme, DEFAULT_ACCENT_ID, DEFAULT_THEME_ID, THEMES, resolve_theme, ui_font, words_font,
)

WORKING_STATES = ("arming", "processing", "transcribing", "editing", "inserting")


def make_keycaps(keys: tuple[str, ...]) -> QWidget:
    wrap = QWidget()
    row = QHBoxLayout(wrap)
    row.setSpacing(5)
    row.setContentsMargins(0, 0, 0, 0)
    for k in keys:
        cap = QLabel(k)
        cap.setObjectName("Keycap")
        row.addWidget(cap)
    return wrap


class BrandMark(QWidget):
    """The MOZHI emblem: three voice bars on an accent tile."""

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
        p.drawRoundedRect(QRectF(0, 0, w, h), w * 0.24, w * 0.24)
        p.setBrush(QColor("#ffffff"))
        bw = max(2.4, w * 0.11)
        gap = max(2.2, w * 0.10)
        sx = (w - (3 * bw + 2 * gap)) / 2.0
        for i, frac in enumerate((0.46, 0.28, 0.46)):
            bh = h * frac
            p.drawRoundedRect(QRectF(sx + i * (bw + gap), (h - bh) / 2.0, bw, bh), bw / 2, bw / 2)
        p.end()


class VoiceLine(QWidget):
    """The page's rule is your voice: flat at rest, a live waveform while you talk."""

    clicked = Signal()
    _STEP = 5.0

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFixedHeight(92)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("Click to start listening. Click again to stop.")
        self.setAccessibleName("Start or stop listening")
        self.setFocusPolicy(Qt.TabFocus)
        self._state = "idle"
        self._phase = 0.0
        self._levels: deque[float] = deque(maxlen=600)
        self._theme = resolve_theme(DEFAULT_THEME_ID, DEFAULT_ACCENT_ID)

    def set_theme(self, active: ActiveTheme) -> None:
        self._theme = active
        self.update()

    def set_state(self, state: str, level: float = 0.0, phase: float = 0.0) -> None:
        if state != self._state and state == "recording":
            self._levels.clear()
        self._state = state
        self._phase = phase
        if state == "recording":
            self._levels.append(min(1.0, math.sqrt(max(level, 0.0) * 12.0)))
        self.update()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self.clicked.emit()

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key_Space, Qt.Key_Return, Qt.Key_Enter):
            self.clicked.emit()
        else:
            super().keyPressEvent(event)

    def event(self, event) -> bool:
        if event.type() in (QEvent.Enter, QEvent.Leave, QEvent.FocusIn, QEvent.FocusOut):
            self.update()
        return super().event(event)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        t = self._theme.palette
        accent = QColor(self._theme.accent.hex)
        w, mid = float(self.width()), self.height() / 2.0

        if self._state == "recording":
            path = QPainterPath(QPointF(0, mid))
            n = int(w / self._STEP) + 1
            levels = list(self._levels)[-n:]
            offset = n - len(levels)
            reach = mid - 5
            total = len(self._levels)
            prev = QPointF(0, mid)
            for i in range(n):
                k = i - offset
                amp = levels[k] if k >= 0 else 0.0
                # Alternate around the rule; the irregular weight stops it
                # looking like a ruler and keeps each peak where it was drawn.
                absolute = total - len(levels) + k
                weight = 0.62 + 0.38 * math.sin(absolute * 1.7)
                y = mid + (1 if absolute % 2 else -1) * amp * reach * weight
                cur = QPointF(i * self._STEP, y)
                path.quadTo(prev, QPointF((prev.x() + cur.x()) / 2, (prev.y() + cur.y()) / 2))
                prev = cur
            path.lineTo(prev)
            p.setPen(QPen(accent, 2.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.drawPath(path)
        else:
            hot = self.underMouse() or self.hasFocus()
            p.setPen(QPen(QColor(t.muted if hot else t.border_strong), 2.0, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(QPointF(1, mid), QPointF(w - 1, mid))
            if self._state in WORKING_STATES:
                span = w * 0.22
                x = (self._phase * 34.0) % (w + span) - span
                p.setPen(QPen(accent, 2.4, Qt.SolidLine, Qt.RoundCap))
                p.drawLine(QPointF(max(1.0, x), mid), QPointF(min(w - 1, max(1.0, x + span)), mid))
        p.end()


class Switch(QCheckBox):
    """On/off switch. Behaves exactly like the QCheckBox it replaces."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setCursor(Qt.PointingHandCursor)
        self._theme = resolve_theme(DEFAULT_THEME_ID, DEFAULT_ACCENT_ID)

    def set_theme(self, active: ActiveTheme) -> None:
        self._theme = active
        self.update()

    def sizeHint(self) -> QSize:
        return QSize(42, 26)

    minimumSizeHint = sizeHint

    def hitButton(self, pos) -> bool:
        return self.rect().contains(pos)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        t = self._theme.palette
        on = self.isChecked()
        track = QRectF(2, (self.height() - 20) / 2.0, 36, 20)
        if self.hasFocus():
            p.setPen(QPen(QColor(t.ink), 1.4))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(track.adjusted(-1.5, -1.5, 1.5, 1.5), 11.5, 11.5)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(self._theme.accent.hex if on else t.border_strong))
        p.drawRoundedRect(track, 10, 10)
        p.setBrush(QColor(self._theme.on_accent if on else t.surface))
        p.drawEllipse(QPointF(track.right() - 10 if on else track.left() + 10, track.center().y()), 7, 7)
        p.end()


class SwatchDot(QPushButton):
    """Circular accent color swatch."""

    def __init__(self, accent_id: str, hex_color: str, tooltip: str, size: int = 24, parent=None) -> None:
        super().__init__(parent)
        self.accent_id = accent_id
        self._hex = hex_color
        self._size = size
        self.setFixedSize(size + 8, size + 8)
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(tooltip)
        self.setAccessibleName(tooltip)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = QPointF(self.width() / 2.0, self.height() / 2.0)
        if self.isChecked() or self.hasFocus():
            p.setPen(QPen(QColor(self._hex), 2.0))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(c, self._size / 2.0 + 2, self._size / 2.0 + 2)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(self._hex))
        r = self._size / 2.0 - (2 if self.isChecked() else 0)
        p.drawEllipse(c, r, r)
        p.end()


class ThemeTile(QPushButton):
    """A miniature of the Dictate page in one theme."""

    def __init__(self, theme_id: str, parent=None) -> None:
        super().__init__(parent)
        self.theme_id = theme_id
        self._pal = THEMES[theme_id]
        self._accent = "#ff5c35"
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(104)
        self.setMinimumWidth(130)
        self.setToolTip(self._pal.description)
        self.setAccessibleName(f"{self._pal.name} theme")

    def set_accent(self, hex_color: str) -> None:
        self._accent = hex_color
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        t = self._pal
        selected = self.isChecked()
        rect = QRectF(1.5, 1.5, self.width() - 3.0, self.height() - 3.0)
        clip = QPainterPath()
        clip.addRoundedRect(rect, 8, 8)
        p.save()
        p.setClipPath(clip)
        p.fillRect(self.rect(), QColor(t.bg))
        p.fillRect(QRectF(0, 0, 30, self.height()), QColor(t.rail))
        p.restore()
        x0, x1 = 42.0, self.width() - 14.0
        wave = QPainterPath(QPointF(x0, 26))
        steps = max(1, int((x1 - x0) / 4))
        for i in range(1, steps + 1):
            amp = 9 * math.sin(math.pi * i / steps) * (0.6 + 0.4 * math.sin(i * 1.7))
            wave.lineTo(x0 + i * 4, 26 + (amp if i % 2 else -amp))
        p.setPen(QPen(QColor(self._accent), 1.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(Qt.NoBrush)
        p.drawPath(wave)
        p.setPen(QPen(QColor(t.border_strong), 2.4, Qt.SolidLine, Qt.RoundCap))
        for y, frac in ((48, 0.95), (57, 0.6)):
            p.drawLine(QPointF(x0, y), QPointF(x0 + (x1 - x0) * frac, y))
        p.setFont(ui_font(13, QFont.DemiBold))
        p.setPen(QColor(t.ink))
        p.drawText(QRectF(x0, 72, x1 - x0, 22), Qt.AlignVCenter | Qt.AlignLeft, t.name)
        edge = QColor(self._accent) if selected or self.hasFocus() else QColor(t.border_strong)
        p.setPen(QPen(edge, 2.4 if selected else 1.0))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(rect, 8, 8)
        p.end()


class FlowBarPreview(QWidget):
    """The real Flow Bar painting, embedded in Appearance."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFixedHeight(84)
        self._cfg = {
            "state": "recording", "idle_mode": "pill", "size_mode": "small",
            "show_tag": False, "style_id": "natural",
        }
        self._theme = resolve_theme(DEFAULT_THEME_ID, DEFAULT_ACCENT_ID)
        self._phase = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(60)
        self._timer.timeout.connect(self._tick)

    def showEvent(self, event) -> None:
        self._timer.start()
        super().showEvent(event)

    def hideEvent(self, event) -> None:
        self._timer.stop()
        super().hideEvent(event)

    def configure(self, *, theme=None, **changes) -> None:
        if theme is not None:
            self._theme = theme
        self._cfg.update({k: v for k, v in changes.items() if v is not None})
        self.update()

    def _tick(self) -> None:
        if self._cfg["state"] in ("recording", "processing"):
            self._phase += 0.36
            self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        t = self._theme.palette
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(t.rail))
        p.drawRoundedRect(QRectF(self.rect()), 8, 8)
        cfg = self._cfg
        if cfg["state"] == "idle" and cfg["idle_mode"] == "hidden":
            p.setFont(ui_font(13))
            p.setPen(QColor(t.muted))
            p.drawText(self.rect(), Qt.AlignCenter, "Nothing shows until you press your shortcut.")
            p.end()
            return
        w, h = dimensions_for(
            cfg["size_mode"], cfg["state"], idle_mode=cfg["idle_mode"], show_tag=cfg["show_tag"]
        )
        rect = QRectF((self.width() - w) / 2.0, (self.height() - h) / 2.0, w, h)
        bars = [
            0.2 + 0.7 * abs(math.sin(self._phase * 0.7 + i * 1.3) * math.sin(self._phase * 0.23 + i * 0.4))
            for i in range(12)
        ]
        paint_flow_bar(
            p, rect, self._theme, cfg["state"], size_mode=cfg["size_mode"],
            idle_mode=cfg["idle_mode"], bars=bars, phase=self._phase, seconds=7,
            tag_style=cfg["style_id"] if cfg["show_tag"] else None,
        )
        p.end()


class HistoryDelegate(QStyledItemDelegate):
    """Two lines of the dictation in the reading face, with the time beneath."""

    ROW_H = 92

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._theme = resolve_theme(DEFAULT_THEME_ID, DEFAULT_ACCENT_ID)

    def set_theme(self, active: ActiveTheme) -> None:
        self._theme = active

    def sizeHint(self, option, index) -> QSize:
        return QSize(200, self.ROW_H)

    def paint(self, p, option, index) -> None:
        t = self._theme.palette
        r = QRectF(option.rect)
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        if option.state & QStyle.State_Selected:
            p.fillRect(r, QColor(t.surface_alt))
            p.fillRect(QRectF(r.left(), r.top(), 3, r.height()), QColor(self._theme.accent.hex))
        elif option.state & QStyle.State_MouseOver:
            p.fillRect(r, QColor(t.surface))
        p.setPen(QPen(QColor(t.border), 1))
        p.drawLine(r.bottomLeft(), r.bottomRight())

        inner = r.adjusted(16, 12, -14, -10)
        font = words_font(15)
        fm = QFontMetrics(font)
        p.setFont(font)
        p.setPen(QColor(t.ink))
        text = " ".join(str(index.data(Qt.DisplayRole) or "").split())
        first, rest = text, ""
        if fm.horizontalAdvance(text) > inner.width():
            words, line = text.split(" "), ""
            for i, word in enumerate(words):
                trial = f"{line} {word}".strip()
                if fm.horizontalAdvance(trial) > inner.width() and line:
                    first, rest = line, " ".join(words[i:])
                    break
                line = trial
        lh = fm.height() + 2
        for i, line in enumerate((first, rest)):
            p.drawText(
                QRectF(inner.left(), inner.top() + i * lh, inner.width(), lh),
                Qt.AlignLeft | Qt.AlignVCenter, fm.elidedText(line, Qt.ElideRight, int(inner.width())),
            )
        p.setFont(ui_font(12))
        p.setPen(QColor(t.muted))
        p.drawText(inner, Qt.AlignLeft | Qt.AlignBottom, str(index.data(Qt.UserRole) or ""))
        p.restore()


__all__ = [
    "BrandMark", "VoiceLine", "Switch", "SwatchDot", "ThemeTile", "FlowBarPreview",
    "HistoryDelegate", "make_keycaps", "WORKING_STATES",
]
