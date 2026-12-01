"""Background threads: network fetch, Stockfish analysis, Claude explanations.

The UI thread never blocks; workers report back through Qt signals.
"""
from __future__ import annotations

import traceback

import chess
import chess.pgn
from PySide6.QtCore import QThread, Signal

from ..agent.client import CoachAgent
from ..config import Settings
from ..engine.analyzer import AnalysisSettings, analyze_game
from ..engine.facts import FactSheet
from ..engine.stockfish import StockfishNotFound, open_engine
from ..sources import chesscom, lichess
from ..sources.models import SourceError

FETCHERS = {"chess.com": chesscom.fetch_recent, "lichess": lichess.fetch_recent}


class FetchWorker(QThread):
    done = Signal(list)
    failed = Signal(str)

    def __init__(self, platform: str, username: str, time_class: str | None, result: str | None, n: int = 20):
        super().__init__()
        self.platform, self.username = platform, username
        self.time_class, self.result, self.n = time_class, result, n

    def run(self) -> None:
        try:
            games = FETCHERS[self.platform](self.username, self.n, self.time_class, self.result)
            self.done.emit(games)
        except SourceError as e:
            self.failed.emit(str(e))
        except Exception as e:  # noqa: BLE001 - surface anything to the user
            traceback.print_exc()
            self.failed.emit(f"Unexpected error: {e}")


class _Cancelled(Exception):
    pass


class AnalysisWorker(QThread):
    progress = Signal(str, int, int)  # phase, done, total
    done = Signal(object)  # GameAnalysis
    failed = Signal(str)

    PHASES = {"fast": "Quick scan", "deep": "Deep look at critical moves", "verify": "Double-checking"}

    def __init__(self, game: chess.pgn.Game, settings: Settings):
        super().__init__()
        self.game, self.settings = game, settings
        self._cancel = False

    def cancel(self) -> None:
        self._cancel = True

    def _progress(self, phase: str, done: int, total: int) -> None:
        if self._cancel:
            raise _Cancelled
        self.progress.emit(self.PHASES.get(phase, phase), done, total)

    def run(self) -> None:
        s = self.settings
        a = AnalysisSettings(fast_time=s.fast_time, deep_depth=s.deep_depth, deep_time=s.deep_time)
        try:
            with open_engine(s.stockfish_path) as engine:
                ga = analyze_game(self.game, engine, a, self._progress)
            self.done.emit(ga)
        except _Cancelled:
            self.failed.emit("")
        except StockfishNotFound as e:
            self.failed.emit(str(e))
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            self.failed.emit(f"Analysis failed: {e}")


class ExplainWorker(QThread):
    chunk = Signal(str)
    done = Signal(object)  # Explanation
    failed = Signal(str)

    def __init__(self, agent: CoachAgent, fs: FactSheet, user_color: chess.Color | None):
        super().__init__()
        self.agent, self.fs, self.user_color = agent, fs, user_color

    def run(self) -> None:
        try:
            exp = self.agent.explain(self.fs, self.user_color, on_text=self.chunk.emit)
            self.done.emit(exp)
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            self.failed.emit(f"Coach error: {e}")


class EvalWorker(QThread):
    """Quick evaluation of a side-line position for the play-out mode."""

    done = Signal(int, object)  # request id, QuickEval
    failed = Signal(int, str)

    def __init__(self, service, board: chess.Board, req_id: int, seconds: float = 0.8):
        super().__init__()
        self.service, self.board, self.req_id, self.seconds = service, board.copy(), req_id, seconds

    def run(self) -> None:
        try:
            self.done.emit(self.req_id, self.service.analyse(self.board, self.seconds)[0])
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            self.failed.emit(self.req_id, str(e))


class ChatWorker(QThread):
    chunk = Signal(str)
    status = Signal(str)
    done = Signal(object)  # ChatReply
    failed = Signal(str)

    def __init__(self, chat, question: str, ctx):
        super().__init__()
        self.chat, self.question, self.ctx = chat, question, ctx

    def run(self) -> None:
        try:
            self.done.emit(self.chat.ask(self.question, self.ctx, on_text=self.chunk.emit,
                                         on_status=self.status.emit))
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            self.failed.emit(f"Chat error: {e}")
