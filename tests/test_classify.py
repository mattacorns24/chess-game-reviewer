import chess
import pytest

from chess_reviewer.engine import classify as cl
from chess_reviewer.engine.classify import Label


def test_win_percent_symmetry():
    assert cl.win_percent(0) == pytest.approx(50)
    assert cl.win_percent(300) + cl.win_percent(-300) == pytest.approx(100)
    assert cl.win_percent(cl.MATE_CP) > 99


def test_accuracy_bounds():
    assert cl.move_accuracy(60, 60) == pytest.approx(100, abs=0.1)
    assert cl.move_accuracy(90, 10) < 5
    assert cl.game_accuracy([]) is None


@pytest.mark.parametrize(
    "wb,wa,expected",
    [
        (55, 52, Label.GOOD),
        (55, 48, Label.INACCURACY),
        (55, 42, Label.MISTAKE),
        (55, 20, Label.BLUNDER),
        (92, 60, Label.MISSED_WIN),
        (55, 54.5, Label.BEST),
    ],
)
def test_labels(wb, wa, expected):
    got = cl.classify(win_before=wb, win_after=wa, played_is_best=False,
                      second_best_win=None, sacrifice=False)
    assert got == expected


def test_great_only_move():
    got = cl.classify(win_before=60, win_after=60, played_is_best=True,
                      second_best_win=30, sacrifice=False)
    assert got == Label.GREAT


def test_brilliant_sacrifice():
    got = cl.classify(win_before=70, win_after=70, played_is_best=True,
                      second_best_win=65, sacrifice=True)
    assert got == Label.BRILLIANT


def test_is_sacrifice_detects_hanging_piece():
    # Opera game: 10. Nxb5 is a knight sac (pawn takes it).
    b = chess.Board("rn2kb1r/p3qppp/2p2n2/1p2p1B1/2B1P3/1QN5/PPP2PPP/R3K2R w KQkq - 0 10")
    assert cl.is_sacrifice(b, chess.Move.from_uci("c3b5"))
    # Quiet developing move is not a sac
    assert not cl.is_sacrifice(b, chess.Move.from_uci("a1d1"))
