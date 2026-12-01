import chess

from chess_reviewer.engine.analyzer import PlyAnalysis
from chess_reviewer.engine.classify import Label
from chess_reviewer.engine.facts import build_fact_sheet


def make_ply(fen, uci, reply_uci, best_uci):
    b = chess.Board(fen)
    mv, best = chess.Move.from_uci(uci), chess.Move.from_uci(best_uci)
    after = b.copy(); after.push(mv)
    reply = chess.Move.from_uci(reply_uci)
    return PlyAnalysis(
        ply=0, move_number=1, color=b.turn, move=mv, san=b.san(mv),
        fen_before=b.fen(), fen_after=after.fen(), cp_before=0, cp_after=-900,
        best_move=best, best_san=b.san(best), best_pv_san=[b.san(best)], alt_lines=[],
        played_pv_san=[after.san(reply)], win_before=50, win_after=2, accuracy=0,
        label=Label.BLUNDER, sacrifice=False, best_pv=[best], played_pv=[reply],
    )


def test_queen_blunder_reports_loss_with_correct_sign():
    ply = make_ply("4k3/8/4p3/8/8/8/8/3QK3 w - - 0 1", "d1d5", "e6d5", "d1d2")
    probs = " | ".join(build_fact_sheet(ply).played_move_problems)
    assert "leaves the queen on d5 hanging" in probs
    assert "White loses the queen" in probs


def test_winning_reply_line_is_not_reported_as_loss():
    # White plays a quiet move; Black's "best reply" drops a pawn -> no loss claim.
    ply = make_ply("4k3/8/8/3p4/4P3/8/8/4K3 w - - 0 1", "e1e2", "d5e4", "e4d5")
    ply.played_pv_san = []
    ply.played_pv = []
    probs = " | ".join(build_fact_sheet(ply).played_move_problems)
    assert "loses" not in probs
