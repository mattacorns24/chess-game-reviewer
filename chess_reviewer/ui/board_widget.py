"""Square SVG chessboard rendered with python-chess, with click-to-move."""
from __future__ import annotations

import chess
import chess.svg
from PySide6.QtCore import QByteArray, QSize, Qt, Signal
from PySide6.QtSvgWidgets import QSvgWidget
from PySide6.QtWidgets import QSizePolicy, QWidget

from .theme import BEST_ARROW, SIDE_LINE_BOARD, THREAT_ARROW, THREAT_FILL, THREAT_REPLY

BOARD_COLORS = {
    "square light": "#ebecd0",
    "square dark": "#779556",
    "square light lastmove": "#f5f682",
    "square dark lastmove": "#b9ca43",
    "margin": "#302e2b",
    "coord": "#d0d0d0",
}
SELECTED = "#e8d84a"
TARGET = "#a9c886"

# chess.svg geometry with coordinates on and borders off
_SVG_FULL = 390
_SVG_MARGIN = 15
_SVG_SQUARE = 45


class BoardWidget(QWidget):
    moveMade = Signal(object)  # chess.Move

    def __init__(self, parent=None):
        super().__init__(parent)
        self.svg = QSvgWidget(self)
        self.svg.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMinimumSize(360, 360)
        self.orientation = chess.WHITE
        self.interactive = True
        self._board = chess.Board()
        self._lastmove: chess.Move | None = None
        self._best: chess.Move | None = None
        self._selected: chess.Square | None = None
        self.colors = dict(BOARD_COLORS)
        self._side_gap = 4
        self.setFocusPolicy(Qt.NoFocus)
        self.setAccessibleName("Chessboard")
        self.set_position(chess.Board())

    def set_side_line(self, on: bool) -> None:
        """Tint the board frame while the user explores moves that weren't played."""
        margin = SIDE_LINE_BOARD if on else BOARD_COLORS["margin"]
        if self.colors["margin"] != margin:
            self.colors["margin"] = margin
            self._render()

    def sizeHint(self) -> QSize:
        return QSize(560, 560)

    def set_side_widget(self, widget: QWidget, width: int, gap: int = 4) -> None:
        """Pin a widget (the eval bar) to the left edge of the board, spanning the squares."""
        self._side, self._side_width, self._side_gap = widget, width, gap
        widget.setParent(self)
        self._layout_board()

    def resizeEvent(self, event) -> None:
        self._layout_board()
        super().resizeEvent(event)

    def _layout_board(self) -> None:
        side_w = getattr(self, "_side_width", 0)
        extra = side_w + self._side_gap if side_w else 0
        side = max(0, min(self.width() - extra, self.height()))
        left, y = (self.width() - side - extra) // 2, (self.height() - side) // 2
        self.svg.setGeometry(left + extra, y, side, side)
        if side_w:
            margin = round(side * _SVG_MARGIN / _SVG_FULL)  # coordinate strip around the squares
            # Left of the board, from the top of the squares down; the readout uses the bottom strip.
            self._side.setGeometry(left, y + margin, side_w, side - margin)

    # ------------------------------------------------------------------ rendering
    def set_position(
        self,
        board: chess.Board,
        lastmove: chess.Move | None = None,
        best: chess.Move | None = None,
        threat: list[chess.Move] | None = None,
        threat_squares: tuple[int, ...] | list[int] = (),
    ) -> None:
        """threat = the opponent's punishing line from this position (opponent moves first)."""
        self._board = board.copy(stack=False)
        self._lastmove, self._best = lastmove, best
        self._threat = list(threat or [])[:3]
        self._threat_squares = list(threat_squares)
        self._selected = None
        self._render()

    def _render(self) -> None:
        arrows = []
        if self._best is not None and self._best != self._lastmove:
            arrows.append(chess.svg.Arrow(self._best.from_square, self._best.to_square, color=BEST_ARROW))
        for i, m in enumerate(getattr(self, "_threat", [])):
            arrows.append(chess.svg.Arrow(m.from_square, m.to_square,
                                          color=THREAT_ARROW if i % 2 == 0 else THREAT_REPLY))
        b = self._board
        check = b.king(b.turn) if b.is_check() else None
        fill = {sq: THREAT_FILL for sq in getattr(self, "_threat_squares", [])}
        if self._selected is not None:
            fill[self._selected] = SELECTED
            for m in b.legal_moves:
                if m.from_square == self._selected:
                    fill[m.to_square] = TARGET
        svg = chess.svg.board(
            b,
            orientation=self.orientation,
            lastmove=self._lastmove,
            arrows=arrows,
            check=check,
            fill=fill,
            size=800,
            colors=self.colors,
        )
        self.svg.load(QByteArray(svg.encode("utf-8")))

    # ------------------------------------------------------------------ input
    def square_at(self, x: float, y: float) -> chess.Square | None:
        g = self.svg.geometry()
        if g.width() <= 0:
            return None
        scale = g.width() / _SVG_FULL
        fx = (x - g.x()) / scale - _SVG_MARGIN
        fy = (y - g.y()) / scale - _SVG_MARGIN
        if not (0 <= fx < 8 * _SVG_SQUARE and 0 <= fy < 8 * _SVG_SQUARE):
            return None
        col, row = int(fx // _SVG_SQUARE), int(fy // _SVG_SQUARE)
        if self.orientation == chess.WHITE:
            return chess.square(col, 7 - row)
        return chess.square(7 - col, row)

    def mousePressEvent(self, event) -> None:
        if not self.interactive or event.button() != Qt.LeftButton:
            return super().mousePressEvent(event)
        sq = self.square_at(event.position().x(), event.position().y())
        if sq is None:
            self._selected = None
            self._render()
            return
        b = self._board
        piece = b.piece_at(sq)
        if self._selected is not None:
            move = self._legal_move(self._selected, sq)
            if move is not None:
                self._selected = None
                self.moveMade.emit(move)
                return
        if piece is not None and piece.color == b.turn and any(m.from_square == sq for m in b.legal_moves):
            self._selected = None if self._selected == sq else sq
        else:
            self._selected = None
        self._render()

    def _legal_move(self, frm: chess.Square, to: chess.Square) -> chess.Move | None:
        for m in self._board.legal_moves:
            if m.from_square == frm and m.to_square == to:
                if m.promotion and m.promotion != chess.QUEEN:
                    continue  # auto-queen
                return m
        return None
