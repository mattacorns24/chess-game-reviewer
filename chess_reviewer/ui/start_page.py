"""Start screen: fetch games by username (Chess.com / Lichess) or paste a PGN."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QFileDialog, QHBoxLayout,
                               QHeaderView, QLabel, QLineEdit, QMenu, QPlainTextEdit, QPushButton,
                               QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget)

from ..config import Settings
from ..sources.models import TIME_CLASSES, GameSummary, SourceError
from ..sources.pgn_input import parse_pgn_text
from .workers import FetchWorker

RESULT_COLORS = {"win": "#81b64c", "loss": "#ca3431", "draw": "#a0a0a0"}
PLATFORMS = [("chess.com", "Chess.com"), ("lichess", "Lichess")]


class PlatformTab(QWidget):
    fetchRequested = Signal(str, str, object, object, bool)  # platform, user, time_class, result, remember

    def __init__(self, platform: str, settings: Settings, parent=None):
        super().__init__(parent)
        self.platform, self.settings = platform, settings
        label = dict(PLATFORMS)[platform]

        self.user = QLineEdit()
        self.user.setPlaceholderText(f"{label} username")
        self.user.returnPressed.connect(self._fetch)
        saved = settings.accounts_for(platform)
        if saved:
            self.user.setText(saved[0])
        self.remember = QCheckBox("Remember this account")
        self.remember.setChecked(not saved)
        self.time_class = QComboBox()
        self.time_class.addItem("Any time control", None)
        for tc in TIME_CLASSES:
            self.time_class.addItem(tc.capitalize(), tc)
        self.result = QComboBox()
        self.result.addItem("Any result", None)
        for r in ("win", "loss", "draw"):
            self.result.addItem({"win": "Wins", "loss": "Losses", "draw": "Draws"}[r], r)
        self.fetch_btn = QPushButton("Fetch games")
        self.fetch_btn.setDefault(True)
        self.fetch_btn.clicked.connect(self._fetch)

        row1 = QHBoxLayout()
        row1.addWidget(self.user, 2)
        row1.addWidget(self.time_class)
        row1.addWidget(self.result)
        row1.addWidget(self.fetch_btn)
        row2 = QHBoxLayout()
        row2.addWidget(self.remember)
        row2.addSpacing(16)
        self.chips = QHBoxLayout()
        row2.addLayout(self.chips)
        row2.addStretch(1)

        lay = QVBoxLayout(self)
        lay.addLayout(row1)
        lay.addLayout(row2)
        self.refresh_chips()

    def refresh_chips(self) -> None:
        while self.chips.count():
            w = self.chips.takeAt(0).widget()
            if w:
                w.deleteLater()
        names = self.settings.accounts_for(self.platform)
        if names:
            self.chips.addWidget(QLabel("Saved:"))
        for name in names:
            b = QPushButton(name)
            b.setToolTip("Fetch this account's games (right-click to forget)")
            b.setStyleSheet("QPushButton { border-radius: 10px; padding: 2px 10px; }")
            b.clicked.connect(lambda _=False, n=name: (self.user.setText(n), self._fetch()))
            b.setContextMenuPolicy(Qt.CustomContextMenu)
            b.customContextMenuRequested.connect(lambda _p, n=name, btn=b: self._chip_menu(n, btn))
            self.chips.addWidget(b)

    def _chip_menu(self, name: str, btn: QPushButton) -> None:
        m = QMenu(self)
        act = m.addAction(f"Forget {name}")
        if m.exec(btn.mapToGlobal(btn.rect().bottomLeft())) == act:
            self.settings.forget(self.platform, name)
            self.settings.save()
            self.refresh_chips()

    def _fetch(self) -> None:
        self.fetchRequested.emit(self.platform, self.user.text().strip(), self.time_class.currentData(),
                                 self.result.currentData(), self.remember.isChecked())

    def set_busy(self, busy: bool) -> None:
        self.fetch_btn.setEnabled(not busy)
        self.fetch_btn.setText("Fetching…" if busy else "Fetch games")


class PgnTab(QWidget):
    loaded = Signal(list)
    error = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.text = QPlainTextEdit()
        self.text.setPlaceholderText("Paste one or more PGN games here…")
        open_btn = QPushButton("Open .pgn file…")
        load_btn = QPushButton("Load games")
        open_btn.clicked.connect(self._open)
        load_btn.clicked.connect(self._load)
        row = QHBoxLayout()
        row.addWidget(open_btn)
        row.addStretch(1)
        row.addWidget(load_btn)
        lay = QVBoxLayout(self)
        lay.addWidget(self.text, 1)
        lay.addLayout(row)

    def _open(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Open PGN", str(Path.home()), "PGN files (*.pgn);;All files (*)")
        if path:
            self.text.setPlainText(Path(path).read_text(encoding="utf-8", errors="replace"))
            self._load()

    def _load(self) -> None:
        try:
            self.loaded.emit(parse_pgn_text(self.text.toPlainText()))
        except SourceError as e:
            self.error.emit(str(e))


class StartPage(QWidget):
    reviewRequested = Signal(object, object)  # GameSummary, username (str | None)
    resumeRequested = Signal()

    COLS = ["Date", "White", "Black", "Result", "Moves", "Time", "Opening"]

    def __init__(self, settings: Settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.games: list[GameSummary] = []
        self.username: str | None = None
        self.worker: FetchWorker | None = None

        title = QLabel("<h2 style='margin:0'>♞ Chess Game Reviewer</h2>"
                       "<span style='color:#a8a49e'>Pick a game, let Stockfish review it, and ask the coach about any move.</span>")
        self.tabs = QTabWidget()
        self.platform_tabs: dict[str, PlatformTab] = {}
        for pid, label in PLATFORMS:
            t = PlatformTab(pid, settings)
            t.fetchRequested.connect(self._fetch)
            self.platform_tabs[pid] = t
            self.tabs.addTab(t, label)
        self.pgn_tab = PgnTab()
        self.pgn_tab.loaded.connect(lambda games: self._show_games(games, None))
        self.pgn_tab.error.connect(self._error)
        self.tabs.addTab(self.pgn_tab, "Paste / Open PGN")
        names = [p for p, _ in PLATFORMS]
        if settings.last_platform in names:
            self.tabs.setCurrentIndex(names.index(settings.last_platform))
        self.tabs.setMaximumHeight(220)

        self.msg = QLabel("")
        self.msg.setWordWrap(True)
        self.table = QTableWidget(0, len(self.COLS))
        self.table.setHorizontalHeaderLabels(self.COLS)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(len(self.COLS) - 1, QHeaderView.Stretch)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.verticalHeader().setVisible(False)
        self.table.cellDoubleClicked.connect(lambda r, _c: self._review(r))
        self.review_btn = QPushButton("Review selected game  ▶")
        self.review_btn.setEnabled(False)
        self.review_btn.clicked.connect(lambda: self._review(self.table.currentRow()))
        self.table.itemSelectionChanged.connect(
            lambda: self.review_btn.setEnabled(self.table.currentRow() >= 0 and bool(self.games)))

        self.resume_btn = QPushButton("")
        self.resume_btn.setObjectName("primary")
        self.resume_btn.setVisible(False)
        self.resume_btn.clicked.connect(self.resumeRequested)
        head = QHBoxLayout()
        head.addWidget(title, 1)
        head.addWidget(self.resume_btn, 0, Qt.AlignTop)

        bottom = QHBoxLayout()
        bottom.addWidget(self.msg, 1)
        bottom.addWidget(self.review_btn)
        lay = QVBoxLayout(self)
        lay.addLayout(head)
        lay.addWidget(self.tabs)
        lay.addWidget(self.table, 1)
        lay.addLayout(bottom)

    # ------------------------------------------------------------------ fetching
    def _fetch(self, platform: str, user: str, time_class, result, remember: bool) -> None:
        if not user:
            self._error("Enter a username first.")
            return
        if self.worker is not None and self.worker.isRunning():
            return
        tab = self.platform_tabs[platform]
        tab.set_busy(True)
        self.msg.setText(f"Fetching recent games for <b>{user}</b>…")
        w = FetchWorker(platform, user, time_class, result)
        w.done.connect(lambda games: self._fetched(platform, user, remember, games))
        w.failed.connect(self._error)
        w.finished.connect(lambda: tab.set_busy(False))
        self.worker = w
        w.start()

    def _fetched(self, platform: str, user: str, remember: bool, games: list) -> None:
        self.settings.last_platform = platform
        if remember and games:
            self.settings.remember(platform, user)
            self.platform_tabs[platform].refresh_chips()
            self.platform_tabs[platform].remember.setChecked(False)
        self.settings.save()
        if not games:
            self._show_games([], user)
            self._error(f"No games found for {user} with those filters.")
            return
        self._show_games(games, user)

    def _error(self, text: str) -> None:
        self.msg.setText(f"<span style='color:#e06f50'>{text}</span>")

    # ------------------------------------------------------------------ table
    def _show_games(self, games: list[GameSummary], username: str | None) -> None:
        self.games, self.username = games, username
        self.table.setRowCount(len(games))
        for r, g in enumerate(games):
            res = g.user_result(username) if username else None
            res_text = f"{res.capitalize()} ({g.result})" if res else g.result
            date = g.end_time.strftime("%b %d, %Y") if g.end_time else ""
            cells = [
                date,
                f"{g.white} ({g.white_rating})" if g.white_rating else g.white,
                f"{g.black} ({g.black_rating})" if g.black_rating else g.black,
                res_text,
                str(g.move_count) if g.move_count is not None else "",
                " ".join(x for x in (g.time_class, g.time_control) if x not in ("unknown", "?")),
                g.opening,
            ]
            for c, text in enumerate(cells):
                item = QTableWidgetItem(text)
                if c == 3 and res:
                    item.setForeground(QColor(RESULT_COLORS[res]))
                if c == 4:
                    item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                if (c == 1 and g.user_color(username) is not None and g.white.lower() == (username or "").lower()) or \
                   (c == 2 and g.black.lower() == (username or "").lower()):
                    f = item.font()
                    f.setBold(True)
                    item.setFont(f)
                self.table.setItem(r, c, item)
        if games:
            self.table.selectRow(0)
            src = "your PGN" if username is None else username
            self.msg.setText(f"{len(games)} games from {src}. Double-click one to review.")

    def _review(self, row: int) -> None:
        if 0 <= row < len(self.games):
            self.reviewRequested.emit(self.games[row], self.username)

    def set_resume(self, title: str | None) -> None:
        """Offer to go back to the game that is still loaded on the review page."""
        self.resume_btn.setText(f"Resume review: {title}" if title else "")
        self.resume_btn.setToolTip("Go back to this review. Coach explanations and chat are kept.")
        self.resume_btn.setVisible(bool(title))
