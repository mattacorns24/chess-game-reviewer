"""Review screen: top bar (players, accuracy) | board + nav + eval graph | moves + coach.

Two board modes:
- game mode: showing the position after move `pos` of the reviewed game
- side-line mode: the user moved a piece on the board; `variation` holds their
  moves from the game position `pos`.

Every position (game or side line) is analysed live for the eval bar. The coach explains only
when asked (button or X), and keeps one thread per position so the card matches the board.
"""
from __future__ import annotations

import chess
from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QPushButton, QSplitter, QToolButton,
                               QVBoxLayout, QWidget)

from ..agent.chat import ChatContext, CoachChat
from ..agent.client import CoachAgent
from ..config import MODELS, Settings, has_api_key
from ..engine.analyzer import GameAnalysis, PlyAnalysis
from ..engine.classify import Label
from ..engine.facts import FactSheet, build_fact_sheet, fmt_eval, numbered_line
from ..engine.service import EngineService, QuickEval
from ..sources.models import GameSummary
from .board_widget import BoardWidget
from .coach_panel import CoachPanel
from .eval_bar import EvalBar
from .eval_graph import EvalGraph
from .icons import icon
from .live import LiveAnalyzer
from .move_list import MoveList
from .theme import BEST_ARROW, CRITICAL, LINE, THREAT_ARROW, MUTED, SIDE_LINE, TEXT, label_text, swatch
from .widgets import PlayerBlock, muted, result_html, set_players
from .workers import ChatWorker, ExplainWorker

MODEL_NAMES = {v: k.title() for k, v in MODELS.items()}


class ReviewPage(QWidget):
    backRequested = Signal()
    reportRequested = Signal()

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
        self.live = LiveAnalyzer(settings.stockfish_path, self)
        self.live.update.connect(self._live_update)
        self.live.done.connect(self._live_done)
        self.live.failed.connect(lambda msg: self.eval_bar.failed(msg))
        self.worker = None  # ExplainWorker | ChatWorker (one coach request at a time)
        self.pending: int | None = None  # ply queued while a worker runs
        self._retry: tuple | None = None
        self._facts: dict[int, FactSheet] = {}  # ply index -> fact sheet (holds the threat line)
        self._tactic_queue: list[chess.Move] = []
        self._tactic_mode = False  # the side line on the board is the opponent's punishing line
        self._tactic_timer = QTimer(self, singleShot=True, interval=800, timeout=self._tactic_step)
        self._cost_at_load = 0.0
        self.setFocusPolicy(Qt.StrongFocus)  # holds focus so the review shortcuts work without a focus ring

        # ---- top bar: back to games | players | result + summary
        self.back = QToolButton()
        self.back.setIcon(icon("back"))
        self.back.setText("Games")
        self.back.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.back.setToolTip("Back to your games. This review stays open; resume it from there.")
        self.back.setAccessibleName("Back to games")
        self.report_btn = QToolButton()
        self.report_btn.setIcon(icon("list"))
        self.report_btn.setText("Report")
        self.report_btn.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.report_btn.setToolTip("Game report: how many of each kind of move both players made")
        self.white_block = PlayerBlock(True)
        self.black_block = PlayerBlock(False)
        self.result = QLabel()
        self.result.setTextFormat(Qt.RichText)
        self.result.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.result.setStyleSheet(f"color: {TEXT}; font-size: 13px;")
        self.you_summary = QLabel()
        self.you_summary.setTextFormat(Qt.RichText)
        self.you_summary.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        info = QVBoxLayout()
        info.setSpacing(2)
        info.addWidget(self.result)
        info.addWidget(self.you_summary)
        topbar = QHBoxLayout()
        topbar.setContentsMargins(4, 2, 4, 2)
        topbar.addWidget(self.back, 0, Qt.AlignVCenter)
        topbar.addWidget(self.report_btn, 0, Qt.AlignVCenter)
        topbar.addSpacing(18)
        topbar.addWidget(self.white_block)
        topbar.addSpacing(28)
        topbar.addWidget(self.black_block)
        topbar.addStretch(1)
        topbar.addLayout(info)
        rule = QFrame()
        rule.setFixedHeight(1)
        rule.setStyleSheet(f"background: {LINE};")

        # ---- left: board, status, nav, graph
        self.board = BoardWidget()
        self.board.moveMade.connect(self._board_move)
        self.status = QLabel("")
        self.status.setTextFormat(Qt.RichText)
        self.status.setWordWrap(True)
        self.status.setMinimumHeight(22)

        def tool(name: str, tip: str, text: str = "") -> QToolButton:
            b = QToolButton()
            b.setIcon(icon(name))
            b.setIconSize(QSize(18, 18))
            b.setToolTip(tip)
            b.setAccessibleName(tip.split(" (")[0])
            if text:
                b.setText(text)
                b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
            b.setMinimumHeight(30)
            return b

        self.btns = {
            "first": tool("first", "Start (Home)"),
            "prev": tool("prev", "Previous move, or undo a side-line move (←)"),
            "next": tool("next", "Next move (→)"),
            "last": tool("last", "Last move (End)"),
        }
        tip = "Mistakes, inaccuracies, blunders, and Brilliant or Great moves (yours, when your side is known)"
        self.key_prev = tool("key_prev", f"Previous critical move (P). {tip}.")
        self.key_next = tool("key_next", f"Next critical move (N). {tip}.")
        self.key_label = QLabel("")
        self.key_label.setStyleSheet(f"color: {MUTED};")
        self.key_label.setMinimumWidth(self.key_label.fontMetrics().horizontalAdvance("Critical move 10 of 10") + 8)
        self.key_label.setAlignment(Qt.AlignCenter)
        self.flip_btn = tool("flip", "Flip board (F)")
        self.engine_btn = tool("engine", "Play Stockfish's best move from here as a side line (E)", "Engine move")
        self.return_btn = QPushButton("Back to game")
        self.return_btn.setToolTip("Leave the side line (Esc)")
        self.return_btn.setVisible(False)

        nav = QHBoxLayout()
        nav.setSpacing(4)
        for k in ("first", "prev", "next", "last"):
            nav.addWidget(self.btns[k])
        nav.addSpacing(18)
        nav.addWidget(self.key_prev)
        nav.addWidget(self.key_label)
        nav.addWidget(self.key_next)
        nav.addStretch(1)
        nav.addWidget(self.return_btn)
        nav.addWidget(self.engine_btn)
        nav.addWidget(self.flip_btn)
        self.graph = EvalGraph()

        self.eval_bar = EvalBar()
        self.board.set_side_widget(self.eval_bar, 56)

        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 6, 0)
        ll.setSpacing(6)
        ll.addWidget(self.board, 1)
        ll.addWidget(self.status)
        ll.addLayout(nav)
        ll.addWidget(self.graph)

        # ---- right: moves, coach
        self.moves = MoveList()
        self.coach = CoachPanel(settings.persona)
        rsplit = QSplitter(Qt.Vertical)
        rsplit.setChildrenCollapsible(False)
        rsplit.addWidget(self.moves)
        rsplit.addWidget(self.coach)
        rsplit.setSizes([210, 470])
        right = QWidget()
        right.setMinimumWidth(420)
        rl = QVBoxLayout(right)
        rl.setContentsMargins(6, 0, 0, 0)
        rl.addWidget(rsplit, 1)

        split = QSplitter(Qt.Horizontal)
        split.setChildrenCollapsible(False)
        split.addWidget(left)
        split.addWidget(right)
        split.setSizes([800, 480])
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 2)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 8, 12, 12)
        lay.setSpacing(10)
        lay.addLayout(topbar)
        lay.addWidget(rule)
        lay.addWidget(split, 1)

        # ---- wiring
        self.btns["first"].clicked.connect(lambda: self.go(0))
        self.btns["prev"].clicked.connect(self.step_back)
        self.btns["next"].clicked.connect(self.step_forward)
        self.btns["last"].clicked.connect(lambda: self.go(self._n))
        self.key_prev.clicked.connect(lambda: self.jump_key(-1))
        self.key_next.clicked.connect(lambda: self.jump_key(1))
        self.flip_btn.clicked.connect(self.flip)
        self.engine_btn.clicked.connect(self.engine_move)
        self.return_btn.clicked.connect(self.leave_variation)
        self.back.clicked.connect(self.backRequested)
        self.report_btn.clicked.connect(self.reportRequested)
        self.moves.posSelected.connect(self.go)
        self.graph.posSelected.connect(self.go)
        self.coach.explainRequested.connect(self.ask_current)
        self.coach.retryRequested.connect(self.retry)
        self.coach.historySelected.connect(self.go)
        self.coach.personaChanged.connect(self._persona_changed)
        self.coach.questionAsked.connect(self.ask_question)
        self.coach.showTacticRequested.connect(self.show_tactic)
        for seq, fn in [(Qt.Key_Left, self.step_back), (Qt.Key_Right, self.step_forward),
                        (Qt.Key_Home, lambda: self.go(0)), (Qt.Key_End, lambda: self.go(self._n)),
                        (Qt.Key_F, self.flip), (Qt.Key_E, self.engine_move),
                        (Qt.Key_N, lambda: self.jump_key(1)), (Qt.Key_P, lambda: self.jump_key(-1)),
                        (Qt.Key_X, self.ask_current), (Qt.Key_T, self.show_tactic),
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

    @property
    def key(self) -> tuple:
        if self.exploring:
            return ("var", self.pos, tuple(m.uci() for m in self.variation))
        return ("pos", self.pos)

    def title(self) -> str:
        if not self.ga:
            return ""
        h = self.ga.headers
        w = self.summary.white if self.summary else h.get("White", "?")
        b = self.summary.black if self.summary else h.get("Black", "?")
        return f"{w} vs {b}"

    def shutdown(self) -> None:
        self.live.shutdown()
        if self.worker is not None:
            self.worker.wait(10000)
        self.engine.close()

    def load(self, ga: GameAnalysis, summary: GameSummary | None, user_color: chess.Color | None) -> None:
        self.ga, self.summary, self.user_color = ga, summary, user_color
        self.pending = None
        self._retry = None
        self._facts.clear()
        self._stop_tactic()
        self.variation = []
        self.var_eval = None
        self.chat.reset()
        self._cost_at_load = self.agent.usage.cost_usd
        self.agent.recent_phrases.clear()
        self.board.orientation = user_color if user_color is not None else chess.WHITE
        self.eval_bar.set_orientation(self.board.orientation)
        self.moves.set_analysis(ga)
        self.graph.set_analysis(ga, user_color)
        self.coach.clear()
        self.setFocus(Qt.OtherFocusReason)
        self.coach.set_chat_enabled(has_api_key(), "chat needs an ANTHROPIC_API_KEY in .env")
        self._render_header()
        self._update_cost()
        self.go(0)  # always open at the start; N jumps to the first critical move

    def _render_header(self) -> None:
        set_players(self.white_block, self.black_block, self.ga, self.summary, self.user_color)
        self.result.setText(result_html(self.ga, self.summary))
        if self.user_color is None:
            self.you_summary.setText("")
            return
        counts = self.ga.label_counts(self.user_color)
        bits = []
        for lab in (Label.INACCURACY, Label.MISTAKE, Label.MISSED_WIN, Label.BLUNDER):
            n = counts[lab]
            if n:
                name = lab.value.lower()
                if n > 1:
                    name = name[:-1] + "ies" if name.endswith("y") else name + "s"
                bits.append(f"<span style='color:{label_text(lab)}; font-weight:600'>{n}</span> {name}")
        self.you_summary.setText(muted("Your moves: ") + (muted(", ").join(bits) if bits else "no mistakes"))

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

    # ------------------------------------------------------------------ key moments
    def _key_moments(self) -> list[int]:
        """Critical plies (errors, Brilliant, Great): the user's own when we know their side, else both."""
        if not self.ga:
            return []
        return [p.ply for p in self.ga.plies
                if p.label in CRITICAL and (self.user_color is None or p.color == self.user_color)]

    def jump_key(self, direction: int) -> None:
        moments = self._key_moments()
        if not moments:
            return
        here = self.pos - 1  # ply index shown on the board
        target = (next((m for m in moments if m > here), None) if direction > 0
                  else next((m for m in reversed(moments) if m < here), None))
        if target is not None:
            self.go(target + 1)

    def _update_key_nav(self) -> None:
        moments = self._key_moments()
        here = self.pos - 1
        if not moments:
            self.key_label.setText("No critical moves")
        elif here in moments and not self.exploring:
            self.key_label.setText(f"Critical move {moments.index(here) + 1} of {len(moments)}")
        else:
            noun = "critical move" if len(moments) == 1 else "critical moves"
            self.key_label.setText(f"{len(moments)} {noun}")
        self.key_prev.setEnabled(any(m < here for m in moments) or (self.exploring and here in moments))
        self.key_next.setEnabled(any(m > here for m in moments))

    # ------------------------------------------------------------------ navigation
    def flip(self) -> None:
        self.board.orientation = not self.board.orientation
        self.eval_bar.set_orientation(self.board.orientation)
        self._refresh()

    def step_back(self) -> None:
        self._stop_tactic(keep_mode=True)
        if self.exploring:
            self.variation.pop()
            self._after_variation_change()
        else:
            self.go(self.pos - 1)

    def step_forward(self) -> None:
        if not self.exploring:
            self.go(self.pos + 1)

    def go(self, pos: int) -> None:
        """Show the position after `pos` game moves. Never asks the coach on its own."""
        if not self.ga:
            return
        self._stop_tactic()
        self.variation = []
        self.var_eval = None
        self.pending = None  # a queued explain is for the move we're leaving
        self.pos = max(0, min(self._n, pos))
        self._refresh()

    def _refresh(self) -> None:
        if not self.ga:
            return
        exploring = self.exploring
        self.return_btn.setVisible(exploring)
        self.board.set_side_line(exploring)
        self.btns["first"].setEnabled(self.pos > 0 or exploring)
        self.btns["prev"].setEnabled(self.pos > 0 or exploring)
        self.btns["next"].setEnabled(not exploring and self.pos < self._n)
        self.btns["last"].setEnabled(not exploring and self.pos < self._n)
        self._update_key_nav()
        self.graph.set_cursor(self.pos)
        self._analyse_live()
        if exploring:
            b = self.current_board()
            best = self.var_eval.pv[0] if self.var_eval and self.var_eval.pv else None
            self.board.set_position(b, self.variation[-1], best)
            self.status.setText(self._variation_html())
            self.moves.select_ply(self.pos - 1 if self.pos > 0 else None)
            self.coach.set_tactic_available(False)
            if self._tactic_mode:
                played = self.ga.plies[self.pos - 1].move_label if self.pos else ""
                self.coach.show_position(
                    self.key, "Tactic", None,
                    hint=f"This is how your opponent punishes {played}. ← steps back, Esc returns to the game.")
            else:
                self.coach.show_position(
                    self.key, "Side line", None,
                    hint="You're trying moves that weren't played. Ask the coach about this position below, "
                         "or press Esc to go back to the game.")
            return
        ply = self.ga.plies[self.pos - 1] if self.pos > 0 else None
        if ply is None:
            self.coach.set_tactic_available(False)
            self.board.set_position(self.game_board())
            self.status.setText(muted("Starting position. Click a piece to try a move."))
            who = "your" if self.user_color is not None else "the"
            self.coach.show_position(
                self.key, "Starting position", None,
                hint=f"Step through the game with ← and →, press N to jump to {who} next critical move, "
                     "and press X to have the coach explain a move.")
        else:
            threat, squares = self._threat_for(ply)
            self.board.set_position(chess.Board(ply.fen_after), ply.move, ply.best_move, threat, squares)
            self.coach.set_tactic_available(bool(threat))
            self.status.setText(self._status_html(ply))
            self.coach.show_position(self.key, ply.move_label, ply.label, explainable=True,
                                     hint="Press Explain (X) for the coach's take on this move.")
        self.moves.select_ply(ply.ply if ply else None)

    def _status_html(self, p: PlyAnalysis) -> str:
        s = (f"<b>{p.move_label}</b>&nbsp; <span style='color:{label_text(p.label)}; font-weight:600'>"
             f"{p.label.value}</span>")
        if p.best_san and p.best_san != p.san:
            s += f"{muted(' · best was')} <b>{p.best_san}</b> {swatch(BEST_ARROW)}"
        if self._threat_for(p)[0]:
            s += f"{muted(' · threat')} {swatch(THREAT_ARROW)}"
        s += muted(f" · eval {fmt_eval(p.cp_after, p.mate_after)}")
        return s

    def _variation_html(self) -> str:
        line = numbered_line(self.game_board(), self.variation, max_len=40)
        tag = (f"<span style='color:{THREAT_ARROW}; font-weight:600'>Tactic</span>" if self._tactic_mode
               else f"<span style='color:{SIDE_LINE}; font-weight:600'>Side line</span>")
        s = f"{tag}&nbsp; {line}"
        b = self.current_board()
        if b.is_checkmate():
            return s + " · <b>checkmate</b>"
        if b.is_game_over():
            return s + " · <b>draw</b>"
        if self.var_eval is None:
            return s + muted(" · evaluating…")
        s += muted(" · eval ") + f"<b>{self.var_eval.text()}</b>"
        if self.var_eval.pv:
            s += f"{muted(' · engine likes')} <b>{b.san(self.var_eval.pv[0])}</b> {swatch(BEST_ARROW)}"
        return s

    # ------------------------------------------------------------------ side lines
    def _board_move(self, move: chess.Move) -> None:
        if not self.ga:
            return
        if not self.exploring and self.pos < self._n and self.ga.plies[self.pos].move == move:
            self.go(self.pos + 1)  # the user replayed the game move
            return
        self._stop_tactic()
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
        self.pending = None
        self._refresh()

    # ------------------------------------------------------------------ live analysis
    def _analyse_live(self) -> None:
        """Restart Stockfish on whatever the board shows; results stream into the eval bar."""
        self._eval_req += 1
        self.eval_bar.searching(self.settings.deep_depth)
        self.live.set_position(self.current_board(), self._eval_req, self.settings.deep_depth)

    def _live_update(self, req_id: int, ev: QuickEval) -> None:
        if req_id != self._eval_req:
            return
        self.eval_bar.show_eval(ev)
        if self.exploring:  # side lines have no stored analysis: show the live verdict and arrow
            self.var_eval = ev
            self.status.setText(self._variation_html())
            self.board.set_position(self.current_board(), self.variation[-1], ev.pv[0] if ev.pv else None)

    def _live_done(self, req_id: int) -> None:
        if req_id == self._eval_req:
            self.eval_bar.finished()

    def _parse_move(self, text: str) -> chess.Move | None:
        if " " in text or len(text) > 8:
            return None
        b = self.current_board()
        for parse in (b.parse_san, b.parse_uci):
            try:
                return parse(text)
            except ValueError:
                continue
        return None

    # ------------------------------------------------------------------ tactics
    def _threat_for(self, ply: PlyAnalysis) -> tuple[list[chess.Move], list[int]]:
        """The opponent's punishing line, but only once the coach has explained this move."""
        if not ply.label.is_error or not self.coach.has_any_explanation(("pos", ply.ply + 1)):
            return [], []
        fs = self._facts.get(ply.ply)
        if fs is None:
            prev = self.ga.plies[ply.ply - 1] if ply.ply > 0 else None
            fs = self._facts[ply.ply] = build_fact_sheet(ply, prev=prev)
        return [chess.Move.from_uci(u) for u in fs.threat_line], fs.threat_squares

    def show_tactic(self) -> None:
        """Play the opponent's punishing line on the board, one move every 0.8s, as a side line."""
        if not self.ga or self.pos == 0 or self.exploring:
            return
        threat, _ = self._threat_for(self.ga.plies[self.pos - 1])
        if not threat:
            return
        self._tactic_mode = True
        self._tactic_queue = list(threat)
        self._tactic_step()

    def _tactic_step(self) -> None:
        if not self._tactic_queue:
            return
        move = self._tactic_queue.pop(0)
        if move not in self.current_board().legal_moves:
            self._tactic_queue = []
            return
        self.variation.append(move)
        self._after_variation_change()
        if self._tactic_queue:
            self._tactic_timer.start()

    def _stop_tactic(self, keep_mode: bool = False) -> None:
        self._tactic_timer.stop()
        self._tactic_queue = []
        if not keep_mode:
            self._tactic_mode = False

    # ------------------------------------------------------------------ coach: explanations
    def _busy(self) -> bool:
        return self.worker is not None and self.worker.isRunning()

    def ask_current(self) -> None:
        if self.ga and self.pos > 0 and not self.exploring:
            self.explain(self.ga.plies[self.pos - 1])

    def explain(self, ply: PlyAnalysis) -> None:
        key = ("pos", ply.ply + 1)
        if self.coach.has_explanation(key, self.agent.persona.id):
            return
        if self._busy():
            self.pending = ply.ply  # run after the current request finishes
            return
        prev = self.ga.plies[ply.ply - 1] if ply.ply > 0 else None
        fs = build_fact_sheet(ply, prev=prev, opening=self.summary.opening if self.summary else None)
        self._facts[ply.ply] = fs
        self.coach.begin_explain(key)
        self.coach.set_busy(True)
        w = ExplainWorker(self.agent, fs, self.user_color)
        w.chunk.connect(lambda t, k=key: self.coach.append(k, t))
        w.done.connect(lambda exp, k=key, p=ply: self._explained(k, p, exp))
        w.failed.connect(lambda msg, k=key, p=ply: self._failed(k, msg, ("explain", p.ply)))
        w.finished.connect(self._worker_finished)
        self.worker = w
        w.start()

    def _explained(self, key, ply: PlyAnalysis, exp) -> None:
        self._retry = None
        warnings = [w for w in exp.warnings if not w.startswith("offline")]
        self.coach.set_text(key, exp.text)
        self.coach.finish(key, warnings, history_label=(ply.ply + 1, ply.move_label, ply.label))
        self._update_cost()
        if self.pos == ply.ply + 1 and not self.exploring:
            self._refresh()  # the move is explained now: show the tactic arrows

    def _failed(self, key, msg: str, retry: tuple) -> None:
        self._retry = retry
        self.coach.finish(key, [msg or "The coach couldn't answer."], failed=True)

    def retry(self) -> None:
        r, self._retry = self._retry, None
        if not r or not self.ga or self._busy():
            return
        if r[0] == "explain":
            ply = self.ga.plies[r[1]]
            if self.pos != r[1] + 1 or self.exploring:
                self.go(r[1] + 1)
            self.explain(ply)
        elif r[0] == "ask":
            self.ask_question(r[1])

    def _worker_finished(self) -> None:
        self.coach.set_busy(False)
        self.worker = None
        if self.pending is not None and self.ga:
            ply = self.ga.plies[self.pending]
            self.pending = None
            if self.pos == ply.ply + 1 and not self.exploring:  # only if still on that move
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
        if not self.ga:
            return
        move = self._parse_move(question)
        if move is not None:  # "Nf3" typed into the box: play it on the board
            self._board_move(move)
            return
        if self._busy():
            return
        key = self.key
        self.coach.begin_question(key, question)
        if not has_api_key():
            self.coach.finish(key, ["Follow-up questions need an ANTHROPIC_API_KEY in .env. "
                                    "You can still type moves like Nf3 to try them."])
            return
        self.coach.set_busy(True)
        w = ChatWorker(self.chat, question, self._chat_context())
        w.chunk.connect(lambda t, k=key: self.coach.append(k, t))
        w.status.connect(lambda t, k=key: self.coach.note(k, t))
        w.done.connect(lambda reply, k=key: self._chat_done(k, reply))
        w.failed.connect(lambda msg, k=key, q=question: self._failed(k, msg, ("ask", q)))
        w.finished.connect(self._worker_finished)
        self.worker = w
        w.start()

    def _chat_done(self, key, reply) -> None:
        self._retry = None
        self.coach.finish(key, [w for w in reply.warnings if w != "offline"])
        self._update_cost()

    # ------------------------------------------------------------------ misc
    def _persona_changed(self, pid: str) -> None:
        self.agent.set_persona(pid)
        self.settings.persona = pid
        self.settings.save()
        self.coach.refresh()

    def _update_cost(self) -> None:
        if not self.agent.online:
            self.coach.meta.setText("Offline")
            self.coach.meta.setToolTip("No ANTHROPIC_API_KEY in .env: explanations are templated, chat is off.")
            return
        spent = self.agent.usage.cost_usd - self._cost_at_load
        model = MODEL_NAMES.get(self.settings.model, self.settings.model.replace("claude-", ""))
        self.coach.meta.setText(model + (f" · ${spent:.3f}" if spent >= 0.0005 else ""))
        self.coach.meta.setToolTip(f"Coach model, and what this game has cost so far (${spent:.3f}).")
