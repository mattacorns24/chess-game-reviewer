"""Chat-style coach panel with streaming text."""
from __future__ import annotations

import html

from PySide6.QtCore import Signal
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import (QComboBox, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                               QTextBrowser, QVBoxLayout, QWidget)

from ..agent.personas import PERSONAS
from ..engine.classify import Label
from .theme import LABEL_COLORS


class CoachPanel(QWidget):
    askClicked = Signal()
    personaChanged = Signal(str)
    questionAsked = Signal(str)

    def __init__(self, persona_id: str, parent=None):
        super().__init__(parent)
        top = QHBoxLayout()
        self.title = QLabel("<b>Coach</b>")
        self.persona = QComboBox()
        for p in PERSONAS.values():
            self.persona.addItem(p.name, p.id)
        self.persona.setCurrentIndex(max(0, self.persona.findData(persona_id)))
        self.persona.currentIndexChanged.connect(lambda _: self.personaChanged.emit(self.persona.currentData()))
        self.ask = QPushButton("Ask coach")
        self.ask.setToolTip("Explain the selected move (or click a move in the list/graph)")
        self.ask.clicked.connect(self.askClicked)
        top.addWidget(self.title)
        top.addStretch(1)
        top.addWidget(self.persona)
        top.addWidget(self.ask)

        self.log = QTextBrowser()
        self.log.setOpenExternalLinks(True)
        self.log.setPlaceholderText("Click a move to hear what the coach thinks.")
        self.status = QLabel("")
        self.status.setStyleSheet("color: #8b8987;")
        self.status.setWordWrap(True)

        self.input = QLineEdit()
        self.input.setPlaceholderText("Ask a follow-up… e.g. “why not Nf3?” or “what's the plan here?”")
        self.input.returnPressed.connect(self._send)
        self.send = QPushButton("Send")
        self.send.clicked.connect(self._send)
        ask_row = QHBoxLayout()
        ask_row.addWidget(self.input, 1)
        ask_row.addWidget(self.send)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addLayout(top)
        lay.addWidget(self.log, 1)
        lay.addLayout(ask_row)
        lay.addWidget(self.status)

    def clear(self) -> None:
        self.log.clear()

    def _end(self) -> QTextCursor:
        c = self.log.textCursor()
        c.movePosition(QTextCursor.End)
        self.log.setTextCursor(c)
        return c

    def begin_entry(self, heading: str, label: Label) -> None:
        color = LABEL_COLORS.get(label, "#cccccc")
        c = self._end()
        if not self.log.document().isEmpty():
            c.insertHtml("<br><br>")
        c.insertHtml(f'<span style="color:{color}; font-weight:600;">{html.escape(heading)}</span><br>')
        c.insertHtml('<span style="color:#e8e6e3;"></span>')

    def append(self, text: str) -> None:
        c = self._end()
        c.insertText(text)
        self.log.ensureCursorVisible()

    def end_entry(self, warnings: list[str] | None = None) -> None:
        for w in warnings or []:
            self._end().insertHtml(f'<br><span style="color:#8b8987; font-size:11px;">⚠ {html.escape(w)}</span>')

    def entry(self, heading: str, label: Label, text: str, note: str | None = None) -> None:
        self.begin_entry(heading, label)
        self.append(text)
        if note:
            self.end_entry([note])

    def _send(self) -> None:
        q = self.input.text().strip()
        if q and self.send.isEnabled():
            self.input.clear()
            self.questionAsked.emit(q)

    def question_entry(self, question: str) -> None:
        c = self._end()
        if not self.log.document().isEmpty():
            c.insertHtml("<br><br>")
        c.insertHtml(f'<span style="color:#8bb7e0; font-weight:600;">You:</span> '
                     f'<span style="color:#c9d6e3;">{html.escape(question)}</span><br>'
                     f'<span style="color:#e8e6e3; font-weight:600;">Coach:</span> ')

    def note(self, text: str) -> None:
        self._end().insertHtml(f'<span style="color:#8b8987; font-style:italic;">({html.escape(text)})</span> ')
        self._end().insertText("")
        self.log.ensureCursorVisible()

    def set_busy(self, busy: bool) -> None:
        self.ask.setEnabled(not busy)
        self.send.setEnabled(not busy)
        self.ask.setText("Thinking…" if busy else "Ask coach")
