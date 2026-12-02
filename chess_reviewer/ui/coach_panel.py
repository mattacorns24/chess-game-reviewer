"""Coach panel: a pinned card for the position on the board, plus a history of explained moves.

Every explanation and follow-up question belongs to a position key (supplied by the
review page). Navigating swaps the card to that position's thread instead of
appending to one long log.
"""
from __future__ import annotations

import html
import re
from dataclasses import dataclass, field
from typing import Hashable

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QColor, QTextCursor
from PySide6.QtWidgets import (QComboBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QPushButton, QTextBrowser, QToolButton,
                               QVBoxLayout, QWidget)

from ..agent.personas import PERSONAS, get_persona
from ..engine.classify import Label
from .icons import avatar, icon
from .theme import BASE, LABEL_COLORS, LINE, MUTED, RAISED, SIDE_LINE, TEXT, label_text, tint

Key = Hashable


@dataclass
class Entry:
    kind: str  # "explain" | "qa"
    persona: str
    question: str = ""
    text: str = ""
    notes: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    failed: bool = False
    done: bool = False


_DOC_CSS = f"""
p {{ margin: 0; }}
a {{ color: {SIDE_LINE}; }}
"""


class CoachPanel(QWidget):
    personaChanged = Signal(str)
    questionAsked = Signal(str)
    explainRequested = Signal()
    retryRequested = Signal()
    historySelected = Signal(int)  # position index
    showTacticRequested = Signal()

    def __init__(self, persona_id: str, parent=None):
        super().__init__(parent)
        self.threads: dict[Key, list[Entry]] = {}
        self.key: Key | None = None
        self._hint = ""
        self._busy = False
        self._history_keys: list[Key] = []

        # ---- header: avatar, title, meta, history toggle, persona
        self.title = QLabel("Coach")
        self.title.setStyleSheet(f"font-weight: 600; font-size: 14px; color: {TEXT};")
        self.meta = QLabel("")
        self.meta.setStyleSheet(f"color: {MUTED};")
        self.history_btn = QToolButton()
        self.history_btn.setIcon(icon("list"))
        self.history_btn.setText("History")
        self.history_btn.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.history_btn.setCheckable(True)
        self.history_btn.setToolTip("Moves the coach has explained in this game")
        self.history_btn.setAccessibleName("Show explained moves")
        self.history_btn.toggled.connect(lambda on: self.history.setVisible(on))
        self.persona = QComboBox()
        self.persona.setAccessibleName("Coach persona")
        for p in PERSONAS.values():
            self.persona.addItem(avatar(p.initials, p.accent, 16), p.name, p.id)
        self.persona.setCurrentIndex(max(0, self.persona.findData(persona_id)))
        self.persona.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        self.persona.currentIndexChanged.connect(self._persona_changed)
        top = QHBoxLayout()
        top.setSpacing(8)
        top.addWidget(self.title)
        top.addWidget(self.meta)
        top.addStretch(1)
        top.addWidget(self.history_btn)
        top.addWidget(self.persona)

        # ---- history (collapsed by default)
        self.history = QListWidget()
        self.history.setMaximumHeight(130)
        self.history.setVisible(False)
        self.history.setAccessibleName("Explained moves")
        self.history.itemActivated.connect(self._history_clicked)
        self.history.itemClicked.connect(self._history_clicked)

        # ---- the card for the current position
        self.card = QFrame()
        self.card.setObjectName("coachCard")
        self.move_title = QLabel("")
        self.move_title.setStyleSheet(f"font-weight: 600; font-size: 15px; color: {TEXT};")
        self.pill = QLabel("")
        self.pill.setVisible(False)
        self.subtitle = QLabel("")
        self.subtitle.setTextFormat(Qt.RichText)
        self.subtitle.setStyleSheet(f"color: {MUTED};")
        head = QHBoxLayout()
        head.setSpacing(8)
        head.addWidget(self.move_title)
        head.addWidget(self.pill)
        head.addStretch(1)
        head.addWidget(self.subtitle)

        self.body = QTextBrowser()
        self.body.setOpenLinks(False)
        self.body.anchorClicked.connect(self._anchor)
        self.body.setFrameShape(QFrame.NoFrame)
        self.body.document().setDefaultStyleSheet(_DOC_CSS)
        self.body.document().setDocumentMargin(2)
        self.body.setStyleSheet("QTextBrowser { background: transparent; font-size: 13px; }")
        self.body.setAccessibleName("Coach explanation")

        self.explain_btn = QPushButton("Explain this move")
        self.explain_btn.setObjectName("primary")
        self.explain_btn.setCursor(Qt.PointingHandCursor)
        self.explain_btn.setToolTip("Ask the coach to explain this move (X)")
        self.explain_btn.clicked.connect(self.explainRequested)
        self.explain_btn.setVisible(False)
        self.tactic_btn = QPushButton("Show tactic")
        self.tactic_btn.setToolTip("Play the opponent's punishing line on the board (T). Esc returns to the game.")
        self.tactic_btn.setCursor(Qt.PointingHandCursor)
        self.tactic_btn.clicked.connect(self.showTacticRequested)
        self.tactic_btn.setVisible(False)
        action = QHBoxLayout()
        action.addWidget(self.explain_btn)
        action.addWidget(self.tactic_btn)
        action.addStretch(1)

        cl = QVBoxLayout(self.card)
        cl.setContentsMargins(14, 12, 14, 12)
        cl.setSpacing(8)
        cl.addLayout(head)
        cl.addWidget(self.body, 1)
        cl.addLayout(action)

        # ---- follow-up input
        self.input = QLineEdit()
        self.input.setPlaceholderText("Ask the coach about this position, or type a move like Nf3 to try it")
        self.input.setAccessibleName("Ask the coach")
        self.input.returnPressed.connect(self._send)
        self.send = QPushButton("Ask")
        self.send.clicked.connect(self._send)
        ask_row = QHBoxLayout()
        ask_row.addWidget(self.input, 1)
        ask_row.addWidget(self.send)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 4, 0, 0)
        lay.setSpacing(8)
        lay.addLayout(top)
        lay.addWidget(self.history)
        lay.addWidget(self.card, 1)
        lay.addLayout(ask_row)

        self._apply_persona()
        self._style_card(None)

    # ------------------------------------------------------------------ persona
    @property
    def persona_id(self) -> str:
        return self.persona.currentData()

    def _persona_changed(self, _i: int) -> None:
        self._apply_persona()
        self.personaChanged.emit(self.persona_id)

    def set_persona(self, pid: str) -> None:
        self.persona.blockSignals(True)
        self.persona.setCurrentIndex(max(0, self.persona.findData(pid)))
        self.persona.blockSignals(False)
        self._apply_persona()

    def _apply_persona(self) -> None:
        p = get_persona(self.persona_id)
        self.title.setToolTip(f"Coaching as {p.name}")

    # ------------------------------------------------------------------ card
    def _style_card(self, label: Label | None) -> None:
        color = LABEL_COLORS.get(label) if label else None
        border = tint(color, 0.55, RAISED) if color else LINE
        bg = tint(color, 0.035, RAISED) if color else RAISED
        self.card.setStyleSheet(
            f"QFrame#coachCard {{ background: {bg}; border: 1px solid {border}; border-radius: 8px; }}")
        if label:
            fg = label_text(label)
            self.pill.setText(f"{label.value} {label.symbol}".strip())
            self.pill.setStyleSheet(
                f"color: {fg}; background: {tint(LABEL_COLORS[label], 0.22, BASE)};"
                f" border-radius: 4px; padding: 1px 7px; font-weight: 600;")
            self.pill.setAccessibleName(f"Move rated {label.value}")
        self.pill.setVisible(label is not None)

    def show_position(self, key: Key, title: str, label: Label | None, subtitle: str = "",
                      hint: str = "", explainable: bool = False) -> None:
        """Point the card at a position. `hint` shows when the thread is empty."""
        self.key = key
        self._hint = hint
        self._explainable = explainable
        self.move_title.setText(title)
        self.subtitle.setText(subtitle)
        self._style_card(label)
        self._render()
        self._update_explain_btn()
        self._select_history(key)

    def _update_explain_btn(self) -> None:
        show = getattr(self, "_explainable", False) and not self.has_explanation(self.key, self.persona_id)
        if show:
            p = get_persona(self.persona_id)
            others = [e for e in self.threads.get(self.key, []) if e.kind == "explain" and e.done and not e.failed]
            self.explain_btn.setText(f"Explain as {p.name}" if others else "Explain this move")
        self.explain_btn.setVisible(show)
        self.explain_btn.setEnabled(not self._busy)

    def refresh(self) -> None:
        self._update_explain_btn()

    # ------------------------------------------------------------------ threads
    def has_any_explanation(self, key: Key) -> bool:
        """A finished explanation by any persona: the tactic arrows unlock once the move is explained."""
        return any(e.kind == "explain" and e.done and not e.failed for e in self.threads.get(key, []))

    def set_tactic_available(self, available: bool) -> None:
        self.tactic_btn.setVisible(available)

    def has_explanation(self, key: Key, persona: str) -> bool:
        return any(e.kind == "explain" and e.persona == persona and e.done and not e.failed
                   for e in self.threads.get(key, []))

    def begin_explain(self, key: Key) -> None:
        self.threads.setdefault(key, []).append(Entry("explain", self.persona_id))
        self._changed(key)

    def begin_question(self, key: Key, question: str) -> None:
        self.threads.setdefault(key, []).append(Entry("qa", self.persona_id, question=question))
        self._changed(key)

    def append(self, key: Key, text: str) -> None:
        if self.threads.get(key):
            self.threads[key][-1].text += text
            self._changed(key)

    def set_text(self, key: Key, text: str) -> None:
        """Replace the streamed text of the latest entry with the final, cleaned answer."""
        if self.threads.get(key) and text and self.threads[key][-1].text != text:
            self.threads[key][-1].text = text
            self._changed(key)

    def note(self, key: Key, text: str) -> None:
        if self.threads.get(key):
            self.threads[key][-1].notes.append(text)
            self._changed(key)

    def finish(self, key: Key, warnings: list[str] | None = None, failed: bool = False,
               history_label: tuple[int, str, Label] | None = None) -> None:
        """history_label = (position index, "6… Nf6", label) adds the move to History."""
        if not self.threads.get(key):
            return
        e = self.threads[key][-1]
        e.warnings, e.failed, e.done = list(warnings or []), failed, True
        if history_label and not failed and e.kind == "explain":
            self._add_history(key, *history_label)
        self._changed(key)
        self._update_explain_btn()

    def clear(self) -> None:
        self.threads.clear()
        self._history_keys.clear()
        self.history.clear()
        self.history_btn.setText("History")
        self.key = None

    def _changed(self, key: Key) -> None:
        if key == self.key:
            self._render(follow=True)

    # ------------------------------------------------------------------ rendering
    def _render(self, follow: bool = False) -> None:
        entries = self.threads.get(self.key, [])
        if not entries:
            self.body.setHtml(f"<p style='color:{MUTED}; line-height:140%'>{self._hint}</p>")
            return
        parts = []
        for i, e in enumerate(entries):
            p = get_persona(e.persona)
            top = "16px" if i else "0"
            if e.kind == "qa":
                parts.append(f"<p style='margin-top:{top}'><span style='color:{SIDE_LINE}; font-weight:600'>You</span>"
                             f"&nbsp; <span style='color:{TEXT}'>{html.escape(e.question)}</span></p>")
                top = "6px"
            parts.append(f"<p style='margin-top:{top}'><span style='color:{p.accent}; font-weight:600'>"
                         f"{html.escape(p.name)}</span></p>")
            if e.notes:
                parts.append(f"<p style='color:{MUTED}; font-style:italic; margin-top:2px'>"
                             f"{html.escape(' · '.join(e.notes))}</p>")
            text = e.text
            if e.kind == "explain" and not e.done:
                # An explanation is one paragraph; a new paragraph mid-stream means the model
                # is redrafting, so show only the latest (the final text is cleaned on finish).
                text = re.split(r"\n\s*\n", text.strip())[-1] if text.strip() else ""
            if text:
                body = html.escape(text).replace("\n\n", "</p><p style='margin-top:8px; line-height:145%'>")
                parts.append(f"<p style='margin-top:4px; line-height:145%; color:{TEXT}'>{body}</p>")
            elif not e.done:
                parts.append(f"<p style='margin-top:4px; color:{MUTED}'>Thinking…</p>")
            for w in e.warnings:
                parts.append(f"<p style='margin-top:6px; color:{MUTED}; font-size:12px'>Note: {html.escape(w)}</p>")
            if e.failed and i == len(entries) - 1:
                parts.append(f"<p style='margin-top:6px'><a href='retry:'>Try again</a></p>")
        bar = self.body.verticalScrollBar()
        at_bottom = bar.value() >= bar.maximum() - 4
        self.body.setHtml("".join(parts))
        if follow and (at_bottom or not entries[-1].done):
            self.body.moveCursor(QTextCursor.End)
            bar.setValue(bar.maximum())

    def _anchor(self, url: QUrl) -> None:
        if url.toString() == "retry:":
            self.retryRequested.emit()

    # ------------------------------------------------------------------ history
    def _add_history(self, key: Key, pos: int, text: str, label: Label) -> None:
        if key in self._history_keys:
            return
        self._history_keys.append(key)
        item = QListWidgetItem(f"{text}   {label.value}")
        item.setForeground(QColor(label_text(label)))
        item.setData(Qt.UserRole, pos)
        # keep game order
        row = sum(1 for i in range(self.history.count()) if self.history.item(i).data(Qt.UserRole) < pos)
        self.history.insertItem(row, item)
        self.history_btn.setText(f"History ({self.history.count()})")

    def _history_clicked(self, item: QListWidgetItem) -> None:
        self.historySelected.emit(item.data(Qt.UserRole))

    def _select_history(self, key: Key) -> None:
        self.history.blockSignals(True)
        self.history.clearSelection()
        if key in self._history_keys:
            pos = key[1] if isinstance(key, tuple) and len(key) > 1 else None
            for i in range(self.history.count()):
                if self.history.item(i).data(Qt.UserRole) == pos:
                    self.history.setCurrentRow(i)
        self.history.blockSignals(False)

    # ------------------------------------------------------------------ input
    def _send(self) -> None:
        q = self.input.text().strip()
        if q and self.send.isEnabled():
            self.input.clear()
            self.questionAsked.emit(q)

    def set_busy(self, busy: bool) -> None:
        self._busy = busy
        self.send.setEnabled(not busy)
        self.send.setText("Thinking…" if busy else "Ask")
        self._update_explain_btn()

    def set_chat_enabled(self, enabled: bool, reason: str = "") -> None:
        self.input.setPlaceholderText(
            "Ask the coach about this position, or type a move like Nf3 to try it" if enabled
            else f"Type a move like Nf3 to try it ({reason})")
