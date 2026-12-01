"""Small stroked icons drawn with QPainter, so buttons don't rely on Unicode glyphs."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap

from .theme import MUTED, TEXT

_SIZE = 18


def _path(name: str) -> QPainterPath:
    p = QPainterPath()
    if name in ("prev", "next", "first", "last"):
        # chevron(s) pointing left, mirrored for next/last
        def chev(x: float) -> None:
            p.moveTo(x + 4, 4)
            p.lineTo(x, 9)
            p.lineTo(x + 4, 14)
        if name in ("prev", "next"):
            chev(7)
        else:
            chev(8)
            p.moveTo(4.5, 4)
            p.lineTo(4.5, 14)
    elif name in ("key_prev", "key_next"):
        # chevron + small diamond: "jump to marked moment"
        p.moveTo(7, 4)
        p.lineTo(3, 9)
        p.lineTo(7, 14)
        p.moveTo(13, 5.5)
        p.lineTo(16.5, 9)
        p.lineTo(13, 12.5)
        p.lineTo(9.5, 9)
        p.closeSubpath()
    elif name == "flip":
        p.moveTo(6, 15)
        p.lineTo(6, 3)
        p.moveTo(3, 6)
        p.lineTo(6, 3)
        p.lineTo(9, 6)
        p.moveTo(12, 3)
        p.lineTo(12, 15)
        p.moveTo(9, 12)
        p.lineTo(12, 15)
        p.lineTo(15, 12)
    elif name == "engine":
        # a small spark: the engine suggests a move
        p.moveTo(9, 2.5)
        p.lineTo(9, 6.5)
        p.moveTo(9, 11.5)
        p.lineTo(9, 15.5)
        p.moveTo(2.5, 9)
        p.lineTo(6.5, 9)
        p.moveTo(11.5, 9)
        p.lineTo(15.5, 9)
        p.addEllipse(QPointF(9, 9), 1.6, 1.6)
    elif name == "back":
        p.moveTo(7, 4)
        p.lineTo(3, 8)
        p.lineTo(7, 12)
        p.moveTo(3, 8)
        p.lineTo(11, 8)
        p.cubicTo(14, 8, 15, 10, 15, 12)
        p.lineTo(15, 14)
    elif name == "list":
        for y in (5, 9, 13):
            p.moveTo(3, y)
            p.lineTo(4, y)
            p.moveTo(7, y)
            p.lineTo(15, y)
    return p


def _mirrored(name: str) -> bool:
    return name in ("next", "last", "key_next")


def icon(name: str) -> QIcon:
    ic = QIcon()
    for mode, color in ((QIcon.Normal, TEXT), (QIcon.Disabled, MUTED), (QIcon.Active, "#ffffff")):
        for scale in (1, 2):
            pm = QPixmap(_SIZE * scale, _SIZE * scale)
            pm.setDevicePixelRatio(scale)
            pm.fill(Qt.transparent)
            qp = QPainter(pm)
            qp.setRenderHint(QPainter.Antialiasing)
            if _mirrored(name):
                qp.translate(_SIZE, 0)
                qp.scale(-1, 1)
            c = QColor(color)
            if mode == QIcon.Disabled:
                c.setAlphaF(0.45)
            qp.setPen(QPen(c, 1.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            qp.drawPath(_path(name))
            qp.end()
            ic.addPixmap(pm, mode)
    return ic


def side_chip(white: bool, size: int = 12) -> QPixmap:
    """Filled disc marking which side a player had (a disc, so it can't be mistaken for a checkbox)."""
    scale = 2
    pm = QPixmap(size * scale, size * scale)
    pm.setDevicePixelRatio(scale)
    pm.fill(Qt.transparent)
    qp = QPainter(pm)
    qp.setRenderHint(QPainter.Antialiasing)
    qp.setPen(QPen(QColor("#8a8580"), 1))
    qp.setBrush(QColor("#f0eee9" if white else "#1b1a18"))
    qp.drawEllipse(QRectF(0.5, 0.5, size - 1, size - 1))
    qp.end()
    return pm


def avatar(initials: str, color: str, size: int = 22) -> QPixmap:
    """Round persona monogram."""
    scale = 2
    pm = QPixmap(size * scale, size * scale)
    pm.setDevicePixelRatio(scale)
    pm.fill(Qt.transparent)
    qp = QPainter(pm)
    qp.setRenderHint(QPainter.Antialiasing)
    qp.setPen(Qt.NoPen)
    qp.setBrush(QColor(color))
    qp.drawEllipse(QRectF(0, 0, size, size))
    f = qp.font()
    f.setPixelSize(int(size * 0.42))
    f.setBold(True)
    qp.setFont(f)
    qp.setPen(QColor("#1b1a18"))
    qp.drawText(QRectF(0, 0, size, size), Qt.AlignCenter, initials)
    qp.end()
    return pm
