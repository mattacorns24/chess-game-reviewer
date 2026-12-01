"""Two-pass Stockfish analysis of a whole game.

Pass 1 (fast): every position, short time limit, MultiPV 2.
Pass 2 (deep): positions around critical plies, deeper search, MultiPV 3.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

import chess
import chess.engine
import chess.pgn

from . import classify as cl
from .classify import Label


@dataclass
class Line:
    cp_white: int  # score from White's point of view
    moves: list[chess.Move]
    mate: int | None = None  # mate in N from White's POV (+ = White mates)


@dataclass
class PositionEval:
    depth: int
    lines: list[Line]  # best first

    @property
    def cp_white(self) -> int:
        return self.lines[0].cp_white if self.lines else 0


@dataclass
class PlyAnalysis:
    ply: int  # 0-based half-move index
    move_number: int
    color: chess.Color
    move: chess.Move
    san: str
    fen_before: str
    fen_after: str
    cp_before: int  # White POV, best play
    cp_after: int  # White POV, after played move
    best_move: chess.Move | None
    best_san: str | None
    best_pv_san: list[str]
    alt_lines: list[tuple[str, int, list[str]]]  # (first SAN, cp white, pv SAN) for lines 2..n
    played_pv_san: list[str]  # engine's best continuation after the played move
    win_before: float  # mover POV
    win_after: float  # mover POV
    accuracy: float
    label: Label
    sacrifice: bool
    clock: float | None = None
    deep: bool = False
    mate_before: int | None = None  # White POV
    mate_after: int | None = None
    best_pv: list[chess.Move] = field(default_factory=list)
    played_pv: list[chess.Move] = field(default_factory=list)  # opponent's best reply line

    @property
    def win_loss(self) -> float:
        return max(0.0, self.win_before - self.win_after)

    @property
    def mover(self) -> str:
        return "White" if self.color == chess.WHITE else "Black"

    @property
    def move_label(self) -> str:
        dots = "." if self.color == chess.WHITE else "..."
        return f"{self.move_number}{dots} {self.san}"


@dataclass
class GameAnalysis:
    headers: dict[str, str]
    plies: list[PlyAnalysis] = field(default_factory=list)
    accuracy_white: float | None = None
    accuracy_black: float | None = None

    def label_counts(self, color: chess.Color) -> dict[Label, int]:
        """How many of each label one side earned, in Label order (Brilliant first, Blunder last)."""
        counts = {lab: 0 for lab in Label}
        for p in self.plies:
            if p.color == color:
                counts[p.label] += 1
        return counts

    def critical(self) -> list[PlyAnalysis]:
        return [p for p in self.plies if p.label.is_error or p.label in (Label.BRILLIANT, Label.GREAT)]


ProgressFn = Callable[[str, int, int], None]  # (phase, done, total)


@dataclass
class AnalysisSettings:
    fast_time: float = 0.3
    fast_multipv: int = 2
    deep_depth: int = 22
    deep_time: float = 2.0  # cap per deep position (seconds)
    deep_multipv: int = 3
    deep_threshold: float = cl.INACCURACY_LOSS  # win% loss that triggers deep pass
    verify_time: float = 3.0  # single-PV recheck for inconsistent best-move evals
    verify_gap: float = 8.0  # win% gap that counts as inconsistent
    pv_len: int = 8


def _terminal_eval(board: chess.Board) -> PositionEval | None:
    if board.is_checkmate():
        # side to move is mated
        cp = -cl.MATE_CP if board.turn == chess.WHITE else cl.MATE_CP
        return PositionEval(depth=999, lines=[Line(cp, [], mate=0)])
    if board.is_game_over(claim_draw=False):
        return PositionEval(depth=999, lines=[Line(0, [])])
    return None


def _evaluate(
    engine: chess.engine.SimpleEngine,
    board: chess.Board,
    limit: chess.engine.Limit,
    multipv: int,
) -> PositionEval:
    if (t := _terminal_eval(board)) is not None:
        return t
    multipv = max(1, min(multipv, board.legal_moves.count()))
    infos = engine.analyse(board, limit, multipv=multipv)
    if isinstance(infos, dict):
        infos = [infos]
    lines: list[Line] = []
    depth = 0
    for info in infos:
        if "score" not in info:
            continue
        white = info["score"].white()
        lines.append(Line(cl.score_to_cp(white), list(info.get("pv", [])), white.mate()))
        depth = max(depth, info.get("depth", 0))
    if not lines:
        lines = [Line(0, [])]
    return PositionEval(depth=depth, lines=lines)


def _merge_top(old: PositionEval, single: PositionEval) -> PositionEval:
    """Put the single-PV result first, keep other MultiPV lines as alternatives."""
    top = single.lines[0]
    rest = [ln for ln in old.lines if not (ln.moves and top.moves and ln.moves[0] == top.moves[0])]
    return PositionEval(depth=max(old.depth, single.depth), lines=[top] + rest)


def _pv_to_san(board: chess.Board, moves: list[chess.Move], max_len: int) -> list[str]:
    b = board.copy(stack=False)
    out: list[str] = []
    for m in moves[:max_len]:
        if m not in b.legal_moves:
            break
        out.append(b.san(m))
        b.push(m)
    return out


def _mover_win(cp_white: int, color: chess.Color) -> float:
    return cl.win_percent(cp_white if color == chess.WHITE else -cp_white)


def analyze_game(
    game: chess.pgn.Game,
    engine: chess.engine.SimpleEngine,
    settings: AnalysisSettings | None = None,
    progress: ProgressFn | None = None,
    book_plies: set[int] | None = None,
) -> GameAnalysis:
    s = settings or AnalysisSettings()
    book_plies = book_plies or set()

    # Collect positions & moves
    boards: list[chess.Board] = []
    moves: list[chess.Move] = []
    clocks: list[float | None] = []
    board = game.board()
    boards.append(board.copy())
    for node in game.mainline():
        moves.append(node.move)
        clocks.append(node.clock())
        board.push(node.move)
        boards.append(board.copy())

    n_pos = len(boards)
    evals: list[PositionEval | None] = [None] * n_pos

    # ---- Pass 1: fast
    fast_limit = chess.engine.Limit(time=s.fast_time, depth=s.deep_depth)  # deep_depth caps every pass
    for i, b in enumerate(boards):
        evals[i] = _evaluate(engine, b, fast_limit, s.fast_multipv)
        if progress:
            progress("fast", i + 1, n_pos)

    # ---- Pick critical plies
    critical: set[int] = set()
    for i, mv in enumerate(moves):
        color = boards[i].turn
        wb = _mover_win(evals[i].cp_white, color)
        wa = _mover_win(evals[i + 1].cp_white, color)
        played_best = bool(evals[i].lines[0].moves) and evals[i].lines[0].moves[0] == mv
        if wb - wa >= s.deep_threshold or (
            played_best and cl.is_sacrifice(boards[i], mv)
        ):
            critical.add(i)

    # ---- Pass 2: deep on positions before & after each critical ply
    deep_positions = sorted({p for i in critical for p in (i, i + 1)})
    deep_limit = chess.engine.Limit(depth=s.deep_depth, time=s.deep_time)
    for k, p in enumerate(deep_positions):
        e = _evaluate(engine, boards[p], deep_limit, s.deep_multipv)
        if e.depth >= evals[p].depth:
            evals[p] = e
        if progress:
            progress("deep", k + 1, len(deep_positions))

    # ---- Pass 3: verify. If the engine's own top move leads to a position it
    # rates much worse, one of the two searches was too shallow. Re-search both
    # with a single PV (stronger than MultiPV) and merge.
    verify_positions: set[int] = set()
    for i, mv in enumerate(moves):
        top = evals[i].lines[0]
        if not top.moves or top.moves[0] != mv:
            continue
        color = boards[i].turn
        if abs(_mover_win(evals[i].cp_white, color) - _mover_win(evals[i + 1].cp_white, color)) >= s.verify_gap:
            verify_positions.update((i, i + 1))
    verify_limit = chess.engine.Limit(time=s.verify_time, depth=s.deep_depth)
    for k, p in enumerate(sorted(verify_positions)):
        single = _evaluate(engine, boards[p], verify_limit, 1)
        evals[p] = _merge_top(evals[p], single)
        if progress:
            progress("verify", k + 1, len(verify_positions))

    # ---- Build per-ply records
    result = GameAnalysis(headers=dict(game.headers))
    acc = {chess.WHITE: [], chess.BLACK: []}
    for i, mv in enumerate(moves):
        b = boards[i]
        color = b.turn
        before, after = evals[i], evals[i + 1]
        best_line = before.lines[0]
        best_move = best_line.moves[0] if best_line.moves else None
        played_is_best = best_move == mv

        wb = _mover_win(before.cp_white, color)
        wa = _mover_win(after.cp_white, color)
        # Consistency: the position after the move was searched one ply deeper
        # along that line, so trust it when the played move is the engine's pick.
        # And the best move can never be worse than the move actually played.
        if played_is_best or wa > wb:
            wb = wa

        second = None
        if len(before.lines) > 1:
            second = _mover_win(before.lines[1].cp_white, color)

        sac = cl.is_sacrifice(b, mv)
        label = cl.classify(
            win_before=wb,
            win_after=wa,
            played_is_best=played_is_best,
            second_best_win=second,
            sacrifice=sac,
            in_book=i in book_plies,
        )

        alts = []
        for ln in before.lines[1:]:
            if ln.moves:
                alts.append((b.san(ln.moves[0]), ln.cp_white, _pv_to_san(b, ln.moves, s.pv_len)))

        move_acc = cl.move_accuracy(wb, wa)
        acc[color].append(move_acc)

        result.plies.append(
            PlyAnalysis(
                ply=i,
                move_number=b.fullmove_number,
                color=color,
                move=mv,
                san=b.san(mv),
                fen_before=b.fen(),
                fen_after=boards[i + 1].fen(),
                cp_before=before.cp_white,
                cp_after=after.cp_white,
                best_move=best_move,
                best_san=b.san(best_move) if best_move else None,
                best_pv_san=_pv_to_san(b, best_line.moves, s.pv_len),
                alt_lines=alts,
                played_pv_san=_pv_to_san(boards[i + 1], after.lines[0].moves, s.pv_len),
                win_before=wb,
                win_after=wa,
                accuracy=move_acc,
                label=label,
                sacrifice=sac,
                clock=clocks[i],
                deep=i in critical,
                mate_before=best_line.mate,
                mate_after=after.lines[0].mate,
                best_pv=list(best_line.moves),
                played_pv=list(after.lines[0].moves),
            )
        )

    result.accuracy_white = cl.game_accuracy(acc[chess.WHITE])
    result.accuracy_black = cl.game_accuracy(acc[chess.BLACK])
    return result
