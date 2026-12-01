"""Main window and application entry point."""
from __future__ import annotations

import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QColor, QPalette
from PySide6.QtWidgets import QApplication, QMainWindow, QMessageBox, QProgressDialog, QStackedWidget

from ..agent.client import detect_user_color
from ..config import Settings
from ..sources.models import GameSummary, SourceError
from .report_page import ReportPage
from .review_page import ReviewPage
from .settings_dialog import SettingsDialog
from .start_page import StartPage
from .theme import BASE, LINE, MUTED, RAISED, SIDE_LINE, TEXT, WINDOW
from .workers import AnalysisWorker

# App-wide controls. Focus is always visible (SIDE_LINE outline) for keyboard users.
STYLE = f"""
QPushButton, QToolButton {{
    background: #3d3a37; color: {TEXT}; border: 1px solid {LINE}; border-radius: 5px;
    padding: 5px 10px;
}}
QToolButton {{ padding: 4px 7px; }}
QPushButton:hover, QToolButton:hover {{ background: #47433f; border-color: #5c5752; }}
QPushButton:pressed, QToolButton:pressed, QToolButton:checked {{ background: {RAISED}; border-color: {MUTED}; }}
QPushButton:disabled, QToolButton:disabled {{ color: #77736e; background: #34312e; border-color: #3f3b38; }}
QPushButton:focus, QToolButton:focus, QLineEdit:focus, QListWidget:focus {{
    border: 1px solid {SIDE_LINE};
}}
QPushButton#primary {{ background: #81b64c; color: #15200c; border: 1px solid #81b64c; font-weight: 600; }}
QPushButton#primary:hover {{ background: #8fc45a; border-color: #8fc45a; }}
QPushButton#primary:disabled {{ background: #4b5c3a; color: #2a3320; border-color: #4b5c3a; }}
QPushButton#primary:focus {{ border: 1px solid #e8f3dc; }}
QLineEdit {{
    background: {BASE}; color: {TEXT}; border: 1px solid {LINE}; border-radius: 5px; padding: 6px 8px;
    selection-background-color: #4f6b8a;
}}
QListWidget {{ background: {BASE}; border: 1px solid {LINE}; border-radius: 6px; padding: 2px; }}
QListWidget::item {{ padding: 4px 6px; border-radius: 4px; }}
QListWidget::item:selected {{ background: {RAISED}; }}
QTextBrowser {{ selection-background-color: #4f6b8a; }}
QToolTip {{ background: {BASE}; color: {TEXT}; border: 1px solid {LINE}; padding: 4px 6px; }}
QSplitter::handle {{ background: {WINDOW}; }}
QSplitter::handle:hover {{ background: {LINE}; }}
"""


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Chess Game Reviewer")
        self.resize(1280, 820)
        self.settings = Settings.load()
        self.stack = QStackedWidget()
        self.start = StartPage(self.settings)
        self.review = ReviewPage(self.settings)
        self.report = ReportPage()
        self.stack.addWidget(self.start)
        self.stack.addWidget(self.report)
        self.stack.addWidget(self.review)
        self.setCentralWidget(self.stack)
        self.start.reviewRequested.connect(self.analyze)
        self.review.backRequested.connect(self._back_to_games)
        self.review.reportRequested.connect(lambda: self._show(self.report))
        self.report.backRequested.connect(self._back_to_games)
        self.report.startRequested.connect(self._start_review)
        self.start.resumeRequested.connect(self._show_review)
        self.worker: AnalysisWorker | None = None
        self.progress: QProgressDialog | None = None

        menu = self.menuBar().addMenu("&File")
        act = QAction("Settings…", self)
        act.setShortcut("Ctrl+,")
        act.setMenuRole(QAction.PreferencesRole)
        act.triggered.connect(self.open_settings)
        menu.addAction(act)

    def closeEvent(self, event) -> None:
        if self.worker is not None and self.worker.isRunning():
            self.worker.cancel()
            self.worker.wait(5000)
        self.review.shutdown()
        super().closeEvent(event)

    def _show(self, page) -> None:
        self.stack.setCurrentWidget(page)
        page.setFocus()

    def _show_review(self) -> None:
        self._show(self.review)

    def _start_review(self, pos: int) -> None:
        self.review.go(pos)
        self._show(self.review)

    def _back_to_games(self) -> None:
        # The review stays loaded; the start page offers to resume it.
        self.start.set_resume(self.review.title() if self.review.ga is not None else None)
        self.stack.setCurrentWidget(self.start)

    def open_settings(self) -> None:
        if SettingsDialog(self.settings, self).exec():
            self.review.agent.settings = self.settings
            self.review.agent.set_persona(self.settings.persona)
            self.review.coach.set_persona(self.settings.persona)
            self.review.coach.refresh()
            if self.review.ga is not None:
                self.review._update_cost()
                self.review._refresh()  # restart the eval bar at the new depth cap
            for t in self.start.platform_tabs.values():
                t.refresh_chips()

    # ------------------------------------------------------------------ analysis
    def analyze(self, summary: GameSummary, username: str | None) -> None:
        try:
            game = summary.game()
        except SourceError as e:
            QMessageBox.warning(self, "Can't open game", str(e))
            return
        user_color = summary.user_color(username)
        if user_color is None:
            user_color = detect_user_color(dict(game.headers), self.settings.all_usernames)

        n_moves = sum(1 for _ in game.mainline_moves())
        self.progress = QProgressDialog("Starting Stockfish…", "Cancel", 0, 100, self)
        self.progress.setWindowTitle(f"Reviewing {summary.white} vs {summary.black}")
        self.progress.setWindowModality(Qt.WindowModal)
        self.progress.setMinimumDuration(0)
        self.progress.setMinimumWidth(420)
        self.progress.setValue(0)

        w = AnalysisWorker(game, self.settings)
        w.progress.connect(self._on_progress)
        w.done.connect(lambda ga: self._analyzed(ga, summary, user_color))
        w.failed.connect(self._failed)
        self.progress.canceled.connect(w.cancel)
        self.worker = w
        w.start()
        self.statusBar().showMessage(f"Analyzing {n_moves} moves…")

    def _on_progress(self, phase: str, done: int, total: int) -> None:
        if self.progress:
            self.progress.setLabelText(f"{phase}: {done}/{total}")
            self.progress.setMaximum(total)
            self.progress.setValue(done)

    def _close_progress(self) -> None:
        if self.progress:
            self.progress.reset()
            self.progress.deleteLater()
            self.progress = None
        self.statusBar().clearMessage()

    def _analyzed(self, ga, summary, user_color) -> None:
        self._close_progress()
        self.review.load(ga, summary, user_color)  # board waits at the start position
        self.report.load(ga, summary, user_color)
        self._show(self.report)

    def _failed(self, msg: str) -> None:
        self._close_progress()
        if msg:  # empty = user cancelled
            QMessageBox.warning(self, "Analysis failed", msg)


def _dark_palette(app: QApplication) -> None:
    app.setStyle("Fusion")
    p = QPalette()
    bg, base, text = QColor("#312e2b"), QColor("#262421"), QColor("#e8e6e3")
    p.setColor(QPalette.Window, bg)
    p.setColor(QPalette.WindowText, text)
    p.setColor(QPalette.Base, base)
    p.setColor(QPalette.AlternateBase, bg)
    p.setColor(QPalette.Text, text)
    p.setColor(QPalette.Button, QColor("#3d3a37"))
    p.setColor(QPalette.ButtonText, text)
    p.setColor(QPalette.Highlight, QColor("#81b64c"))
    p.setColor(QPalette.HighlightedText, QColor("#111111"))
    p.setColor(QPalette.ToolTipBase, base)
    p.setColor(QPalette.ToolTipText, text)
    p.setColor(QPalette.PlaceholderText, QColor(MUTED))
    app.setPalette(p)
    app.setStyleSheet(STYLE)


def _unhide_qt_plugins() -> None:
    """macOS can tag venv files with the UF_HIDDEN flag; Qt's directory scan
    skips hidden files and then can't find its own platform plugin."""
    import os
    import stat
    from pathlib import Path

    import PySide6

    root = Path(PySide6.__file__).parent / "Qt" / "plugins"
    if not hasattr(os, "chflags") or not root.exists():
        return
    for path in [root, *root.rglob("*")]:
        try:
            flags = os.lstat(path).st_flags
            if flags & stat.UF_HIDDEN:
                os.chflags(path, flags & ~stat.UF_HIDDEN, follow_symlinks=False)
        except OSError:
            pass


def main() -> int:
    _unhide_qt_plugins()
    app = QApplication(sys.argv)
    app.setApplicationName("Chess Game Reviewer")
    _dark_palette(app)
    win = MainWindow()
    win.show()
    return app.exec()
