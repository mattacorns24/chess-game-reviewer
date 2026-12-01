"""App settings: .env for secrets, settings.json for preferences."""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SETTINGS_PATH = PROJECT_ROOT / "settings.json"

load_dotenv(PROJECT_ROOT / ".env")

MODELS = {
    "haiku": "claude-haiku-5-5",
    "sonnet": "claude-sonnet-5-5",
    "opus": "claude-opus-5-5",
}
DEFAULT_MODEL = MODELS["sonnet"]


@dataclass
class Settings:
    model: str = DEFAULT_MODEL
    persona: str = "coach"
    effort: str = "medium"
    usernames: list[str] = field(default_factory=list)  # extra names that are "you"
    accounts: list[dict] = field(default_factory=list)  # [{"platform": "chess.com"|"lichess", "username": str}]
    last_platform: str = "chess.com"
    stockfish_path: str | None = None
    fast_time: float = 0.3
    deep_depth: int = 22
    deep_time: float = 2.0
    voice_enabled: bool = False

    @classmethod
    def load(cls) -> "Settings":
        s = cls()
        if SETTINGS_PATH.exists():
            data = json.loads(SETTINGS_PATH.read_text())
            for k, v in data.items():
                if hasattr(s, k):
                    setattr(s, k, v)
        if env_model := os.environ.get("CHESS_REVIEWER_MODEL"):
            s.model = MODELS.get(env_model, env_model)
        return s

    @property
    def all_usernames(self) -> list[str]:
        return list(dict.fromkeys(self.usernames + [a["username"] for a in self.accounts]))

    def accounts_for(self, platform: str) -> list[str]:
        return [a["username"] for a in self.accounts if a.get("platform") == platform]

    def remember(self, platform: str, username: str) -> None:
        username = username.strip()
        if username and username.lower() not in (u.lower() for u in self.accounts_for(platform)):
            self.accounts.append({"platform": platform, "username": username})

    def forget(self, platform: str, username: str) -> None:
        self.accounts = [a for a in self.accounts
                         if not (a.get("platform") == platform and a["username"].lower() == username.lower())]

    def save(self) -> None:
        SETTINGS_PATH.write_text(json.dumps(asdict(self), indent=2))


def has_api_key() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY", "").strip())
