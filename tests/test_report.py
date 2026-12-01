"""GameAnalysis.label_counts feeds the game report and the review header."""
from pathlib import Path

import chess
import chess.pgn
import pytest

from chess_reviewer.engine.analyzer import AnalysisSettings, analyze_game
from chess_reviewer.engine.classify import Label
from chess_reviewer.engine.stockfish import StockfishNotFound, find_stockfish, open_engine

SAMPLE = Path(__file__).resolve().parents[1] / "samples" / "opera_game.pgn"


def _has_stockfish() -> bool:
    try:
        find_stockfish()
        return True
    except StockfishNotFound:
        return False


@pytest.mark.skipif(not _has_stockfish(), reason="Stockfish binary not available")
def test_label_counts_cover_every_move_of_each_side():
    game = chess.pgn.read_game(SAMPLE.open())
    fast = AnalysisSettings(fast_time=0.05, deep_depth=10, deep_time=0.2, verify_time=0.2)
    with open_engine() as engine:
        ga = analyze_game(game, engine, fast)
    for color in (chess.WHITE, chess.BLACK):
        counts = ga.label_counts(color)
        assert list(counts) == list(Label)  # every label present, report order
        assert sum(counts.values()) == sum(1 for p in ga.plies if p.color == color)
