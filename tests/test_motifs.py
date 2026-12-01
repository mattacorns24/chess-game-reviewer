import chess

from chess_reviewer.engine import motifs as mo


def kinds(fen, uci):
    b = chess.Board(fen)
    return {m.kind for m in mo.move_motifs(b, chess.Move.from_uci(uci))}, mo.move_motifs(b, chess.Move.from_uci(uci))


def test_knight_fork_king_rook():
    k, ms = kinds("r3k3/8/8/1N6/8/8/8/4K3 w - - 0 1", "b5c7")
    assert "fork" in k and "check" in k
    assert any("rook on a8" in m.text for m in ms if m.kind == "fork")


def test_absolute_pin():
    k, ms = kinds("4k3/8/2n5/8/8/8/8/4KB2 w - - 0 1", "f1b5")
    assert "pin" in k
    assert any("absolute" in m.text for m in ms)


def test_skewer_king_queen():
    k, _ = kinds("4q3/8/8/8/4k3/8/8/K6R w - - 0 1", "h1e1")
    assert "skewer" in k and "check" in k


def test_discovered_check():
    k, _ = kinds("4k3/8/8/8/4B3/8/8/K3R3 w - - 0 1", "e4d5")
    assert "discovered_check" in k


def test_double_check():
    # knight on the e-file in front of the rook
    k, _ = kinds("4k3/8/8/8/4N3/8/8/K3R3 w - - 0 1", "e4c5")
    assert "discovered_check" in k
    k2, _ = kinds("4k3/8/8/8/4N3/8/8/K3R3 w - - 0 1", "e4f6")
    assert "double_check" in k2


def test_back_rank_mate():
    k, _ = kinds("6k1/5ppp/8/8/8/8/8/R5K1 w - - 0 1", "a1a8")
    assert {"mate", "back_rank_mate"} <= k


def test_exchange_value():
    # undefended bishop attacked by rook -> wins 3
    b = chess.Board("4k3/8/8/3b4/8/8/8/3RK3 w - - 0 1")
    assert mo.exchange_value(b, chess.D5, chess.WHITE) == 3
    # knight defended by pawn, attacked by rook -> rook shouldn't take
    b = chess.Board("4k3/8/4p3/3n4/8/8/8/3RK3 w - - 0 1")
    assert mo.exchange_value(b, chess.D5, chess.WHITE) == 0
    # knight defended by pawn, attacked by pawn -> wins 2
    b = chess.Board("4k3/8/4p3/3n4/2P5/8/8/4K3 w - - 0 1")
    assert mo.exchange_value(b, chess.D5, chess.WHITE) == 2


def test_hanging_pieces():
    b = chess.Board("4k3/8/8/3b4/8/8/8/3RK3 b - - 0 1")
    assert mo.hanging_pieces(b, chess.BLACK) == [(chess.D5, 3)]


def test_trapped_bishop():
    # Bishop on a2 hemmed in by the b3 pawn; Kb2 attacks it and covers b1
    b = chess.Board("4k3/8/8/8/8/1P6/b7/2K5 w - - 0 1")
    ms = mo.move_motifs(b, chess.Move.from_uci("c1b2"))
    assert any(m.kind == "trapped" for m in ms)


def test_line_material_gain():
    b = chess.Board("4k3/8/8/3q4/8/8/8/3RK3 w - - 0 1")
    pv = [chess.Move.from_uci("d1d5")]
    assert mo.line_facts(b, pv).material_gain == 9
