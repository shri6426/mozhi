"""Floating Flow Bar: the only part of MOZHI most people see while dictating.

At rest it is a sliver, a dot, or hidden. While you hold the shortcut it opens
into a pill showing your actual voice level over the last second and how long
you have been speaking.
"""

from __future__ import annotations

import math
import time
from typing import Callable, Optional

from PySide6.QtCore import Qt, QTimer, QPointF, QRectF, QVariantAnimation, QEasingCurve
from PySide6.QtGui import QColor, QPainter, QFont, QPen, QGuiApplication
from PySide6.QtWidgets import QWidget

from ..editing.style import get_style
from .theme import ActiveTheme, resolve_theme, ui_font, DEFAULT_THEME_ID, DEFAULT_ACCENT_ID


# Size presets: (active_h, listen_w, work_w, done_w, font_px)
SIZE_PRESETS: dict[str, tuple[int, int, int, int, int]] = {
    "tiny": (28, 124, 124, 100, 12),
    "small": (34, 148, 138, 112, 13),
    "medium": (40, 168, 152, 126, 14),
}
_SIZE_PRESETS = SIZE_PRESETS  # backwards-compatible alias
BAR_COUNT = 12
WORK_LABELS = {
    "processing": "Transcribing…",
    "transcribing": "Transcribing…",
    "editing": "Tidying up…",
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
        extra = 24.0 if show_tag else 0.0
        return (float(lw) + extra, float(ah))
    if state in WORK_LABELS:
        return (float(ww), float(ah))
    if state == "done":
        return (float(dw), float(max(26, ah - 2)))
    # no_speech / error
    return (float(dw + 18), float(max(26, ah - 2)))


def paint_flow_bar(
    p: QPainter,
    rect: QRectF,
    theme: ActiveTheme,
    state: str,
    *,
    size_mode: str = "small",
    idle_mode: str = "pill",
    bars: list[float] | None = None,
    phase: float = 0.0,
    seconds: int = 0,
    tag_style: str | None = None,
) -> None:
    """Paint the pill into `rect`. Shared by the real bar and its preview."""
    accent = QColor(theme.accent.hex)
    x0, y0, w, h = rect.x(), rect.y(), rect.width(), rect.height()
    radius = h / 2.0
    # Always dark, whatever the theme: it floats over other people's windows.
    p.setBrush(QColor(20, 23, 36, 215 if state == "idle" else 248))
    p.setPen(QPen(QColor(255, 255, 255, 46), 1.0))
    p.drawRoundedRect(rect, radius, radius)

    if state == "idle":
        d = 6.0 if idle_mode == "dot" else 3.6
        if w >= 18:
            p.setPen(Qt.NoPen)
            p.setBrush(accent)
            p.drawEllipse(QRectF(x0 + (w - d) / 2.0, y0 + (h - d) / 2.0, d, d))
        return
    if w < 80:  # still opening
        return

    px = SIZE_PRESETS.get(size_mode, SIZE_PRESETS["small"])[4]
    ink, soft = QColor("#f4f5fa"), QColor("#b6bbd2")
    ix, right = x0 + 15.0, x0 + w - 15.0

    def text(value: str, color: QColor, align=Qt.AlignLeft, weight=QFont.Medium) -> None:
        p.setFont(ui_font(px, weight))
        p.setPen(color)
        p.drawText(QRectF(ix, y0, max(10.0, right - ix), h), Qt.AlignVCenter | align, value)

    if state in ("recording", "arming"):
        if tag_style:
            right -= 22.0
        max_h = h * 0.58
        p.setPen(Qt.NoPen)
        p.setBrush(accent)
        x = ix
        for level in (bars or [0.0] * BAR_COUNT):
            bh = max(3.0, min(1.0, level) * max_h)
            p.drawRoundedRect(QRectF(x, y0 + (h - bh) / 2.0, 3.0, bh), 1.5, 1.5)
            x += 5.6
        text(f"{seconds // 60}:{seconds % 60:02d}", ink, Qt.AlignRight, QFont.DemiBold)
        if tag_style:
            p.setPen(soft)
            p.drawText(QRectF(right + 6, y0, 18, h), Qt.AlignCenter, get_style(tag_style).short_label[:1])
    elif state in WORK_LABELS:
        p.setPen(Qt.NoPen)
        for i in range(3):
            c = QColor(accent)
            c.setAlpha(int(90 + 160 * (0.5 + 0.5 * math.sin(phase * 2.0 - i * 1.1))))
            p.setBrush(c)
            p.drawEllipse(QRectF(ix, y0 + (h - 5.0) / 2.0, 5.0, 5.0))
            ix += 8.0
        ix += 4.0
        text(WORK_LABELS[state], soft)
    elif state == "done":
        cy = y0 + h / 2.0
        p.setPen(QPen(QColor("#5fd39a"), 2.0, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPolyline([QPointF(ix, cy), QPointF(ix + 3.8, cy + 3.8), QPointF(ix + 10.5, cy - 3.8)])
        ix += 18.0
        text("Inserted", ink)
    else:
        failed = state == "error"
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#ff7a8f") if failed else soft)
        p.drawEllipse(QRectF(ix, y0 + (h - 6.0) / 2.0, 6.0, 6.0))
        ix += 13.0
        text("Not inserted" if failed else "No speech", ink)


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
        self._bars: list[float] = [0.0] * BAR_COUNT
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
            self._bars = [0.0] * BAR_COUNT
            self.setWindowOpacity(0.96)
            self.show()
            self._morph_to(*self._dimensions_for(state), instant=instant)
            self._flash_timer.start(1150)
        else:
            self._anim_timer.stop()
            self._bars = [0.0] * BAR_COUNT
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
            # Real levels, newest on the right, so a dead microphone looks dead.
            level = min(1.0, math.sqrt(max(raw, 0.0) * 12.0))
            self._bars = [*self._bars[1:], level]
        self.update()

    # ------------------------------------------------------------------ paint
    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self._cur_w, self._cur_h
        rect = QRectF((self.width() - w) / 2.0, (self.height() - h) / 2.0, w, h)
        seconds = int(time.monotonic() - self._rec_started_at) if self._state == "recording" else 0
        paint_flow_bar(
            p, rect, self._theme, self._state, size_mode=self._size_mode,
            idle_mode=self._idle_mode, bars=self._bars, phase=self._phase, seconds=seconds,
            tag_style=self._style_id if self._show_style_tag else None,
        )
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


__all__ = ["FlowBar", "paint_flow_bar", "SIZE_PRESETS", "WORK_LABELS", "dimensions_for"]
