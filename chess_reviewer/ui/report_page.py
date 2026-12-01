"""Game report: shown after analysis, before the review. Counts of each move label per player."""
from __future__ import annotations

import chess
from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QKeySequence, QPainter, QPixmap, QShortcut
from PySide6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QToolButton,
                               QVBoxLayout, QWidget)

from ..engine.analyzer import GameAnalysis
from ..engine.classify import Label
from ..sources.models import GameSummary
from .eval_graph import EvalGraph
from .icons import icon
from .theme import LABEL_COLORS, LINE, MUTED, RAISED, SIDE_LINE, TEXT, label_text
from .widgets import PlayerBlock, result_html, set_players

ORDER = [Label.BRILLIANT, Label.GREAT, Label.BEST, Label.EXCELLENT, Label.GOOD, Label.BOOK,
         Label.INACCURACY, Label.MISTAKE, Label.MISSED_WIN, Label.BLUNDER]


def _dot(color: str, size: int = 12) -> QPixmap:
    pm = QPixmap(size * 2, size * 2)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.transparent)
    qp = QPainter(pm)
    qp.setRenderHint(QPainter.Antialiasing)
    qp.setPen(Qt.NoPen)
    qp.setBrush(QColor(color))
    qp.drawEllipse(QRectF(1, 1, size - 2, size - 2))
    qp.end()
    return pm


class ReportPage(QWidget):
    startRequested = Signal(int)  # position to open the review at (0 = start)
    backRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFocusPolicy(Qt.StrongFocus)

        # ---- top bar
        self.back = QToolButton()
        self.back.setIcon(icon("back"))
        self.back.setText("Games")
        self.back.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.back.setAccessibleName("Back to games")
        self.white_block = PlayerBlock(True)
        self.black_block = PlayerBlock(False)
        self.result = QLabel()
        self.result.setTextFormat(Qt.RichText)
        self.result.setStyleSheet(f"color: {TEXT}; font-size: 13px;")
        top = QHBoxLayout()
        top.setContentsMargins(4, 2, 4, 2)
        top.addWidget(self.back, 0, Qt.AlignVCenter)
        top.addSpacing(18)
        top.addWidget(self.white_block)
        top.addSpacing(28)
        top.addWidget(self.black_block)
        top.addStretch(1)
        top.addWidget(self.result, 0, Qt.AlignVCenter)
        rule = QFrame()
        rule.setFixedHeight(1)
        rule.setStyleSheet(f"background: {LINE};")

        # ---- the counts table
        heading = QLabel("Game report")
        heading.setStyleSheet(f"font-size: 20px; font-weight: 700; color: {TEXT};")
        self.subheading = QLabel("")
        self.subheading.setStyleSheet(f"color: {MUTED};")
        self.subheading.setWordWrap(True)

        card = QFrame()
        card.setObjectName("reportCard")
        card.setStyleSheet(f"QFrame#reportCard {{ background: {RAISED}; border: 1px solid {LINE}; border-radius: 8px; }}")
        self.grid = QGridLayout(card)
        self.grid.setContentsMargins(18, 14, 18, 14)
        self.grid.setHorizontalSpacing(24)
        self.grid.setVerticalSpacing(6)
        self.grid.setColumnStretch(1, 1)
        self.col_white = QLabel("White")
        self.col_black = QLabel("Black")
        for c, lab in ((2, self.col_white), (3, self.col_black)):
            lab.setTextFormat(Qt.RichText)
            lab.setAlignment(Qt.AlignRight)
            lab.setMinimumWidth(90)
            self.grid.addWidget(lab, 0, c)
        line = QFrame()
        line.setFixedHeight(1)
        line.setStyleSheet(f"background: {LINE};")
        self.grid.addWidget(line, 1, 0, 1, 4)
        self.cells: dict[tuple[Label, chess.Color], QLabel] = {}
        for i, lab in enumerate(ORDER):
            row = i + 2
            dot = QLabel()
            dot.setPixmap(_dot(LABEL_COLORS[lab]))
            name = QLabel(f"{lab.value}  <span style='color:{MUTED}'>{lab.symbol}</span>")
            name.setTextFormat(Qt.RichText)
            name.setStyleSheet(f"color: {label_text(lab)}; font-size: 14px; font-weight: 600;")
            self.grid.addWidget(dot, row, 0)
            self.grid.addWidget(name, row, 1)
            for c, color in ((2, chess.WHITE), (3, chess.BLACK)):
                cell = QLabel("0")
                cell.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
                self.grid.addWidget(cell, row, c)
                self.cells[(lab, color)] = cell

        # ---- graph + actions
        graph_caption = QLabel("Win chance over the game. Click it to start the review at that moment.")
        graph_caption.setStyleSheet(f"color: {MUTED};")
        self.graph = EvalGraph()
        self.graph.setMaximumHeight(110)
        self.graph.posSelected.connect(self.startRequested)

        self.start_btn = QPushButton("Start review")
        self.start_btn.setObjectName("primary")
        self.start_btn.setMinimumHeight(34)
        self.start_btn.setToolTip("Open the board at the first move (Enter)")
        self.start_btn.clicked.connect(lambda: self.startRequested.emit(0))
        actions = QHBoxLayout()
        actions.addStretch(1)
        actions.addWidget(self.start_btn)

        body = QVBoxLayout()
        body.setSpacing(10)
        body.addWidget(heading)
        body.addWidget(self.subheading)
        body.addSpacing(4)
        body.addWidget(card)
        body.addSpacing(10)
        body.addWidget(graph_caption)
        body.addWidget(self.graph)
        body.addSpacing(6)
        body.addLayout(actions)
        body.addStretch(1)
        center = QHBoxLayout()
        center.addStretch(1)
        center.addLayout(body, 6)
        center.addStretch(1)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 8, 12, 16)
        lay.setSpacing(10)
        lay.addLayout(top)
        lay.addWidget(rule)
        lay.addSpacing(8)
        lay.addLayout(center, 1)

        self.back.clicked.connect(self.backRequested)
        for key in (Qt.Key_Return, Qt.Key_Enter):
            sc = QShortcut(QKeySequence(key), self, activated=lambda: self.startRequested.emit(0))
            sc.setContext(Qt.WidgetWithChildrenShortcut)

    def load(self, ga: GameAnalysis, summary: GameSummary | None, user_color: chess.Color | None) -> None:
        set_players(self.white_block, self.black_block, ga, summary, user_color)
        self.result.setText(result_html(ga, summary))
        you = f" <span style='color:{SIDE_LINE}'>(you)</span>"
        self.col_white.setText(f"<b>White</b>{you if user_color == chess.WHITE else ''}")
        self.col_black.setText(f"<b>Black</b>{you if user_color == chess.BLACK else ''}")
        counts = {c: ga.label_counts(c) for c in (chess.WHITE, chess.BLACK)}
        for (lab, color), cell in self.cells.items():
            n = counts[color][lab]
            cell.setText(str(n))
            cell.setStyleSheet(f"font-size: 15px; font-weight: 700; color: {label_text(lab)};" if n
                               else f"font-size: 15px; color: {MUTED};")
        moves = (len(ga.plies) + 1) // 2
        self.subheading.setText(f"{moves} moves, analysed by Stockfish. Start the review to step through "
                                "them; the coach explains any move when you ask.")
        self.graph.set_analysis(ga, user_color)
        self.setFocus(Qt.OtherFocusReason)
