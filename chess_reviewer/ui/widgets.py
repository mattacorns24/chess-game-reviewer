"""Widgets shared by the report and review screens."""
from __future__ import annotations

import chess
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from .icons import side_chip
from .theme import MUTED, SIDE_LINE, TEXT


def muted(text: str) -> str:
    return f"<span style='color:{MUTED}'>{text}</span>"


class PlayerBlock(QWidget):
    """Side chip, name, rating and a large accuracy figure."""

    def __init__(self, white: bool, parent=None):
        super().__init__(parent)
        chip = QLabel()
        chip.setPixmap(side_chip(white, 14))
        chip.setAccessibleName("White" if white else "Black")
        self.name = QLabel()
        self.name.setStyleSheet(f"font-size: 14px; font-weight: 600; color: {TEXT};")
        self.sub = QLabel()
        self.sub.setTextFormat(Qt.RichText)
        self.sub.setStyleSheet(f"color: {MUTED};")
        names = QVBoxLayout()
        names.setSpacing(0)
        names.addWidget(self.name)
        names.addWidget(self.sub)
        self.acc = QLabel()
        self.acc.setStyleSheet(f"font-size: 20px; font-weight: 700; color: {TEXT};")
        self.acc.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.acc_caption = QLabel("accuracy")
        self.acc_caption.setStyleSheet(f"color: {MUTED}; font-size: 11px;")
        self.acc_caption.setAlignment(Qt.AlignRight)
        acc = QVBoxLayout()
        acc.setSpacing(0)
        acc.addWidget(self.acc)
        acc.addWidget(self.acc_caption)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        lay.addWidget(chip, 0, Qt.AlignTop | Qt.AlignLeft)
        lay.addLayout(names)
        lay.addSpacing(6)
        lay.addLayout(acc)

    def set(self, name: str, rating: str, accuracy: float | None, you: bool) -> None:
        self.name.setText(name)
        bits = [rating] if rating else []
        if you:
            bits.append(f"<span style='color:{SIDE_LINE}; font-weight:600'>you</span>")
        self.sub.setText(" · ".join(bits) or "&nbsp;")
        self.acc.setText(f"{accuracy:.1f}%" if accuracy is not None else "–")
        self.acc.setVisible(accuracy is not None)
        self.acc_caption.setVisible(accuracy is not None)


def player_info(ga, summary, color: chess.Color) -> tuple[str, str]:
    """(name, rating) for one side, preferring the platform summary over PGN headers."""
    h = ga.headers
    key = "White" if color == chess.WHITE else "Black"
    name, elo = h.get(key, "?"), h.get(f"{key}Elo", "")
    if summary:
        name = summary.white if color == chess.WHITE else summary.black
        r = summary.white_rating if color == chess.WHITE else summary.black_rating
        elo = str(r) if r else ""
    return name, elo if elo not in ("?", "-") else ""


def result_html(ga, summary) -> str:
    """'1-0 · 10+0 · Philidor Defense' with the result in bold."""
    h = ga.headers
    extra = []
    if summary:
        if summary.time_control and summary.time_control != "?":
            extra.append(summary.time_control)
        if summary.opening:
            extra.append(summary.opening)
    elif h.get("Opening"):
        extra.append(h["Opening"])
    result = h.get("Result", "")
    parts = [f"<b>{result}</b>"] if result and result != "*" else []
    parts += [muted(e) for e in extra]
    return muted(" · ").join(parts)


def set_players(white: PlayerBlock, black: PlayerBlock, ga, summary, user_color) -> None:
    white.set(*player_info(ga, summary, chess.WHITE), ga.accuracy_white, user_color == chess.WHITE)
    black.set(*player_info(ga, summary, chess.BLACK), ga.accuracy_black, user_color == chess.BLACK)
