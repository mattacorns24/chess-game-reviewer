"""Live Stockfish analysis for the eval bar.

Runs its own engine process (separate from EngineService, which serves the chat tools), so a
long search never blocks the coach. Each new position cancels the previous search.
"""
from __future__ import annotations

import os
import threading

import chess
import chess.engine
from PySide6.QtCore import QThread, Signal

from ..engine import classify as cl
from ..engine.service import QuickEval
from ..engine.stockfish import open_engine


class LiveAnalyzer(QThread):
    update = Signal(int, object)  # request id, QuickEval (emitted once per new depth)
    done = Signal(int)  # request id: search reached the depth cap (or the game is over)
    failed = Signal(str)

    def __init__(self, stockfish_path: str | None = None, parent=None):
        super().__init__(parent)
        self._path = stockfish_path
        self._cond = threading.Condition()
        self._request: tuple[int, chess.Board, int] | None = None
        self._current: chess.engine.SimpleAnalysisResult | None = None
        self._quit = False

    # ------------------------------------------------------------------ UI thread
    def set_position(self, board: chess.Board, req_id: int, max_depth: int) -> None:
        with self._cond:
            self._request = (req_id, board.copy(stack=False), max(1, int(max_depth)))
            if self._current is not None:
                self._current.stop()  # thread-safe; makes the running search return promptly
            self._cond.notify()
        if not self.isRunning():
            self.start()

    def shutdown(self) -> None:
        with self._cond:
            self._quit = True
            self._request = None
            if self._current is not None:
                self._current.stop()
            self._cond.notify()
        self.wait(5000)

    # ------------------------------------------------------------------ worker thread
    def run(self) -> None:
        engine = None
        try:
            while True:
                with self._cond:
                    while self._request is None and not self._quit:
                        self._cond.wait()
                    if self._quit:
                        return
                    req_id, board, cap = self._request
                    self._request = None
                if board.is_game_over():
                    cp = 0
                    if board.is_checkmate():
                        cp = -cl.MATE_CP if board.turn == chess.WHITE else cl.MATE_CP
                    self.update.emit(req_id, QuickEval(cp, 0 if board.is_checkmate() else None, [], 0))
                    self.done.emit(req_id)
                    continue
                if engine is None:
                    engine = open_engine(self._path, threads=max(1, (os.cpu_count() or 2) // 2), hash_mb=128)
                self._search(engine, board, req_id, cap)
        except Exception as e:  # noqa: BLE001  (engine missing or crashed)
            self.failed.emit(str(e))
        finally:
            if engine is not None:
                try:
                    engine.quit()
                except Exception:  # noqa: BLE001
                    pass

    def _search(self, engine: chess.engine.SimpleEngine, board: chess.Board, req_id: int, cap: int) -> None:
        last_depth = 0
        superseded = False
        with engine.analysis(board, chess.engine.Limit(depth=cap)) as analysis:
            with self._cond:
                self._current = analysis
                superseded = self._request is not None or self._quit
            if superseded:
                analysis.stop()
            for info in analysis:
                with self._cond:
                    if self._request is not None or self._quit:
                        superseded = True
                        break
                depth = info.get("depth", 0)
                if "score" not in info or not info.get("pv") or depth <= last_depth:
                    continue
                last_depth = depth
                w = info["score"].white()
                self.update.emit(req_id, QuickEval(cl.score_to_cp(w), w.mate(), list(info["pv"]), depth))
            with self._cond:
                self._current = None
        if not superseded:
            self.done.emit(req_id)
