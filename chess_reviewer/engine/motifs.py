"""Tactical motif detection.

Pure board logic (no engine). Results are short, factual statements that the
fact-sheet builder cross-checks against Stockfish lines before showing them.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import chess

VAL = {
    chess.PAWN: 1,
    chess.KNIGHT: 3,
    chess.BISHOP: 3,
    chess.ROOK: 5,
    chess.QUEEN: 9,
    chess.KING: 100,  # only used for exchange math; a king can't really be won
}

DIRS = {
    chess.BISHOP: [(1, 1), (1, -1), (-1, 1), (-1, -1)],
    chess.ROOK: [(1, 0), (-1, 0), (0, 1), (0, -1)],
}
DIRS[chess.QUEEN] = DIRS[chess.BISHOP] + DIRS[chess.ROOK]


def side_name(color: chess.Color) -> str:
    return "White" if color == chess.WHITE else "Black"


def piece_name(pt: chess.PieceType) -> str:
    return chess.piece_name(pt)


def describe(board: chess.Board, sq: chess.Square) -> str:
    p = board.piece_at(sq)
    return f"{piece_name(p.piece_type)} on {chess.square_name(sq)}" if p else chess.square_name(sq)


@dataclass
class Motif:
    kind: str  # fork, pin, skewer, discovered_check, double_check, discovered_attack, check, capture, hanging, mate, back_rank_mate, trapped, promotion, sacrifice
    side: chess.Color  # side that benefits / executes
    text: str
    squares: list[chess.Square] = field(default_factory=list)

    def __str__(self) -> str:
        return self.text


# --------------------------------------------------------------------------- SEE

def _lva(board: chess.Board, color: chess.Color, sq: chess.Square):
    best = None
    for a in board.attackers(color, sq):
        v = VAL[board.piece_type_at(a)]
        if best is None or v < best[1]:
            best = (a, v)
    return best


def exchange_value(board: chess.Board, sq: chess.Square, side: chess.Color) -> int:
    """Material `side` can win by starting a capture sequence on `sq`
    (static exchange evaluation; each side may stop capturing). 0 if nothing.
    Ignores pins and checks, which is fine for describing motifs.
    """
    target = board.piece_at(sq)
    if target is None or target.color == side or target.piece_type == chess.KING:
        return 0
    b = board.copy(stack=False)
    gains: list[int] = []
    cur = VAL[target.piece_type]
    turn = side
    while True:
        lva = _lva(b, turn, sq)
        if lva is None:
            break
        frm, v = lva
        gains.append(cur)
        piece = b.remove_piece_at(frm)
        b.set_piece_at(sq, piece)
        cur = v
        turn = not turn
    score = 0
    for g in reversed(gains):
        score = max(0, g - score)
    return score


def hanging_pieces(board: chess.Board, color: chess.Color) -> list[tuple[chess.Square, int]]:
    """Pieces of `color` (excluding king) the opponent can win material from."""
    out = []
    for sq, p in board.piece_map().items():
        if p.color != color or p.piece_type == chess.KING:
            continue
        gain = exchange_value(board, sq, not color)
        if gain > 0:
            out.append((sq, gain))
    return sorted(out, key=lambda x: -x[1])


def material(board: chess.Board, color: chess.Color) -> int:
    """Material balance from `color`'s point of view."""
    total = 0
    for p in board.piece_map().values():
        if p.piece_type == chess.KING:
            continue
        total += VAL[p.piece_type] if p.color == color else -VAL[p.piece_type]
    return total


# --------------------------------------------------------------------------- rays

def _ray_pieces(board: chess.Board, sq: chess.Square, d: tuple[int, int], n: int = 2):
    """First `n` occupied squares from sq in direction d."""
    f, r = chess.square_file(sq), chess.square_rank(sq)
    found = []
    while True:
        f += d[0]
        r += d[1]
        if not (0 <= f < 8 and 0 <= r < 8):
            break
        s = chess.square(f, r)
        if board.piece_at(s):
            found.append(s)
            if len(found) == n:
                break
    return found


def pins_and_skewers(board: chess.Board, color: chess.Color) -> list[Motif]:
    """Pins/skewers that sliders of `color` currently exert."""
    out: list[Motif] = []
    for sq, p in board.piece_map().items():
        if p.color != color or p.piece_type not in DIRS:
            continue
        for d in DIRS[p.piece_type]:
            hits = _ray_pieces(board, sq, d)
            if len(hits) < 2:
                continue
            front, back = (board.piece_at(h) for h in hits)
            if front.color == color or back.color == color:
                continue
            vf, vb = VAL[front.piece_type], VAL[back.piece_type]
            who = describe(board, sq)
            # Only interesting if the piece behind is the king, worth more than
            # the attacker, or undefended once the front piece moves away.
            b2 = board.copy(stack=False)
            b2.remove_piece_at(hits[0])
            back_undefended = not b2.attackers(back.color, hits[1])
            if not (back.piece_type == chess.KING or vb > VAL[p.piece_type] or back_undefended):
                continue
            if vb > vf and front.piece_type != chess.KING:
                kind = "absolute pin" if back.piece_type == chess.KING else "pin"
                out.append(Motif(
                    "pin", color,
                    f"{side_name(color)}'s {who} pins the {describe(board, hits[0])} "
                    f"to the {describe(board, hits[1])}" + (" (absolute pin)" if kind == "absolute pin" else ""),
                    [sq, hits[0], hits[1]],
                ))
            elif vf > vb and vb >= 3 or (front.piece_type == chess.KING and vb >= 3):
                out.append(Motif(
                    "skewer", color,
                    f"{side_name(color)}'s {who} skewers the {describe(board, hits[0])} "
                    f"and the {describe(board, hits[1])} behind it",
                    [sq, hits[0], hits[1]],
                ))
    return out


# --------------------------------------------------------------------------- per-move motifs

def move_motifs(board_before: chess.Board, move: chess.Move) -> list[Motif]:
    """Tactical features created by playing `move` in `board_before`."""
    b = board_before
    if move not in b.legal_moves:
        return []
    me = b.turn
    opp = not me
    piece = b.piece_at(move.from_square)
    after = b.copy(stack=False)
    after.push(move)
    to = move.to_square
    out: list[Motif] = []
    san = b.san(move)

    if after.is_checkmate():
        out.append(Motif("mate", me, f"{san} is checkmate", [to]))
        if _is_back_rank_mate(after):
            out.append(Motif("back_rank_mate", me, f"{san} is a back-rank mate", [to]))
        return out

    # captures / promotion
    if b.is_capture(move):
        cap_sq = to if not b.is_en_passant(move) else chess.square(chess.square_file(to), chess.square_rank(move.from_square))
        cap = b.piece_at(cap_sq)
        if cap:
            out.append(Motif("capture", me, f"{san} captures the {piece_name(cap.piece_type)} on {chess.square_name(cap_sq)}", [cap_sq]))
    if move.promotion:
        out.append(Motif("promotion", me, f"{san} promotes to a {piece_name(move.promotion)}", [to]))

    # checks
    checkers = list(after.checkers())
    if len(checkers) >= 2:
        out.append(Motif("double_check", me, f"{san} is a double check, so the king must move", checkers))
    elif checkers:
        if checkers[0] != to:
            out.append(Motif("discovered_check", me,
                             f"{san} uncovers a discovered check from the {describe(after, checkers[0])}", checkers))
        else:
            out.append(Motif("check", me, f"{san} gives check", [to]))

    # moved piece safety
    moved_lost = exchange_value(after, to, opp)
    if moved_lost > 0 and piece.piece_type != chess.PAWN:
        captured_val = VAL[b.piece_type_at(to)] if b.piece_at(to) else 0
        if VAL[piece.piece_type] - captured_val >= 2:
            out.append(Motif("sacrifice", me, f"{san} offers the {piece_name(piece.piece_type)} as a sacrifice", [to]))

    # fork by moved piece
    if moved_lost == 0 or after.is_check():
        targets = []
        for t in after.attacks(to):
            tp = after.piece_at(t)
            if not tp or tp.color != opp:
                continue
            if tp.piece_type == chess.KING or VAL[tp.piece_type] > VAL[piece.piece_type] or exchange_value(after, t, me) > 0:
                targets.append(t)
        if len(targets) >= 2:
            names = " and ".join(f"the {describe(after, t)}" for t in targets[:3])
            out.append(Motif("fork", me, f"{san} forks {names} with the {piece_name(piece.piece_type)}", [to] + targets))

    # new pins / skewers
    before_ps = {(m.kind, tuple(m.squares[1:])) for m in pins_and_skewers(b, me)}
    for m in pins_and_skewers(after, me):
        if (m.kind, tuple(m.squares[1:])) not in before_ps:
            out.append(m)

    # discovered attacks by other sliders (non-check)
    if not checkers or checkers == [to]:
        for sq, p in after.piece_map().items():
            if p.color != me or sq == to or p.piece_type not in DIRS:
                continue
            new = after.attacks(sq) & ~b.attacks(sq)
            for t in new:
                tp = after.piece_at(t)
                if tp and tp.color == opp and tp.piece_type != chess.KING and exchange_value(after, t, me) >= 3:
                    out.append(Motif("discovered_attack", me,
                                     f"{san} uncovers an attack by the {describe(after, sq)} on the {describe(after, t)}",
                                     [sq, t]))

    # trapped opponent piece
    out.extend(trapped_pieces(after, opp, exclude_attacked_before=b))
    return out


def trapped_pieces(board: chess.Board, color: chess.Color, exclude_attacked_before: chess.Board | None = None) -> list[Motif]:
    """Pieces of `color` (value >= 3) that are attacked and have no safe square.
    Only checked when it's `color` to move.
    """
    out = []
    if board.turn != color or board.is_check():
        return out
    for sq, p in board.piece_map().items():
        if p.color != color or VAL[p.piece_type] < 3 or p.piece_type == chess.KING:
            continue
        if exchange_value(board, sq, not color) <= 0:
            continue
        if exclude_attacked_before is not None and exchange_value(exclude_attacked_before, sq, not color) > 0 \
                and exclude_attacked_before.piece_at(sq) == p:
            continue
        safe = False
        for mv in board.legal_moves:
            if mv.from_square != sq:
                continue
            b2 = board.copy(stack=False)
            gained = VAL[board.piece_type_at(mv.to_square)] if board.piece_at(mv.to_square) else 0
            b2.push(mv)
            if exchange_value(b2, mv.to_square, not color) <= gained:
                safe = True
                break
        if not safe:
            out.append(Motif("trapped", not color, f"the {side_name(color)} {describe(board, sq)} is attacked and has no safe square", [sq]))
    return out


def _is_back_rank_mate(board: chess.Board) -> bool:
    """board is checkmate; is it a back-rank pattern?"""
    king_sq = board.king(board.turn)
    if king_sq is None:
        return False
    back = 0 if board.turn == chess.WHITE else 7
    if chess.square_rank(king_sq) != back:
        return False
    checkers = list(board.checkers())
    return any(
        board.piece_type_at(c) in (chess.ROOK, chess.QUEEN) and chess.square_rank(c) == back
        for c in checkers
    )


# --------------------------------------------------------------------------- lines

MATERIAL_WORDS = {1: "a pawn", 2: "two pawns' worth of material", 3: "a piece", 4: "a piece and a pawn",
                  5: "a rook", 6: "a rook and a pawn", 9: "the queen"}


def material_words(n: int) -> str:
    return MATERIAL_WORDS.get(n, f"{n} points of material")


@dataclass
class LineFacts:
    motifs: list[Motif]  # motifs of the first move
    follow_up: list[Motif]  # motifs of the mover's 2nd move in the line
    material_gain: int  # for the side making the first move
    ends_in_mate: bool
    back_rank: bool


def line_facts(board: chess.Board, pv: list[chess.Move], horizon: int = 6) -> LineFacts:
    me = board.turn
    if not pv or pv[0] not in board.legal_moves:
        return LineFacts([], [], 0, False, False)
    first = move_motifs(board, pv[0])
    start = material(board, me)
    b = board.copy(stack=False)
    end = min(len(pv), horizon)
    if end % 2 == 1 and end < len(pv):
        end += 1  # let the opponent recapture
    follow: list[Motif] = []
    mate = back_rank = False
    for i, mv in enumerate(pv[:end]):
        if mv not in b.legal_moves:
            break
        if i == 2:
            follow = move_motifs(b, mv)
        b.push(mv)
        if b.is_checkmate():
            mate = True
            back_rank = _is_back_rank_mate(b)
            break
    return LineFacts(first, follow, material(b, me) - start, mate, back_rank)
