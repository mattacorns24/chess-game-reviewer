"""Two-column move table with colored labels."""
from __future__ import annotations

import chess
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QTableWidget, QTableWidgetItem

from ..engine.analyzer import GameAnalysis
from .theme import LABEL_COLORS, MARKED


class MoveList(QTableWidget):
    posSelected = Signal(int)

    def __init__(self, parent=None):
        super().__init__(0, 2, parent)
        self.setHorizontalHeaderLabels(["White", "Black"])
        self.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.setSelectionBehavior(QAbstractItemView.SelectItems)
        self.setFocusPolicy(Qt.NoFocus)
        self.cellClicked.connect(self._clicked)
        self._cells: dict[int, tuple[int, int]] = {}  # ply -> (row, col)
        self._first_color = chess.WHITE

    def set_analysis(self, ga: GameAnalysis) -> None:
        self.clearContents()
        self._cells.clear()
        plies = ga.plies
        if not plies:
            self.setRowCount(0)
            return
        self._first_color = plies[0].color
        first_num = plies[0].move_number
        offset = 0 if plies[0].color == chess.WHITE else 1
        rows = (len(plies) + offset + 1) // 2
        self.setRowCount(rows)
        self.setVerticalHeaderLabels([str(first_num + r) for r in range(rows)])
        bold = QFont()
        bold.setBold(True)
        for p in plies:
            idx = p.ply + offset
            row, col = idx // 2, idx % 2
            sym = p.label.symbol
            item = QTableWidgetItem(f"{p.san} {sym}".strip())
            item.setToolTip(f"{p.label.value}" + (f" — best was {p.best_san}" if p.best_san and p.best_san != p.san else ""))
            if p.label in MARKED:
                item.setForeground(QColor(LABEL_COLORS[p.label]))
                item.setFont(bold)
            item.setData(Qt.UserRole, p.ply)
            self.setItem(row, col, item)
            self._cells[p.ply] = (row, col)

    def select_ply(self, ply: int | None) -> None:
        self.blockSignals(True)
        self.clearSelection()
        if ply is not None and ply in self._cells:
            row, col = self._cells[ply]
            self.setCurrentCell(row, col)
            self.scrollToItem(self.item(row, col), QAbstractItemView.PositionAtCenter)
        self.blockSignals(False)

    def _clicked(self, row: int, col: int) -> None:
        item = self.item(row, col)
        if item is not None:
            self.posSelected.emit(item.data(Qt.UserRole) + 1)
