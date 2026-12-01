"""Win-probability graph over the game, drawn from the player's side. Click to jump to a move."""
from __future__ import annotations

import chess
import pyqtgraph as pg
from PySide6.QtCore import Signal
from PySide6.QtGui import QColor, QCursor, QFont
from PySide6.QtWidgets import QToolTip

from ..engine.analyzer import GameAnalysis
from ..engine.classify import win_percent
from ..engine.facts import fmt_eval
from .theme import BASE, ERRORS, LABEL_COLORS, LINE, MARKED, MUTED, TEXT

pg.setConfigOptions(antialias=True)


class EvalGraph(pg.PlotWidget):
    posSelected = Signal(int)  # position index (0 = start, k = after ply k-1)

    def __init__(self, parent=None):
        super().__init__(parent, background=BASE)
        self.setMinimumHeight(72)
        self.setMaximumHeight(90)
        self.setMenuEnabled(False)
        self.setMouseEnabled(x=False, y=False)
        self.hideButtons()
        self.setToolTip("")
        self.setAccessibleName("Win chance over the game. Click to jump to a move.")
        for axis in ("left", "bottom"):
            self.getPlotItem().hideAxis(axis)
        self.setYRange(0, 100, padding=0.02)
        self.addItem(pg.InfiniteLine(pos=50, angle=0, pen=pg.mkPen(LINE, width=1)))
        self._curve = pg.PlotDataItem([], [], pen=pg.mkPen(TEXT, width=1.5),
                                      fillLevel=0, brush=pg.mkBrush(QColor(232, 230, 227, 150)))
        self.addItem(self._curve)
        self._scatter = pg.ScatterPlotItem()
        self.addItem(self._scatter)
        self._cursor = pg.InfiniteLine(pos=0, angle=90, pen=pg.mkPen("#f2f0ec", width=1))
        self.addItem(self._cursor)
        font = QFont()
        font.setPixelSize(11)
        self._top = pg.TextItem("", color=MUTED, anchor=(0, 0))
        self._bottom = pg.TextItem("", color="#1b1a18", anchor=(0, 1))  # sits on the light fill
        for t in (self._top, self._bottom):
            t.setFont(font)
            self.addItem(t)
        self._n = 0
        self._info: list[str] = []
        self.scene().sigMouseClicked.connect(self._clicked)
        self.scene().sigMouseMoved.connect(self._hover)

    def set_analysis(self, ga: GameAnalysis, user_color: chess.Color | None = None) -> None:
        """Plots the user's win chance when we know their side, otherwise White's."""
        black_view = user_color == chess.BLACK
        flip = (lambda y: 100 - y) if black_view else (lambda y: y)
        xs = list(range(len(ga.plies) + 1))
        ys = [flip(win_percent(ga.plies[0].cp_before) if ga.plies else 50.0)]
        ys += [flip(win_percent(p.cp_after)) for p in ga.plies]
        self._curve.setData(xs, ys)
        spots = []
        for p in ga.plies:
            if p.label in MARKED:
                spots.append({"pos": (p.ply + 1, ys[p.ply + 1]), "size": 11,
                              "symbol": "t" if p.label in ERRORS else "t1",  # down = lost ground
                              "brush": pg.mkBrush(LABEL_COLORS[p.label]), "pen": pg.mkPen(BASE, width=1.5)})
        self._scatter.setData(spots)
        self._n = len(ga.plies)
        self._info = ["Starting position"] + [
            f"{p.move_label}  ·  {p.label.value}  ·  eval {fmt_eval(p.cp_after, p.mate_after)}" for p in ga.plies]
        if user_color is None:
            top, bottom = "White ahead", "Black ahead"
        else:
            top, bottom = "You ahead", "Opponent ahead"
        self._top.setText(top)
        self._bottom.setText(bottom)
        self._top.setPos(0.3, 99)
        self._bottom.setPos(0.3, 1)
        self.setXRange(0, max(1, self._n), padding=0.01)

    def set_cursor(self, pos: int) -> None:
        self._cursor.setValue(pos)

    def _pos_at(self, scene_pos) -> int:
        pt = self.getPlotItem().vb.mapSceneToView(scene_pos)
        return max(0, min(self._n, round(pt.x())))

    def _hover(self, scene_pos) -> None:
        if self._n:
            QToolTip.showText(QCursor.pos(), self._info[self._pos_at(scene_pos)], self)

    def _clicked(self, ev) -> None:
        if self._n:
            self.posSelected.emit(self._pos_at(ev.scenePos()))
