"""Minimalist vector icons drawn with QPainter for MOZHI's navigation rail."""

from __future__ import annotations

from PySide6.QtCore import Qt, QPointF, QRectF
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap


def _render_icon(name: str, color: str, size: int = 18) -> QIcon:
    scale = 2  # HiDPI crispness
    px = size * scale
    pix = QPixmap(px, px)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    pen = QPen(QColor(color), 1.65 * scale, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    u = px / 18.0

    if name == "dictate":
        # Minimal capsule mic
        p.drawRoundedRect(QRectF(6.5 * u, 2.5 * u, 5 * u, 8 * u), 2.5 * u, 2.5 * u)
        p.drawArc(QRectF(4.0 * u, 6.0 * u, 10 * u, 7.5 * u), 180 * 16, 180 * 16)
        p.drawLine(QPointF(9 * u, 13.5 * u), QPointF(9 * u, 15.8 * u))
        p.drawLine(QPointF(6.5 * u, 15.8 * u), QPointF(11.5 * u, 15.8 * u))
    elif name == "history":
        # Clock icon
        p.drawEllipse(QRectF(2.5 * u, 2.5 * u, 13 * u, 13 * u))
        p.drawLine(QPointF(9 * u, 5.5 * u), QPointF(9 * u, 9.2 * u))
        p.drawLine(QPointF(9 * u, 9.2 * u), QPointF(11.8 * u, 10.8 * u))
    elif name == "dictionary":
        # Clean bookmark / book
        p.drawRoundedRect(QRectF(3.5 * u, 2.5 * u, 11 * u, 13 * u), 1.8 * u, 1.8 * u)
        p.drawLine(QPointF(6.5 * u, 6.2 * u), QPointF(11.5 * u, 6.2 * u))
        p.drawLine(QPointF(6.5 * u, 9.2 * u), QPointF(11.5 * u, 9.2 * u))
        p.drawLine(QPointF(6.5 * u, 12.2 * u), QPointF(9.5 * u, 12.2 * u))
    elif name == "models":
        # Stacked layers
        p.drawPolygon([
            QPointF(9 * u, 3 * u), QPointF(15 * u, 6.2 * u),
            QPointF(9 * u, 9.4 * u), QPointF(3 * u, 6.2 * u),
        ])
        p.drawPolyline([QPointF(3 * u, 9.5 * u), QPointF(9 * u, 12.7 * u), QPointF(15 * u, 9.5 * u)])
        p.drawPolyline([QPointF(3 * u, 12.8 * u), QPointF(9 * u, 16.0 * u), QPointF(15 * u, 12.8 * u)])
    elif name == "customize":
        # Palette / spark sliders
        p.drawEllipse(QRectF(2.5 * u, 2.5 * u, 13 * u, 13 * u))
        p.setBrush(QColor(color))
        p.setPen(Qt.NoPen)
        for cx, cy in ((6.8, 6.8), (11.2, 6.8), (6.8, 11.2)):
            p.drawEllipse(QPointF(cx * u, cy * u), 1.25 * u, 1.25 * u)
        p.drawEllipse(QPointF(11.4 * u, 11.4 * u), 1.55 * u, 1.55 * u)
    elif name == "settings":
        # Clean horizontal sliders
        for y, knob_x in ((5.0, 11.5), (9.0, 6.5), (13.0, 12.5)):
            p.drawLine(QPointF(3 * u, y * u), QPointF(15 * u, y * u))
            p.setBrush(QColor(color))
            p.drawEllipse(QPointF(knob_x * u, y * u), 1.5 * u, 1.5 * u)
            p.setBrush(Qt.NoBrush)
    elif name == "about":
        p.drawEllipse(QRectF(2.5 * u, 2.5 * u, 13 * u, 13 * u))
        p.drawLine(QPointF(9 * u, 8.2 * u), QPointF(9 * u, 12.4 * u))
        p.setBrush(QColor(color))
        p.setPen(Qt.NoPen)
        p.drawEllipse(QPointF(9 * u, 5.7 * u), 1.0 * u, 1.0 * u)

    p.end()
    pix.setDevicePixelRatio(scale)
    return QIcon(pix)


def make_nav_icon(name: str, color: str, size: int = 18) -> QIcon:
    return _render_icon(name, color, size=size)


__all__ = ["make_nav_icon"]
