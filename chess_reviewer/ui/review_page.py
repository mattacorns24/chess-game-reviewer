"""Review screen: board + nav + eval graph | header + move list + coach.

Two board modes:
- game mode: showing the position after move `pos` of the reviewed game
- side-line mode: the user moved a piece on the board; `variation` holds their
  moves from the game position `pos`, evaluated live by Stockfish.
"""
from __future__ import annotations

import chess
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (QHBoxLayout, QLabel, QPushButton, QSplitter, QVBoxLayout,
                               QWidget)

from ..agent.chat import ChatContext, CoachChat
from ..agent.client import CoachAgent
from ..config import Settings, has_api_key
from ..engine.analyzer import GameAnalysis, PlyAnalysis
from ..engine.facts import build_fact_sheet, fmt_eval, numbered_line
from ..engine.service import EngineService, QuickEval
from ..sources.models import GameSummary
from .board_widget import BoardWidget
from .coach_panel import CoachPanel
from .eval_graph import EvalGraph
from .move_list import MoveList
from .theme import LABEL_COLORS
from .workers import ChatWorker, EvalWorker, ExplainWorker


class ReviewPage(QWidget):
    backRequested = Signal()

    def __init__(self, settings: Settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.agent = CoachAgent(settings)
        self.engine = EngineService(settings.stockfish_path)
        self.chat = CoachChat(self.agent, self.engine)
        self.ga: GameAnalysis | None = None
        self.summary: GameSummary | None = None
        self.user_color: chess.Color | None = None
        self.pos = 0
        self.variation: list[chess.Move] = []
        self.var_eval: QuickEval | None = None
        self._eval_req = 0
        self._eval_workers: list[EvalWorker] = []
        self.cache: dict[tuple[int, str], tuple[str, list[str]]] = {}
        self.worker = None  # ExplainWorker | ChatWorker (one coach request at a time)
        self.pending: int | None = None  # ply queued while a worker runs
        self.last_shown: tuple[int, str] | None = None
        self._cost_at_load = 0.0

        # ---- left: board + nav + graph
        self.board = BoardWidget()
        self.board.moveMade.connect(self._board_move)
        self.status = QLabel("")
        self.status.setTextFormat(Qt.RichText)
        self.status.setWordWrap(True)
        nav = QHBoxLayout()
        self.btns = {}
        for key, text, tip in [("first", "⏮", "Start (Home)"), ("prev", "◀", "Previous / undo side-line move (←)"),
                               ("next", "▶", "Next (→)"), ("last", "⏭", "End (End)"),
                               ("flip", "⇅", "Flip board (F)")]:
            b = QPushButton(text)
            b.setToolTip(tip)
            b.setFixedWidth(48)
            nav.addWidget(b)
            self.btns[key] = b
        self.engine_btn = QPushButton("Engine move")
        self.engine_btn.setToolTip("Play Stockfish's best move from this position as a side line (E)")
        self.return_btn = QPushButton("↩ Back to game")
        self.return_btn.setToolTip("Leave the side line (Esc)")
        self.return_btn.setVisible(False)
        nav.addSpacing(8)
        nav.addWidget(self.engine_btn)
        nav.addWidget(self.return_btn)
        nav.addStretch(1)
        self.back = QPushButton("← New game")
        nav.addWidget(self.back)
        self.graph = EvalGraph()

        left = QWidget()
        ll = QVBoxLayout(left)
        ll.addWidget(self.board, 1)
        ll.addWidget(self.status)
        ll.addLayout(nav)
        ll.addWidget(self.graph)

        # ---- right: header, moves, coach
        self.header = QLabel("")
        self.header.setTextFormat(Qt.RichText)
        self.header.setWordWrap(True)
        self.moves = MoveList()
        self.coach = CoachPanel(settings.persona)
        rsplit = QSplitter(Qt.Vertical)
        rsplit.addWidget(self.moves)
        rsplit.addWidget(self.coach)
        rsplit.setSizes([240, 440])
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.addWidget(self.header)
        rl.addWidget(rsplit, 1)

        split = QSplitter(Qt.Horizontal)
        split.addWidget(left)
        split.addWidget(right)
        split.setSizes([620, 520])
        lay = QHBoxLayout(self)
        lay.addWidget(split)

        # ---- wiring
        self.btns["first"].clicked.connect(lambda: self.go(0))
        self.btns["prev"].clicked.connect(self.step_back)
        self.btns["next"].clicked.connect(self.step_forward)
        self.btns["last"].clicked.connect(lambda: self.go(self._n))
        self.btns["flip"].clicked.connect(self.flip)
        self.engine_btn.clicked.connect(self.engine_move)
        self.return_btn.clicked.connect(self.leave_variation)
        self.back.clicked.connect(self.backRequested)
        self.moves.posSelected.connect(lambda p: self.go(p, explain=True))
        self.graph.posSelected.connect(lambda p: self.go(p, explain=True))
        self.coach.askClicked.connect(self.ask_current)
        self.coach.personaChanged.connect(self._persona_changed)
        self.coach.questionAsked.connect(self.ask_question)
        for seq, fn in [(Qt.Key_Left, self.step_back), (Qt.Key_Right, self.step_forward),
                        (Qt.Key_Home, lambda: self.go(0)), (Qt.Key_End, lambda: self.go(self._n)),
                        (Qt.Key_F, self.flip), (Qt.Key_E, self.engine_move),
                        (Qt.Key_Escape, self.leave_variation)]:
            sc = QShortcut(QKeySequence(seq), self, activated=fn)
            sc.setContext(Qt.WidgetWithChildrenShortcut)

    # ------------------------------------------------------------------ data
    @property
    def _n(self) -> int:
        return len(self.ga.plies) if self.ga else 0

    @property
    def exploring(self) -> bool:
        return bool(self.variation)

    def shutdown(self) -> None:
        for w in list(self._eval_workers):
            w.wait(3000)
        if self.worker is not None:
            self.worker.wait(10000)
        self.engine.close()

    def load(self, ga: GameAnalysis, summary: GameSummary | None, user_color: chess.Color | None) -> None:
        self.ga, self.summary, self.user_color = ga, summary, user_color
        self.cache.clear()
        self.pending = None
        self.last_shown = None
        self.variation = []
        self.var_eval = None
        self.chat.reset()
        self._cost_at_load = self.agent.usage.cost_usd
        self.agent.recent_phrases.clear()
        self.board.orientation = user_color if user_color is not None else chess.WHITE
        self.moves.set_analysis(ga)
        self.graph.set_analysis(ga)
        self.coach.clear()
        self._render_header()
        self._update_cost()
        self.go(0)
        intro = ("Click a move for the coach's take, or type a question below. "
                 "Move pieces on the board to try your own ideas; ← undoes, Esc returns to the game.")
        if not has_api_key():
            intro += " (No ANTHROPIC_API_KEY found: explanations are offline and chat is disabled.)"
        self.coach.status.setText(intro)

    def _render_header(self) -> None:
        h = self.ga.headers

        def side(color_name: str, acc: float | None, color: chess.Color) -> str:
            name = h.get(color_name, "?")
            elo = h.get(f"{color_name}Elo", "")
            if self.summary:
                name = self.summary.white if color == chess.WHITE else self.summary.black
                r = self.summary.white_rating if color == chess.WHITE else self.summary.black_rating
                elo = str(r) if r else ""
            you = " <span style='color:#81b64c'>(you)</span>" if self.user_color == color else ""
            acc_s = f" · accuracy <b>{acc:.1f}%</b>" if acc is not None else ""
            return f"{'⚪' if color == chess.WHITE else '⚫'} <b>{name}</b> {elo}{you}{acc_s}"

        extra = []
        if self.summary:
            extra = [self.summary.time_control if self.summary.time_control != "?" else "",
                     self.summary.opening]
        elif h.get("Opening"):
            extra = [h["Opening"]]
        self.header.setText(
            f"{side('White', self.ga.accuracy_white, chess.WHITE)}<br>"
            f"{side('Black', self.ga.accuracy_black, chess.BLACK)}<br>"
            f"<span style='color:#8b8987'>{h.get('Result', '')} · {' · '.join(e for e in extra if e)}</span>"
        )

    def game_board(self, pos: int | None = None) -> chess.Board:
        pos = self.pos if pos is None else pos
        if not self.ga or not self.ga.plies:
            return chess.Board()
        if pos == 0:
            return chess.Board(self.ga.plies[0].fen_before)
        return chess.Board(self.ga.plies[pos - 1].fen_after)

    def current_board(self) -> chess.Board:
        b = self.game_board()
        for m in self.variation:
            b.push(m)
        return b

    # ------------------------------------------------------------------ navigation
    def flip(self) -> None:
        self.board.orientation = not self.board.orientation
        self._refresh()

    def step_back(self) -> None:
        if self.exploring:
            self.variation.pop()
            self._after_variation_change()
        else:
            self.go(self.pos - 1)

    def step_forward(self) -> None:
        if not self.exploring:
            self.go(self.pos + 1)

    def go(self, pos: int, explain: bool = False) -> None:
        if not self.ga:
            return
        self.variation = []
        self.var_eval = None
        self.pos = max(0, min(self._n, pos))
        self._refresh()
        if explain and self.pos > 0:
            self.explain(self.ga.plies[self.pos - 1])

    def _refresh(self) -> None:
        if not self.ga:
            return
        self.return_btn.setVisible(self.exploring)
        if self.exploring:
            b = self.current_board()
            best = self.var_eval.pv[0] if self.var_eval and self.var_eval.pv else None
            self.board.set_position(b, self.variation[-1], best)
            self.status.setText(self._variation_html())
            self.moves.select_ply(self.pos - 1 if self.pos > 0 else None)
            self.graph.set_cursor(self.pos)
            return
        ply = self.ga.plies[self.pos - 1] if self.pos > 0 else None
        if ply is None:
            self.board.set_position(self.game_board())
            self.status.setText("<span style='color:#8b8987'>Starting position. Move a piece to explore.</span>")
        else:
            self.board.set_position(chess.Board(ply.fen_after), ply.move, ply.best_move)
            self.status.setText(self._status_html(ply))
        self.moves.select_ply(ply.ply if ply else None)
        self.graph.set_cursor(self.pos)

    def _status_html(self, p: PlyAnalysis) -> str:
        color = LABEL_COLORS.get(p.label, "#ccc")
        s = f"<b>{p.move_label}</b> <span style='color:{color}; font-weight:600'>{p.label.value}</span>"
        if p.best_san and p.best_san != p.san:
            s += f" · best was <b>{p.best_san}</b> <span style='color:#3f9c35'>(green arrow)</span>"
        s += f" · eval {fmt_eval(p.cp_after, p.mate_after)}"
        return s

    def _variation_html(self) -> str:
        line = numbered_line(self.game_board(), self.variation, max_len=40)
        s = f"<span style='color:#8bb7e0; font-weight:600'>Side line:</span> {line}"
        b = self.current_board()
        if b.is_checkmate():
            return s + " · <b>checkmate</b>"
        if b.is_game_over():
            return s + " · <b>draw</b>"
        if self.var_eval is None:
            return s + " · <span style='color:#8b8987'>evaluating…</span>"
        s += f" · eval <b>{self.var_eval.text()}</b>"
        if self.var_eval.pv:
            s += f" · engine likes <b>{b.san(self.var_eval.pv[0])}</b> <span style='color:#3f9c35'>(green arrow)</span>"
        return s

    # ------------------------------------------------------------------ side lines
    def _board_move(self, move: chess.Move) -> None:
        if not self.ga:
            return
        if not self.exploring and self.pos < self._n and self.ga.plies[self.pos].move == move:
            self.go(self.pos + 1)  # the user replayed the game move
            return
        self.variation.append(move)
        self._after_variation_change()

    def leave_variation(self) -> None:
        if self.exploring:
            self.go(self.pos)

    def engine_move(self) -> None:
        if not self.ga:
            return
        if self.exploring:
            if self.var_eval and self.var_eval.pv:
                self.variation.append(self.var_eval.pv[0])
                self._after_variation_change()
            return
        if self.pos < self._n:
            best = self.ga.plies[self.pos].best_move
            if best is not None:
                self._board_move(best)

    def _after_variation_change(self) -> None:
        self.var_eval = None
        self._refresh()
        if self.exploring and not self.current_board().is_game_over():
            self._eval_req += 1
            w = EvalWorker(self.engine, self.current_board(), self._eval_req)
            w.done.connect(self._eval_done)
            w.finished.connect(lambda w=w: self._eval_workers.remove(w) if w in self._eval_workers else None)
            self._eval_workers.append(w)
            w.start()

    def _eval_done(self, req_id: int, ev: QuickEval) -> None:
        if req_id == self._eval_req and self.exploring:
            self.var_eval = ev
            self._refresh()

    # ------------------------------------------------------------------ coach: explanations
    def _busy(self) -> bool:
        return self.worker is not None and self.worker.isRunning()

    def ask_current(self) -> None:
        if self.ga and self.pos > 0 and not self.exploring:
            self.explain(self.ga.plies[self.pos - 1])

    def explain(self, ply: PlyAnalysis) -> None:
        heading = f"{ply.move_label} — {ply.label.value}"
        key = (ply.ply, self.agent.persona.id)
        if key in self.cache:
            if self.last_shown != key:
                text, _warnings = self.cache[key]
                self.coach.entry(heading, ply.label, text)
                self.last_shown = key
            return
        if self._busy():
            self.pending = ply.ply  # run after the current request finishes
            return
        prev = self.ga.plies[ply.ply - 1] if ply.ply > 0 else None
        fs = build_fact_sheet(ply, prev=prev, opening=self.summary.opening if self.summary else None)
        self.coach.begin_entry(heading, ply.label)
        self.coach.set_busy(True)
        w = ExplainWorker(self.agent, fs, self.user_color)
        w.chunk.connect(self.coach.append)
        w.done.connect(lambda exp, k=key: self._explained(k, exp))
        w.failed.connect(lambda msg: self.coach.end_entry([msg]))
        w.finished.connect(self._worker_finished)
        self.worker = w
        w.start()

    def _explained(self, key, exp) -> None:
        self.cache[key] = (exp.text, exp.warnings)
        self.last_shown = key
        self.coach.end_entry([w for w in exp.warnings if not w.startswith("offline")])
        self._update_cost()

    def _worker_finished(self) -> None:
        self.coach.set_busy(False)
        self.worker = None
        if self.pending is not None and self.ga:
            ply = self.ga.plies[self.pending]
            self.pending = None
            self.explain(ply)

    # ------------------------------------------------------------------ coach: chat
    def _chat_context(self) -> ChatContext:
        moves = [p.move for p in self.ga.plies[: self.pos]] + list(self.variation)
        start = chess.Board(self.ga.plies[0].fen_before) if self.ga.plies else chess.Board()
        tail = 10
        b = start.copy()
        for m in moves[:-tail] if len(moves) > tail else []:
            b.push(m)
        recent = numbered_line(b, moves[-tail:], max_len=tail)
        fs = None
        note = ""
        if self.exploring:
            note = ("The player is exploring a side line that was NOT played in the game: "
                    f"{numbered_line(self.game_board(), self.variation, max_len=40)}")
        elif self.pos > 0:
            ply = self.ga.plies[self.pos - 1]
            prev = self.ga.plies[ply.ply - 1] if ply.ply > 0 else None
            fs = build_fact_sheet(ply, prev=prev)
        return ChatContext(board=self.current_board(), recent_moves=recent,
                           user_color=self.user_color, fact_sheet=fs, note=note)

    def ask_question(self, question: str) -> None:
        if not self.ga or self._busy():
            return
        self.coach.question_entry(question)
        self.coach.set_busy(True)
        self.last_shown = None
        w = ChatWorker(self.chat, question, self._chat_context())
        w.chunk.connect(self.coach.append)
        w.status.connect(self.coach.note)
        w.done.connect(self._chat_done)
        w.failed.connect(lambda msg: self.coach.end_entry([msg]))
        w.finished.connect(self._worker_finished)
        self.worker = w
        w.start()

    def _chat_done(self, reply) -> None:
        self.coach.end_entry([w for w in reply.warnings if w != "offline"])
        self._update_cost()

    # ------------------------------------------------------------------ misc
    def _persona_changed(self, pid: str) -> None:
        self.agent.set_persona(pid)
        self.settings.persona = pid
        self.settings.save()

    def _update_cost(self) -> None:
        spent = self.agent.usage.cost_usd - self._cost_at_load
        model = self.settings.model.replace("claude-", "")
        mode = model if self.agent.online else "offline"
        self.coach.title.setText(f"<b>Coach</b> <span style='color:#8b8987'>· {mode} · ${spent:.3f} this game</span>")
