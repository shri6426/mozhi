"""Tiny morphing Dynamic-Island Flow Bar.

When idle, stays an ultra-minimal micro-bar (48x9), tiny dot (22x22), or hidden
altogether. The moment you press Win+Shift and speak, it smoothly pops open into
a sleek compact pill displaying a live reactive waveform and "Listening".
"""

from __future__ import annotations

import math
import time
from typing import Callable, Optional

from PySide6.QtCore import Qt, QTimer, QRectF, QVariantAnimation, QEasingCurve
from PySide6.QtGui import QColor, QPainter, QBrush, QFont, QPen, QGuiApplication
from PySide6.QtWidgets import QWidget

from ..editing.style import get_style
from .theme import resolve_theme, FONT_FAMILY, DEFAULT_THEME_ID, DEFAULT_ACCENT_ID


# Size presets: (active_h, listen_w, work_w, done_w, font_pt)
SIZE_PRESETS: dict[str, tuple[int, int, int, int, int]] = {
    "tiny": (28, 114, 112, 94, 9),
    "small": (32, 128, 124, 106, 10),
    "medium": (36, 146, 140, 118, 10),
}
_SIZE_PRESETS = SIZE_PRESETS  # backwards-compatible alias
WORK_LABELS = {
    "processing": "Transcribing…",
    "transcribing": "Transcribing…",
    "editing": "Cleaning up…",
    "inserting": "Inserting…",
}


def dimensions_for(
    size_mode: str,
    state: str,
    *,
    idle_mode: str = "pill",
    show_tag: bool = False,
) -> tuple[float, float]:
    """Return the pill (width, height) for a state, size preset, and style tag."""
    ah, lw, ww, dw, _fp = SIZE_PRESETS.get(size_mode, SIZE_PRESETS["small"])
    if state == "idle":
        if idle_mode == "dot":
            return (20.0, 20.0)
        return (46.0, 8.0)
    if state in ("recording", "arming"):
        extra = 30.0 if show_tag else 0.0
        return (float(lw) + extra, float(ah))
    if state in WORK_LABELS:
        return (float(ww), float(ah))
    if state == "done":
        return (float(dw), float(max(26, ah - 2)))
    # no_speech / error
    return (float(dw + 14), float(max(26, ah - 2)))


class FlowBar(QWidget):
    """Compact morphing capsule that expands smoothly when listening."""

    def __init__(
        self,
        parent=None,
        level_provider: Optional[Callable[[], float]] = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowFlags(
            Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.Tool
            | Qt.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)

        self._level_provider = level_provider
        self._state = "idle"
        self._style_id = "natural"
        self._placement = "bottom"    # bottom | top | cursor | hidden
        self._idle_mode = "pill"      # pill | dot | hidden
        self._size_mode = "small"     # tiny | small | medium
        self._show_style_tag = False
        self._idle_opacity = 0.72
        self._theme = resolve_theme(DEFAULT_THEME_ID, DEFAULT_ACCENT_ID)

        self._cur_w = 48.0
        self._cur_h = 9.0
        self._start_w = 48.0
        self._start_h = 9.0
        self._target_w = 48.0
        self._target_h = 9.0
        self._phase = 0.0
        self._bars: list[float] = [0.22] * 5
        self._rec_started_at = 0.0

        # Anchor window geometry generous enough for largest animated size so
        # QPainter morphs smoothly without OS window resize flicker!
        self._canvas_w = 216
        self._canvas_h = 48
        self.setFixedSize(self._canvas_w, self._canvas_h)

        # Morph animation (interpolates inner pill width & height smoothly)
        self._morph = QVariantAnimation(self)
        self._morph.setDuration(220)
        self._morph.setEasingCurve(QEasingCurve.OutCubic)
        self._morph.valueChanged.connect(self._on_morph_tick)

        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(45)
        self._anim_timer.timeout.connect(self._tick)

        self._flash_timer = QTimer(self)
        self._flash_timer.setSingleShot(True)
        self._flash_timer.timeout.connect(self._return_idle)

    # ------------------------------------------------------------------ config API
    def set_level_provider(self, provider: Optional[Callable[[], float]]) -> None:
        self._level_provider = provider

    def set_theme(self, theme_id: str, accent_id: str) -> None:
        self._theme = resolve_theme(theme_id, accent_id)
        self.update()

    def set_style_mode(self, style_id: str) -> None:
        self._style_id = style_id or "natural"
        self.update()

    def set_placement(self, placement: str) -> None:
        self._placement = placement if placement in ("bottom", "top", "cursor", "hidden") else "bottom"
        if self._placement == "hidden":
            self.hide()
        elif self._state == "idle" and self._idle_mode == "hidden":
            self.hide()
        else:
            self.reposition()
            self.show()

    def set_idle_mode(self, mode: str) -> None:
        self._idle_mode = mode if mode in ("pill", "dot", "hidden") else "pill"
        if self._state == "idle":
            if self._idle_mode == "hidden" or self._placement == "hidden":
                self.hide()
            else:
                self._morph_to(*self._dimensions_for("idle"))
                self.reposition()
                self.show()
        self.update()

    def set_size_mode(self, size: str) -> None:
        self._size_mode = size if size in _SIZE_PRESETS else "small"
        tw, th = self._dimensions_for(self._state)
        self._morph_to(tw, th, instant=True)
        self.update()

    def set_show_style_tag(self, show: bool) -> None:
        self._show_style_tag = bool(show)
        self.update()

    def set_idle_opacity(self, opacity: float) -> None:
        self._idle_opacity = max(0.25, min(1.0, float(opacity)))
        if self._state == "idle":
            self.setWindowOpacity(self._idle_opacity)

    # ------------------------------------------------------------------ sizing
    def _dimensions_for(self, state: str) -> tuple[float, float]:
        return dimensions_for(
            self._size_mode,
            state,
            idle_mode=self._idle_mode,
            show_tag=self._show_style_tag,
        )

    def _morph_to(self, tw: float, th: float, instant: bool = False) -> None:
        self._morph.stop()
        if instant:
            self._cur_w = self._target_w = tw
            self._cur_h = self._target_h = th
            self.update()
            return
        self._start_w = self._cur_w
        self._start_h = self._cur_h
        self._target_w = tw
        self._target_h = th
        self._morph.setStartValue(0.0)
        self._morph.setEndValue(1.0)
        self._morph.start()

    def _on_morph_tick(self, value) -> None:
        t = float(value)
        self._cur_w = self._start_w + (self._target_w - self._start_w) * t
        self._cur_h = self._start_h + (self._target_h - self._start_h) * t
        self.update()

    # ------------------------------------------------------------------ state machine
    def set_state(self, state: str, *, instant: bool = False) -> None:
        self._state = state
        if self._placement == "hidden":
            self.hide()
            return

        if state in ("recording", "arming"):
            if state == "recording":
                self._rec_started_at = time.monotonic()
            self._flash_timer.stop()
            if not self._anim_timer.isActive():
                self._anim_timer.start()
            self.reposition()
            self.setWindowOpacity(0.98)
            self.show()
            self.raise_()
            self._morph_to(*self._dimensions_for(state), instant=instant)
        elif state in ("processing", "transcribing", "editing", "inserting"):
            self._flash_timer.stop()
            if not self._anim_timer.isActive():
                self._anim_timer.start()
            self.setWindowOpacity(0.96)
            self.show()
            self._morph_to(*self._dimensions_for(state), instant=instant)
        elif state in ("done", "no_speech", "error"):
            self._anim_timer.stop()
            self._bars = [0.22] * 5
            self.setWindowOpacity(0.96)
            self.show()
            self._morph_to(*self._dimensions_for(state), instant=instant)
            self._flash_timer.start(1150)
        else:
            self._anim_timer.stop()
            self._bars = [0.22] * 5
            if self._idle_mode == "hidden":
                self._morph_to(12.0, 4.0, instant=instant)
                if instant:
                    self.hide()
                else:
                    QTimer.singleShot(210, self._maybe_hide_idle)
            else:
                self.setWindowOpacity(self._idle_opacity)
                self._morph_to(*self._dimensions_for("idle"), instant=instant)
                self.show()

    def _maybe_hide_idle(self) -> None:
        if self._state == "idle" and self._idle_mode == "hidden":
            self.hide()

    def flash_done(self) -> None:
        self.set_state("done")

    def _return_idle(self) -> None:
        if self._state in ("done", "no_speech", "error"):
            self.set_state("idle")

    def _tick(self) -> None:
        self._phase += 0.36
        if self._state == "recording":
            raw = 0.0
            if self._level_provider is not None:
                try:
                    raw = float(self._level_provider() or 0.0)
                except Exception:
                    raw = 0.0
            boosted = min(1.0, math.sqrt(max(raw, 0.0) * 16.0))
            for i in range(len(self._bars)):
                # Center bars slightly taller for balanced Dynamic-Island waveform
                shape = 1.0 - abs(i - 2) * 0.18
                wave = 0.55 + 0.45 * math.sin(self._phase * 1.45 + i * 0.95)
                target = max(0.20, min(1.0, boosted * wave * shape + 0.12))
                self._bars[i] = self._bars[i] * 0.45 + target * 0.55
        else:
            for i in range(len(self._bars)):
                self._bars[i] = 0.25 + 0.55 * (0.5 + 0.5 * math.sin(self._phase * 1.6 - i * 0.7))
        self.update()

    # ------------------------------------------------------------------ paint
    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)

        t = self._theme.palette
        accent = QColor(self._theme.accent.hex)
        w, h = self._cur_w, self._cur_h
        x0 = (self.width() - w) / 2.0
        y0 = (self.height() - h) / 2.0
        rect = QRectF(x0, y0, w, h)
        radius = h / 2.0

        # Subtle outer glow when actively listening
        if self._state == "recording":
            glow = QColor(accent)
            glow.setAlpha(55)
            p.setPen(Qt.NoPen)
            p.setBrush(glow)
            p.drawRoundedRect(rect.adjusted(-3, -3, 3, 3), radius + 3, radius + 3)

        # Matte frosted capsule fill
        if self._state == "idle":
            if t.is_dark:
                fill = QColor(24, 24, 28, 210)
                border = QColor(255, 255, 255, 58)
            else:
                fill = QColor(32, 30, 28, 195)
                border = QColor(255, 255, 255, 45)
        else:
            fill = QColor(12, 12, 15, 246) if t.is_dark else QColor(22, 21, 19, 245)
            if self._state == "recording":
                border = QColor(accent)
                border.setAlpha(210)
            elif self._state == "done":
                border = QColor(t.success)
                border.setAlpha(210)
            elif self._state == "error":
                border = QColor(t.danger)
                border.setAlpha(210)
            else:
                border = QColor(255, 255, 255, 42)

        p.setBrush(QBrush(fill))
        p.setPen(QPen(border, 1.15))
        p.drawRoundedRect(rect, radius, radius)

        # IDLE MICRO-BAR or TINY DOT — clean, silent, whisper-small
        if self._state == "idle":
            if self._idle_mode == "dot":
                dot = QColor(accent)
                dot.setAlpha(210)
                p.setPen(Qt.NoPen)
                p.setBrush(dot)
                p.drawEllipse(QRectF(x0 + (w - 6) / 2.0, y0 + (h - 6) / 2.0, 6, 6))
            elif w >= 24:
                # Minimal centered indicator dot inside the tiny idle pill
                dot = QColor(accent)
                dot.setAlpha(185)
                p.setPen(Qt.NoPen)
                p.setBrush(dot)
                p.drawEllipse(QRectF(x0 + (w - 3.6) / 2.0, y0 + (h - 3.6) / 2.0, 3.6, 3.6))
            p.end()
            return

        # Only draw inner label once expanded wide enough (smooth morph!)
        if w < 72:
            p.end()
            return

        _ah, _lw, _ww, _dw, font_pt = _SIZE_PRESETS.get(self._size_mode, _SIZE_PRESETS["small"])
        ink_col = QColor("#f6f5f2")
        muted_col = QColor("#a1a1aa")

        ix = x0 + 13.0
        if self._state in ("recording", "arming"):
            # Reactive 5-bar waveform
            bar_w = 2.6
            gap = 2.4
            max_bh = max(8.0, h * 0.56)
            p.setPen(Qt.NoPen)
            p.setBrush(accent)
            for lvl in self._bars:
                bh = max(3.5, lvl * max_bh)
                p.drawRoundedRect(QRectF(ix, y0 + (h - bh) / 2.0, bar_w, bh), 1.3, 1.3)
                ix += bar_w + gap
            ix += 6.0

            label = "Listening" if self._state == "recording" else "Starting…"
            font = QFont(FONT_FAMILY, font_pt)
            font.setWeight(QFont.DemiBold)
            p.setFont(font)
            p.setPen(ink_col)
            avail = (x0 + w - 12.0) - ix - (28.0 if self._show_style_tag else 0.0)
            p.drawText(QRectF(ix, y0, max(20.0, avail), h), Qt.AlignVCenter | Qt.AlignLeft, label)

            if self._show_style_tag:
                tag = get_style(self._style_id).short_label[:1]
                p.setPen(QPen(QColor(accent.red(), accent.green(), accent.blue(), 140), 1.0))
                p.setBrush(QColor(accent.red(), accent.green(), accent.blue(), 38))
                tb = QRectF(x0 + w - 26.0, y0 + (h - 17.0) / 2.0, 17.0, 17.0)
                p.drawRoundedRect(tb, 5.0, 5.0)
                tf = QFont(FONT_FAMILY, 8, QFont.Bold)
                p.setFont(tf)
                p.setPen(accent)
                p.drawText(tb, Qt.AlignCenter, tag)

        elif self._state in ("processing", "transcribing", "editing", "inserting"):
            # Subtle 3-dot pulse
            p.setPen(Qt.NoPen)
            for i in range(3):
                alpha = int(110 + 135 * (0.5 + 0.5 * math.sin(self._phase * 2.0 - i * 1.1)))
                c = QColor(accent)
                c.setAlpha(alpha)
                p.setBrush(c)
                p.drawEllipse(QRectF(ix, y0 + (h - 5.0) / 2.0, 5.0, 5.0))
                ix += 8.0
            ix += 5.0
            label = WORK_LABELS.get(self._state, "Thinking…")
            font = QFont(FONT_FAMILY, font_pt)
            font.setWeight(QFont.Medium)
            p.setFont(font)
            p.setPen(muted_col)
            p.drawText(QRectF(ix, y0, x0 + w - ix - 10.0, h), Qt.AlignVCenter | Qt.AlignLeft, label)

        elif self._state == "done":
            # Crisp checkmark
            pen = QPen(QColor(t.success), 2.0, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
            p.setPen(pen)
            cy = y0 + h / 2.0
            p.drawLine(ix, cy, ix + 3.5, cy + 3.5)
            p.drawLine(ix + 3.5, cy + 3.5, ix + 9.5, cy - 3.5)
            ix += 15.0
            font = QFont(FONT_FAMILY, font_pt)
            font.setWeight(QFont.DemiBold)
            p.setFont(font)
            p.setPen(ink_col)
            p.drawText(QRectF(ix, y0, x0 + w - ix - 10.0, h), Qt.AlignVCenter | Qt.AlignLeft, "Inserted")

        else:
            col = QColor(t.danger) if self._state == "error" else muted_col
            p.setPen(Qt.NoPen)
            p.setBrush(col)
            p.drawEllipse(QRectF(ix, y0 + (h - 6.0) / 2.0, 6.0, 6.0))
            ix += 12.0
            label = "No speech" if self._state == "no_speech" else "Error"
            font = QFont(FONT_FAMILY, font_pt)
            font.setWeight(QFont.Medium)
            p.setFont(font)
            p.setPen(ink_col)
            p.drawText(QRectF(ix, y0, x0 + w - ix - 10.0, h), Qt.AlignVCenter | Qt.AlignLeft, label)

        p.end()

    # ------------------------------------------------------------------ positioning
    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.reposition()

    def reposition(self) -> None:
        if self._placement == "cursor":
            from PySide6.QtGui import QCursor
            self.position_near_cursor(QCursor.pos())
            return
        from PySide6.QtGui import QCursor
        pos = QCursor.pos()
        screen = QGuiApplication.screenAt(pos) or QGuiApplication.primaryScreen()
        if screen is not None:
            geo = screen.availableGeometry()
            x = geo.x() + (geo.width() - self.width()) // 2
            if self._placement == "top":
                y = geo.y() + 8
            else:
                y = geo.bottom() - self.height() - 6
            self.move(x, y)

    def position_near_cursor(self, global_pos) -> None:
        from PySide6.QtGui import QCursor
        pos = global_pos if global_pos is not None else QCursor.pos()
        x = pos.x() - self.width() // 2
        y = pos.y() + 14
        screen = QGuiApplication.screenAt(pos) or QGuiApplication.primaryScreen()
        if screen is not None:
            geo = screen.availableGeometry()
            x = max(geo.left(), min(x, geo.right() - self.width()))
            if y + self.height() > geo.bottom():
                y = pos.y() - self.height() - 10
        self.move(x, y)


__all__ = ["FlowBar", "SIZE_PRESETS", "WORK_LABELS", "dimensions_for"]
