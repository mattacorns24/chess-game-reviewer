"""Vertical evaluation bar: who's winning, plus how deep Stockfish has searched."""
from __future__ import annotations

import chess
from PySide6.QtCore import QEasingCurve, QRectF, QSize, Qt, QVariantAnimation
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import QLabel, QSizePolicy, QVBoxLayout, QWidget

from ..engine.classify import MATE_CP, win_percent
from ..engine.service import QuickEval
from .theme import MUTED, TEXT

LIGHT = "#f0eee9"
DARK = "#1f1e1c"
FRAME = "#4a4642"


class _Bar(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedWidth(26)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)
        self.white_share = 50.0  # 0..100, animated
        self.text = ""
        self.white_ahead = True
        self.flipped = False  # True when Black is at the bottom of the board
        self._anim = QVariantAnimation(self, duration=180, easingCurve=QEasingCurve.OutCubic)
        self._anim.valueChanged.connect(self._tick)

    def sizeHint(self) -> QSize:
        return QSize(26, 400)

    def set_share(self, share: float, animate: bool = True) -> None:
        self._anim.stop()
        if not animate:
            self.white_share = share
            self.update()
            return
        self._anim.setStartValue(float(self.white_share))
        self._anim.setEndValue(float(share))
        self._anim.start()

    def _tick(self, v) -> None:
        self.white_share = float(v)
        self.update()

    def paintEvent(self, _event) -> None:
        qp = QPainter(self)
        qp.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        qp.setPen(Qt.NoPen)
        qp.setBrush(QColor(DARK))
        qp.drawRoundedRect(r, 4, 4)
        h = r.height() * self.white_share / 100.0
        # White's share grows from White's side of the board.
        white_rect = (QRectF(r.left(), r.top(), r.width(), h) if self.flipped
                      else QRectF(r.left(), r.bottom() - h, r.width(), h))
        qp.save()
        qp.setClipRect(white_rect)
        qp.setBrush(QColor(LIGHT))
        qp.drawRoundedRect(r, 4, 4)
        qp.restore()
        qp.setPen(QColor(FRAME))
        qp.setBrush(Qt.NoBrush)
        qp.drawRoundedRect(r, 4, 4)
        if self.text:
            f = QFont()
            f.setPixelSize(10)
            f.setBold(True)
            qp.setFont(f)
            # Score sits at the winning side's end, drawn on that side's color.
            at_bottom = self.white_ahead != self.flipped
            qp.setPen(QColor(DARK if self.white_ahead else LIGHT))
            box = (QRectF(r.left(), r.bottom() - 18, r.width(), 16) if at_bottom
                   else QRectF(r.left(), r.top() + 2, r.width(), 16))
            qp.drawText(box, Qt.AlignCenter, self.text)
        qp.end()


def _short(ev: QuickEval) -> str:
    if ev.mate_white is not None:
        return "#" if ev.mate_white == 0 else f"M{abs(ev.mate_white)}"
    if abs(ev.cp_white) >= MATE_CP - 1000:
        return "#"
    v = abs(ev.cp_white) / 100
    return f"{v:.1f}" if v < 10 else f"{v:.0f}"


class EvalBar(QWidget):
    """The bar plus a depth readout underneath."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.bar = _Bar()
        self.depth = QLabel("")
        self.depth.setAlignment(Qt.AlignHCenter)
        self.depth.setFixedWidth(56)
        self.depth.setFixedHeight(14)
        self.depth.setToolTip("How deep Stockfish has searched. Each step is one half-move.")
        self.depth.setStyleSheet(f"color: {MUTED}; font-size: 11px;")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(5)
        lay.addWidget(self.bar, 1, Qt.AlignHCenter)
        lay.addWidget(self.depth, 0, Qt.AlignHCenter)
        self.setAccessibleName("Evaluation bar")
        self._cap = 0

    def set_orientation(self, bottom: chess.Color) -> None:
        self.bar.flipped = bottom == chess.BLACK
        self.bar.update()

    def searching(self, cap: int) -> None:
        """A new position: keep the old bar until the first result arrives."""
        self._cap = cap
        self.depth.setText("Depth …")
        self.depth.setStyleSheet(f"color: {MUTED}; font-size: 11px;")

    def show_eval(self, ev: QuickEval, final: bool = False) -> None:
        cp = ev.cp_white
        if ev.mate_white is not None:
            cp = MATE_CP if ev.mate_white > 0 or (ev.mate_white == 0 and cp > 0) else -MATE_CP
        self.bar.white_ahead = cp >= 0
        self.bar.text = _short(ev)
        self.bar.set_share(win_percent(cp))
        game_over = ev.depth == 0 and not ev.pv
        if game_over:
            self.depth.setText("Final")
        else:
            self.depth.setText(f"Depth {ev.depth}")
        done = final or game_over or (self._cap and ev.depth >= self._cap)
        self.depth.setStyleSheet(f"color: {TEXT if done else MUTED}; font-size: 11px;"
                                 + (" font-weight: 600;" if done else ""))
        side = "White" if cp >= 0 else "Black"
        self.setToolTip(f"{side} is better ({ev.text()}) at depth {ev.depth}" if not game_over else ev.text())

    def finished(self) -> None:
        """Search reached the depth cap: the readout turns from muted to full strength."""
        self.depth.setStyleSheet(f"color: {TEXT}; font-size: 11px; font-weight: 600;")

    def failed(self, msg: str) -> None:
        self.bar.text = ""
        self.bar.set_share(50, animate=False)
        self.depth.setText("–")
        self.setToolTip(f"Live analysis unavailable: {msg}")
