"""Main window and application entry point."""
from __future__ import annotations

import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QColor, QPalette
from PySide6.QtWidgets import QApplication, QMainWindow, QMessageBox, QProgressDialog, QStackedWidget

from ..agent.client import detect_user_color
from ..config import Settings
from ..sources.models import GameSummary, SourceError
from .review_page import ReviewPage
from .settings_dialog import SettingsDialog
from .start_page import StartPage
from .workers import AnalysisWorker


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Chess Game Reviewer")
        self.resize(1280, 820)
        self.settings = Settings.load()
        self.stack = QStackedWidget()
        self.start = StartPage(self.settings)
        self.review = ReviewPage(self.settings)
        self.stack.addWidget(self.start)
        self.stack.addWidget(self.review)
        self.setCentralWidget(self.stack)
        self.start.reviewRequested.connect(self.analyze)
        self.review.backRequested.connect(lambda: self.stack.setCurrentWidget(self.start))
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

    def open_settings(self) -> None:
        if SettingsDialog(self.settings, self).exec():
            self.review.agent.settings = self.settings
            self.review.agent.set_persona(self.settings.persona)
            idx = self.review.coach.persona.findData(self.settings.persona)
            self.review.coach.persona.blockSignals(True)
            self.review.coach.persona.setCurrentIndex(idx)
            self.review.coach.persona.blockSignals(False)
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
        self.review.load(ga, summary, user_color)
        self.stack.setCurrentWidget(self.review)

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
    p.setColor(QPalette.PlaceholderText, QColor("#8b8987"))
    app.setPalette(p)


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
