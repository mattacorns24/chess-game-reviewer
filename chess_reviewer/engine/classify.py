"""Win-probability math, move labels and accuracy scores.

Formulas follow Lichess's published accuracy model:
  win%     = 50 + 50 * (2 / (1 + exp(-0.00368208 * cp)) - 1)
  accuracy = 103.1668 * exp(-0.04354 * (win_before - win_after)) - 3.1669
"""
from __future__ import annotations

import math
from enum import Enum
from statistics import harmonic_mean, mean

import chess

MATE_CP = 10_000

PIECE_VALUES = {
    chess.PAWN: 1,
    chess.KNIGHT: 3,
    chess.BISHOP: 3,
    chess.ROOK: 5,
    chess.QUEEN: 9,
    chess.KING: 0,
}


class Label(str, Enum):
    BRILLIANT = "Brilliant"
    GREAT = "Great"
    BEST = "Best"
    EXCELLENT = "Excellent"
    GOOD = "Good"
    BOOK = "Book"
    INACCURACY = "Inaccuracy"
    MISTAKE = "Mistake"
    MISSED_WIN = "Missed win"
    BLUNDER = "Blunder"

    @property
    def symbol(self) -> str:
        return {
            Label.BRILLIANT: "!!",
            Label.GREAT: "!",
            Label.INACCURACY: "?!",
            Label.MISTAKE: "?",
            Label.MISSED_WIN: "?",
            Label.BLUNDER: "??",
        }.get(self, "")

    @property
    def is_error(self) -> bool:
        return self in {Label.INACCURACY, Label.MISTAKE, Label.MISSED_WIN, Label.BLUNDER}


# win% loss thresholds (mover's perspective)
INACCURACY_LOSS = 5.0
MISTAKE_LOSS = 10.0
BLUNDER_LOSS = 20.0
GREAT_GAP = 10.0  # best move beats 2nd-best by this much win% -> "only move"


def score_to_cp(score: chess.engine.Score) -> int:
    return score.score(mate_score=MATE_CP)


def win_percent(cp: int) -> float:
    cp = max(-MATE_CP, min(MATE_CP, cp))
    return 50 + 50 * (2 / (1 + math.exp(-0.00368208 * cp)) - 1)


def move_accuracy(win_before: float, win_after: float) -> float:
    loss = max(0.0, win_before - win_after)
    acc = 103.1668 * math.exp(-0.04354 * loss) - 3.1669
    return max(0.0, min(100.0, acc))


def game_accuracy(move_accuracies: list[float]) -> float | None:
    """Blend of arithmetic and harmonic mean; harmonic mean punishes blunders."""
    if not move_accuracies:
        return None
    clipped = [max(a, 0.1) for a in move_accuracies]
    return (mean(clipped) + harmonic_mean(clipped)) / 2


def is_sacrifice(board_before: chess.Board, move: chess.Move) -> bool:
    """Rough check: does `move` leave a non-pawn piece where the opponent can win
    material by capturing it?  Board is the position *before* the move.
    """
    piece = board_before.piece_at(move.from_square)
    if piece is None or piece.piece_type in (chess.PAWN, chess.KING):
        return False
    captured = board_before.piece_at(move.to_square)
    captured_val = PIECE_VALUES[captured.piece_type] if captured else 0
    if board_before.is_en_passant(move):
        captured_val = 1

    after = board_before.copy(stack=False)
    after.push(move)
    sq = move.to_square
    moved_val = PIECE_VALUES[piece.piece_type]
    attackers = after.attackers(not piece.color, sq)
    if not attackers:
        return False
    cheapest = min(PIECE_VALUES[after.piece_type_at(a)] or 100 for a in attackers)
    defended = bool(after.attackers(piece.color, sq))
    # Gives material if a cheaper piece can take, or it's simply undefended.
    if not defended:
        return moved_val > captured_val
    return cheapest < moved_val and moved_val - captured_val >= 2


def classify(
    *,
    win_before: float,
    win_after: float,
    played_is_best: bool,
    second_best_win: float | None,
    sacrifice: bool,
    in_book: bool = False,
) -> Label:
    """All win% values are from the mover's perspective.

    win_before      -- win% if best move is played (eval of position before move)
    win_after       -- win% after the move actually played
    second_best_win -- win% of engine's 2nd choice (None if unknown / only one legal move)
    """
    if in_book:
        return Label.BOOK

    loss = max(0.0, win_before - win_after)

    if played_is_best or loss < 1.0:
        if sacrifice and win_after >= 50 and win_before < 97:
            return Label.BRILLIANT
        if (
            second_best_win is not None
            and win_before - second_best_win >= GREAT_GAP
            and win_before < 97
            and win_after > 30
        ):
            return Label.GREAT
        return Label.BEST

    # Was winning (or clearly better) and let it slip.
    if win_before >= 80 and win_after < 65 and loss >= MISTAKE_LOSS and loss < 40:
        return Label.MISSED_WIN
    if loss >= BLUNDER_LOSS:
        return Label.BLUNDER
    if loss >= MISTAKE_LOSS:
        return Label.MISTAKE
    if loss >= INACCURACY_LOSS:
        return Label.INACCURACY
    if loss < 2.0:
        return Label.EXCELLENT
    return Label.GOOD
