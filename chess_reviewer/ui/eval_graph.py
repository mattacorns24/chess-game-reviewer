"""Win-probability graph over the game. Click to jump to a move."""
from __future__ import annotations

import pyqtgraph as pg
from PySide6.QtCore import Signal

from ..engine.analyzer import GameAnalysis
from ..engine.classify import win_percent
from .theme import LABEL_COLORS, MARKED

pg.setConfigOptions(antialias=True)


class EvalGraph(pg.PlotWidget):
    posSelected = Signal(int)  # position index (0 = start, k = after ply k-1)

    def __init__(self, parent=None):
        super().__init__(parent, background="#262421")
        self.setMinimumHeight(110)
        self.setMaximumHeight(160)
        self.setMenuEnabled(False)
        self.setMouseEnabled(x=False, y=False)
        self.hideButtons()
        for axis in ("left", "bottom"):
            self.getPlotItem().hideAxis(axis)
        self.setYRange(0, 100, padding=0.02)
        self.addItem(pg.InfiniteLine(pos=50, angle=0, pen=pg.mkPen("#5a5752", width=1)))
        self._fill = None
        self._curve = None
        self._scatter = pg.ScatterPlotItem()
        self.addItem(self._scatter)
        self._cursor = pg.InfiniteLine(pos=0, angle=90, pen=pg.mkPen("#d9d9d9", width=1))
        self.addItem(self._cursor)
        self._n = 0
        self.scene().sigMouseClicked.connect(self._clicked)

    def set_analysis(self, ga: GameAnalysis) -> None:
        xs = list(range(len(ga.plies) + 1))
        ys = [win_percent(ga.plies[0].cp_before) if ga.plies else 50.0]
        ys += [win_percent(p.cp_after) for p in ga.plies]
        if self._curve is not None:
            self.removeItem(self._curve)
            self.removeItem(self._fill)
        base = pg.PlotDataItem(xs, [0] * len(xs), pen=None)
        self._curve = pg.PlotDataItem(xs, ys, pen=pg.mkPen("#e8e6e3", width=1.5))
        self._fill = pg.FillBetweenItem(self._curve, base, brush=pg.mkBrush("#e8e6e3aa"))
        self.addItem(self._fill)
        self.addItem(self._curve)
        spots = []
        for p in ga.plies:
            if p.label in MARKED:
                spots.append({"pos": (p.ply + 1, ys[p.ply + 1]), "size": 9,
                              "brush": pg.mkBrush(LABEL_COLORS[p.label]), "pen": pg.mkPen("#262421")})
        self._scatter.setData(spots)
        self._n = len(ga.plies)
        self.setXRange(0, max(1, self._n), padding=0.01)

    def set_cursor(self, pos: int) -> None:
        self._cursor.setValue(pos)

    def _clicked(self, ev) -> None:
        if not self._n:
            return
        pt = self.getPlotItem().vb.mapSceneToView(ev.scenePos())
        pos = max(0, min(self._n, round(pt.x())))
        self.posSelected.emit(pos)
