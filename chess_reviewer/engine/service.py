"""A long-lived Stockfish instance for interactive use (play-outs, chat tools).

Thread-safe: every call takes a lock, so the UI's eval worker and the chat
worker can share one engine process.
"""
from __future__ import annotations

import threading
from dataclasses import dataclass

import chess
import chess.engine

from . import classify as cl
from . import motifs as mo
from .facts import fmt_eval, numbered_line
from .stockfish import open_engine


@dataclass
class QuickEval:
    cp_white: int
    mate_white: int | None
    pv: list[chess.Move]
    depth: int

    def text(self) -> str:
        return fmt_eval(self.cp_white, self.mate_white)


class EngineService:
    def __init__(self, path: str | None = None):
        self._path = path
        self._engine: chess.engine.SimpleEngine | None = None
        self._lock = threading.Lock()

    def _get(self) -> chess.engine.SimpleEngine:
        if self._engine is None:
            self._engine = open_engine(self._path, hash_mb=128)
        return self._engine

    def close(self) -> None:
        with self._lock:
            if self._engine is not None:
                try:
                    self._engine.quit()
                except Exception:  # noqa: BLE001
                    pass
                self._engine = None

    def analyse(self, board: chess.Board, seconds: float = 0.8, multipv: int = 1) -> list[QuickEval]:
        if board.is_game_over():
            if board.is_checkmate():
                cp = -cl.MATE_CP if board.turn == chess.WHITE else cl.MATE_CP
                return [QuickEval(cp, 0, [], 0)]
            return [QuickEval(0, None, [], 0)]
        multipv = max(1, min(multipv, board.legal_moves.count()))
        with self._lock:
            infos = self._get().analyse(board, chess.engine.Limit(time=seconds), multipv=multipv)
        if isinstance(infos, dict):
            infos = [infos]
        out = []
        for i in infos:
            w = i["score"].white()
            out.append(QuickEval(cl.score_to_cp(w), w.mate(), list(i.get("pv", [])), i.get("depth", 0)))
        return out

    # ------------------------------------------------------------------ chat tools
    def evaluate_move(self, board: chess.Board, san: str, seconds: float = 1.0) -> dict:
        """Judge a candidate move in `board`. Returns engine-grounded facts."""
        try:
            move = board.parse_san(san)
        except ValueError:
            legal = sorted(board.san(m) for m in board.legal_moves)
            return {"legal": False, "error": f"{san} is not a legal move here",
                    "side_to_move": mo.side_name(board.turn), "legal_moves": legal}
        me = board.turn
        best = self.analyse(board, seconds, multipv=1)[0]
        after = board.copy(stack=False)
        after.push(move)
        reply = self.analyse(after, seconds, multipv=1)[0]

        def mover_win(cp: int) -> float:
            return cl.win_percent(cp if me == chess.WHITE else -cp)

        wb, wa = mover_win(best.cp_white), mover_win(reply.cp_white)
        best_move = best.pv[0] if best.pv else None
        is_best = best_move == move
        if is_best or wa > wb:
            wb = wa
        label = cl.classify(win_before=wb, win_after=wa, played_is_best=is_best,
                            second_best_win=None, sacrifice=cl.is_sacrifice(board, move))
        san_norm = board.san(move)
        facts = [m.text for m in mo.move_motifs(board, move)
                 if m.kind not in ("capture",)]
        refl = mo.line_facts(after, reply.pv) if reply.pv else None
        threats = []
        if refl:
            threats = [m.text for m in refl.motifs if m.kind not in ("capture", "check")]
            if refl.material_gain >= 1 and not refl.ends_in_mate:
                threats.append(f"after the best reply {mo.side_name(me)} loses {mo.material_words(refl.material_gain)}")
        return {
            "legal": True,
            "move": san_norm,
            "side_to_move": mo.side_name(me),
            "verdict": label.value,
            "eval_after_move": reply.text(),
            "eval_with_best_move": best.text(),
            "winning_chances_for_mover": f"{wa:.0f}% (best move: {wb:.0f}%)",
            "engine_best_move": board.san(best_move) if best_move else None,
            "best_line": numbered_line(board, best.pv, 8),
            "opponent_best_reply_line": numbered_line(after, reply.pv, 8),
            "move_features": facts,
            "problems_after_move": threats,
        }

    def top_lines(self, board: chess.Board, n: int = 3, seconds: float = 1.5) -> dict:
        evals = self.analyse(board, seconds, multipv=n)
        return {
            "side_to_move": mo.side_name(board.turn),
            "lines": [
                {"move": board.san(e.pv[0]) if e.pv else None, "eval": e.text(),
                 "line": numbered_line(board, e.pv, 8),
                 "features": [m.text for m in mo.move_motifs(board, e.pv[0])] if e.pv else []}
                for e in evals
            ],
        }
