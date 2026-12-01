"""Settings: model, persona, effort, engine strength, saved accounts."""
from __future__ import annotations

from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout,
                               QLabel, QListWidget, QPushButton, QSpinBox, QVBoxLayout)

from ..agent.personas import PERSONAS
from ..config import MODELS, Settings, has_api_key

MODEL_LABELS = {
    MODELS["haiku"]: "Haiku 5.5 (~1¢/game, fastest)",
    MODELS["sonnet"]: "Sonnet 5.5 (~3¢/game, recommended)",
    MODELS["opus"]: "Opus 5.5 (~6¢/game, deepest)",
}


class SettingsDialog(QDialog):
    def __init__(self, settings: Settings, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.settings = settings
        form = QFormLayout()

        self.model = QComboBox()
        for mid, label in MODEL_LABELS.items():
            self.model.addItem(label, mid)
        self.model.setCurrentIndex(max(0, self.model.findData(settings.model)))
        form.addRow("Coach model", self.model)

        self.persona = QComboBox()
        for p in PERSONAS.values():
            self.persona.addItem(p.name, p.id)
        self.persona.setCurrentIndex(max(0, self.persona.findData(settings.persona)))
        form.addRow("Coach persona", self.persona)

        self.effort = QComboBox()
        for e in ("low", "medium", "high"):
            self.effort.addItem(e.capitalize(), e)
        self.effort.setCurrentIndex(max(0, self.effort.findData(settings.effort)))
        form.addRow("Coach thinking effort", self.effort)

        self.fast = QDoubleSpinBox(minimum=0.05, maximum=5.0, singleStep=0.05, suffix=" s", value=settings.fast_time)
        form.addRow("Quick scan time per move", self.fast)
        self.deep = QDoubleSpinBox(minimum=0.5, maximum=30.0, singleStep=0.5, suffix=" s", value=settings.deep_time)
        form.addRow("Deep look per critical move", self.deep)
        self.depth = QSpinBox(minimum=8, maximum=40, value=int(settings.deep_depth))
        self.depth.setToolTip("Stockfish stops searching at this depth, in the live eval bar and the game "
                              "analysis. Each step is one half-move. Higher is stronger but slower.")
        form.addRow("Stop thinking at depth", self.depth)

        key = "found in .env" if has_api_key() else "not set — coach runs offline"
        form.addRow("Anthropic API key", QLabel(key))

        self.accounts = QListWidget()
        for a in settings.accounts:
            self.accounts.addItem(f"{a['platform']}: {a['username']}")
        remove = QPushButton("Remove selected account")
        remove.clicked.connect(lambda: self.accounts.takeItem(self.accounts.currentRow()))

        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)

        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(QLabel("Saved accounts (used to tell which side you played):"))
        lay.addWidget(self.accounts)
        lay.addWidget(remove)
        lay.addWidget(buttons)

    def _save(self) -> None:
        s = self.settings
        s.model = self.model.currentData()
        s.persona = self.persona.currentData()
        s.effort = self.effort.currentData()
        s.fast_time = self.fast.value()
        s.deep_time = self.deep.value()
        s.deep_depth = self.depth.value()
        keep = {self.accounts.item(i).text() for i in range(self.accounts.count())}
        s.accounts = [a for a in s.accounts if f"{a['platform']}: {a['username']}" in keep]
        s.save()
        self.accept()
