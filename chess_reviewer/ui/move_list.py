"""Two-column move table with colored labels."""
from __future__ import annotations

import chess
from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPalette
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QHeaderView, QStyle, QStyledItemDelegate,
                               QStyleOptionViewItem, QTableWidget, QTableWidgetItem)

from ..engine.analyzer import GameAnalysis
from .theme import LINE, MARKED, MUTED, RAISED, TEXT, label_text


class _SelectionDelegate(QStyledItemDelegate):
    """Selected cell = raised tint + hairline outline, keeping the label's own text color.

    The default highlight paints a solid accent block and recolors the text, which made a
    selected Blunder look like a Best move.
    """

    def paint(self, painter: QPainter, option, index) -> None:
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        if opt.state & QStyle.State_Selected:
            painter.save()
            painter.setRenderHint(QPainter.Antialiasing)
            r = QRectF(opt.rect).adjusted(2.5, 2.5, -2.5, -2.5)
            painter.setBrush(QColor(RAISED))
            painter.setPen(Qt.NoPen)
            painter.drawRoundedRect(r, 4, 4)
            painter.restore()
        opt.state = opt.state & ~(QStyle.State_Selected | QStyle.State_HasFocus)
        style = opt.widget.style() if opt.widget else QApplication.style()
        style.drawControl(QStyle.CE_ItemViewItem, opt, painter, opt.widget)


class MoveList(QTableWidget):
    posSelected = Signal(int)

    def __init__(self, parent=None):
        super().__init__(0, 2, parent)
        self.setHorizontalHeaderLabels(["White", "Black"])
        self.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.verticalHeader().setSectionResizeMode(QHeaderView.Fixed)
        self.verticalHeader().setDefaultSectionSize(28)
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.setSelectionBehavior(QAbstractItemView.SelectItems)
        self.setShowGrid(False)
        self.setCornerButtonEnabled(False)
        self.setFocusPolicy(Qt.TabFocus)  # reachable by Tab; arrow keys stay with the review shortcuts
        self.setAccessibleName("Moves")
        self.setItemDelegate(_SelectionDelegate(self))
        pal = self.palette()  # Fusion outlines the current cell in Highlight; keep it a quiet neutral
        pal.setColor(QPalette.Highlight, QColor(MUTED))
        self.setPalette(pal)
        self.setStyleSheet(
            f"QTableWidget {{ border: 1px solid {LINE}; border-radius: 6px; outline: 0; }}"
            f"QTableWidget::item:selected, QTableWidget::item:focus {{ background: transparent; border: none; }}"
            f"QTableWidget:focus {{ border: 1px solid {MUTED}; }}"
            f"QHeaderView::section {{ color: {MUTED}; background: transparent; border: none;"
            f" border-bottom: 1px solid {LINE}; padding: 4px; }}"
            f"QHeaderView::section:vertical {{ border-bottom: none; padding: 0 6px; }}"
            f"QTableCornerButton::section {{ background: transparent; border: none; }}")
        self.cellClicked.connect(self._clicked)
        self._cells: dict[int, tuple[int, int]] = {}  # ply -> (row, col)

    def set_analysis(self, ga: GameAnalysis) -> None:
        self.clearContents()
        self._cells.clear()
        plies = ga.plies
        if not plies:
            self.setRowCount(0)
            return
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
            tip = p.label.value + (f": best was {p.best_san}" if p.best_san and p.best_san != p.san else "")
            item.setToolTip(tip)
            item.setData(Qt.AccessibleTextRole, f"{p.move_label}, {tip}")
            if p.label in MARKED:
                item.setForeground(QColor(label_text(p.label)))
                item.setFont(bold)
            else:
                item.setForeground(QColor(TEXT))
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

    def keyPressEvent(self, event) -> None:
        # Enter on a focused move jumps there (Tab-only users have no mouse click).
        if event.key() in (Qt.Key_Return, Qt.Key_Enter) and self.currentItem() is not None:
            self.posSelected.emit(self.currentItem().data(Qt.UserRole) + 1)
            return
        super().keyPressEvent(event)
