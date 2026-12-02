"""Build an engine-verified fact sheet for one ply.

The agent (Claude or offline templates) may only talk about what is in here,
so every tactical claim is cross-checked against Stockfish's lines.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

import chess

from . import motifs as mo
from .analyzer import PlyAnalysis
from .classify import MATE_CP, Label

STRONG_KINDS = {"fork", "pin", "skewer", "discovered_check", "double_check",
                "discovered_attack", "mate", "back_rank_mate", "trapped", "sacrifice", "promotion"}


@dataclass
class FactSheet:
    move_label: str
    mover: str
    label: str
    played: str
    best: str | None
    phase: str
    eval_before: str  # White POV, best play
    eval_after: str  # White POV, after the played move
    win_before: float  # mover POV
    win_after: float
    win_loss: float
    best_line: list[str]
    refutation_line: list[str]  # opponent's best reply line after the played move
    alternatives: list[str] = field(default_factory=list)
    best_move_ideas: list[str] = field(default_factory=list)
    played_move_problems: list[str] = field(default_factory=list)
    played_move_positives: list[str] = field(default_factory=list)
    context: list[str] = field(default_factory=list)
    best_line_numbered: str = ""  # e.g. "13...Nxd7 14.Bxe7 Bxe7" (who moves is unambiguous)
    refutation_line_numbered: str = ""
    opening: str | None = None
    clock_seconds: float | None = None
    fen_before: str = ""
    # UI only (never sent to the LLM): the opponent's punishing line and the squares under attack.
    threat_line: list[str] = field(default_factory=list)  # UCI, opponent first
    threat_squares: list[int] = field(default_factory=list)

    @property
    def is_error(self) -> bool:
        return Label(self.label).is_error

    def to_dict(self) -> dict:
        return asdict(self)


def fmt_eval(cp: int, mate: int | None) -> str:
    if mate is not None:
        return "checkmate" if mate == 0 else f"mate in {abs(mate)} for {'White' if mate > 0 else 'Black'}"
    if abs(cp) >= MATE_CP - 1000:
        return "forced mate"
    return f"{cp / 100:+.2f}"


def numbered_line(board: chess.Board, moves: list[chess.Move], max_len: int = 8) -> str:
    b = board.copy(stack=False)
    out = []
    for i, m in enumerate(moves[:max_len]):
        if m not in b.legal_moves:
            break
        if b.turn == chess.WHITE:
            out.append(f"{b.fullmove_number}.{b.san(m)}")
        else:
            out.append(f"{b.fullmove_number}...{b.san(m)}" if i == 0 else b.san(m))
        b.push(m)
    return " ".join(out)


def game_phase(board: chess.Board) -> str:
    non_pawn = sum(
        mo.VAL[p.piece_type]
        for p in board.piece_map().values()
        if p.piece_type not in (chess.PAWN, chess.KING)
    )
    if board.fullmove_number <= 10 and non_pawn >= 52:
        return "opening"
    if non_pawn <= 26:
        return "endgame"
    return "middlegame"


def _mover_mate(mate_white: int | None, color: chess.Color) -> int | None:
    if mate_white is None:
        return None
    return mate_white if color == chess.WHITE else -mate_white


def _strong(ms: list[mo.Motif]) -> list[mo.Motif]:
    return [m for m in ms if m.kind in STRONG_KINDS]


def build_fact_sheet(
    ply: PlyAnalysis,
    prev: PlyAnalysis | None = None,
    opening: str | None = None,
) -> FactSheet:
    before = chess.Board(ply.fen_before)
    after = chess.Board(ply.fen_after)
    me = ply.color
    me_name, opp_name = mo.side_name(me), mo.side_name(not me)

    fs = FactSheet(
        move_label=ply.move_label,
        mover=me_name,
        label=ply.label.value,
        played=ply.san,
        best=ply.best_san,
        phase=game_phase(before),
        eval_before=fmt_eval(ply.cp_before, ply.mate_before),
        eval_after=fmt_eval(ply.cp_after, ply.mate_after),
        win_before=round(ply.win_before, 1),
        win_after=round(ply.win_after, 1),
        win_loss=round(ply.win_loss, 1),
        best_line=ply.best_pv_san,
        refutation_line=ply.played_pv_san,
        alternatives=[f"{san} ({cp / 100:+.2f})" for san, cp, _ in ply.alt_lines],
        opening=opening,
        clock_seconds=ply.clock,
        fen_before=ply.fen_before,
    )

    played_is_best = ply.best_move == ply.move
    fs.best_line_numbered = numbered_line(before, ply.best_pv)
    fs.refutation_line_numbered = numbered_line(after, ply.played_pv)

    # ---------------------------------------------------------- best move idea
    if ply.best_pv:
        lf = mo.line_facts(before, ply.best_pv)
        mate_in = _mover_mate(ply.mate_before, me)
        if mate_in and mate_in > 0:
            fs.best_move_ideas.append(f"{ply.best_san} starts a forced mate in {mate_in}")
            if lf.back_rank:
                fs.best_move_ideas.append("the mate comes on the back rank")
        for m in _strong(lf.motifs):
            fs.best_move_ideas.append(m.text)
        if not lf.ends_in_mate and lf.material_gain >= 1:
            fs.best_move_ideas.append(
                f"the engine line wins {mo.material_words(lf.material_gain)} for {me_name}"
            )
        for m in _strong(lf.follow_up):
            if m.side == me:
                fs.best_move_ideas.append(f"follow-up idea: {m.text}")
        if not fs.best_move_ideas:
            caps = [m.text for m in lf.motifs if m.kind in ("capture", "check")]
            fs.best_move_ideas.extend(caps)

    # ---------------------------------------------------------- played move
    played_ms = mo.move_motifs(before, ply.move)
    if played_is_best or not ply.label.is_error:
        fs.played_move_positives.extend(m.text for m in _strong(played_ms) if m.side == me)

    if ply.label.is_error:
        refl = mo.line_facts(after, ply.played_pv) if ply.played_pv else None
        reply_san = ply.played_pv_san[0] if ply.played_pv_san else None
        fs.threat_line = [m.uci() for m in ply.played_pv[:4]]
        threat_squares: list[int] = []

        # allowed / missed mate
        mate_after = _mover_mate(ply.mate_after, me)
        mate_before = _mover_mate(ply.mate_before, me)
        if mate_after is not None and mate_after < 0:
            fs.played_move_problems.append(f"it allows {opp_name} a forced mate in {abs(mate_after)}")
        if mate_before and mate_before > 0 and not (mate_after and mate_after > 0):
            fs.played_move_problems.append(f"it misses a forced mate in {mate_before}")

        # pieces left en prise, confirmed by the engine's refutation
        loss = refl.material_gain if refl else 0  # opponent's gain on their reply line
        before_hanging = {sq for sq, _ in mo.hanging_pieces(before, me)}
        captured = before.piece_at(ply.move.to_square)
        captured_val = mo.VAL[captured.piece_type] if captured else 0
        for sq, gain in mo.hanging_pieces(after, me):
            if sq == ply.move.to_square and gain <= captured_val:
                continue  # just a trade: it already took something worth as much
            confirmed = (ply.played_pv and ply.played_pv[0].to_square == sq) or loss >= gain
            if not confirmed:
                continue
            what = mo.describe(after, sq)
            threat_squares.append(sq)
            if sq in before_hanging and sq != ply.move.to_square:
                fs.played_move_problems.append(f"it ignores the threat to the {what}")
            else:
                fs.played_move_problems.append(f"it leaves the {what} hanging")

        # refutation motifs
        if refl:
            for m in _strong(refl.motifs):
                fs.played_move_problems.append(f"{opp_name} can answer {reply_san}: {m.text}")
                # Motif squares lead with where the attacker lands; the arrow shows that already.
                threat_squares.extend(q for q in m.squares if q != ply.played_pv[0].to_square)
            if loss >= 1 and not refl.ends_in_mate:
                fs.played_move_problems.append(f"after the best reply {me_name} loses {mo.material_words(loss)}")

        fs.threat_squares = list(dict.fromkeys(threat_squares))  # hanging pieces + tactic targets

        if not fs.played_move_problems:
            fs.played_move_problems.append(
                f"it drops the evaluation from {fs.eval_before} to {fs.eval_after} "
                f"({me_name}'s winning chances {fs.win_before:.0f}% -> {fs.win_after:.0f}%)"
            )

    # ---------------------------------------------------------- context
    if prev is not None and prev.label in (Label.BLUNDER, Label.MISTAKE) and ply.label.is_error:
        fs.context.append(
            f"{opp_name}'s previous move {prev.san} was a {prev.label.value.lower()}; "
            f"{ply.best_san} would have punished it"
        )
    if ply.clock is not None and ply.clock < 30:
        fs.context.append(f"{me_name} had only {ply.clock:.0f}s left on the clock")
    return fs
