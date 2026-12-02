"""Claude-backed coaching agent with offline fallback."""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Callable

import anthropic
import chess

from ..config import Settings, has_api_key
from ..engine.facts import FactSheet
from . import prompts, templates
from .personas import get_persona

log = logging.getLogger(__name__)

FALLBACK_BETA = "server-side-fallback-2026-07-01"

# $ per million tokens: (input, output, cache_read)
PRICES = {
    "claude-haiku-5-5": (0.10, 0.50, 0.01),
    "claude-sonnet-5-5": (2.00, 10.00, 0.10),
    "claude-opus-5-5": (4.00, 20.00, 0.20),
}
# Models that accept server-side refusal fallbacks
FALLBACK_MODELS = {"claude-sonnet-5-5", "claude-opus-5-5"}


@dataclass
class Explanation:
    text: str
    source: str  # "claude" | "template"
    warnings: list[str] = field(default_factory=list)
    cost_usd: float = 0.0


@dataclass
class UsageTotals:
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    cost_usd: float = 0.0


class CoachAgent:
    def __init__(self, settings: Settings | None = None, client: anthropic.Anthropic | None = None):
        self.settings = settings or Settings.load()
        self.persona = get_persona(self.settings.persona)
        self.usage = UsageTotals()
        self.recent_phrases: list[str] = []  # for variety across a review
        self._client = client
        self.online = client is not None or has_api_key()

    @property
    def client(self) -> anthropic.Anthropic:
        if self._client is None:
            self._client = anthropic.Anthropic(max_retries=3)
        return self._client

    def set_persona(self, pid: str) -> None:
        self.persona = get_persona(pid)

    # ------------------------------------------------------------------ public
    def explain(
        self,
        fs: FactSheet,
        user_color: chess.Color | None = None,
        on_text: Callable[[str], None] | None = None,
    ) -> Explanation:
        if not self.online:
            return self._template(fs, on_text, "offline: no ANTHROPIC_API_KEY set")
        try:
            return self._claude(fs, user_color, on_text)
        except anthropic.AuthenticationError:
            self.online = False
            return self._template(fs, on_text, "API key rejected; using offline explanations")
        except (anthropic.APIConnectionError, anthropic.RateLimitError, anthropic.APIStatusError) as e:
            log.warning("Claude call failed: %s", e)
            return self._template(fs, on_text, f"API error ({type(e).__name__}); used offline explanation")

    # ------------------------------------------------------------------ internals
    def _template(self, fs, on_text, warning: str) -> Explanation:
        text = templates.render(fs, heading=False)
        if on_text:
            on_text(text)
        return Explanation(text, "template", [warning])

    def _request_kwargs(self, fs: FactSheet, user_color) -> dict:
        model = self.settings.model
        kw = dict(
            model=model,
            max_tokens=16000,
            system=prompts.system_blocks(self.persona),
            messages=[{"role": "user", "content": prompts.user_message(fs, user_color, self.recent_phrases[-6:])}],
            output_config={"effort": self.settings.effort},
        )
        if model in FALLBACK_MODELS:
            kw["betas"] = [FALLBACK_BETA]
            kw["fallbacks"] = "default"
        return kw

    def _claude(self, fs: FactSheet, user_color, on_text) -> Explanation:
        kw = self._request_kwargs(fs, user_color)
        api = self.client.beta.messages if "betas" in kw else self.client.messages
        parts: list[str] = []
        with api.stream(**kw) as stream:
            for text in stream.text_stream:
                parts.append(text)
                if on_text:
                    on_text(text)
            msg = stream.get_final_message()

        cost = self._record_usage(msg)
        if msg.stop_reason == "refusal":
            return self._template(fs, None, "model declined; used offline explanation")
        text = prompts.clean_output("".join(parts))
        if not text:
            return self._template(fs, None, "empty response; used offline explanation")
        self.recent_phrases.extend(prompts.signature_phrases(text))
        warnings = []
        if bad := prompts.unknown_moves(text, fs):
            warnings.append(f"mentions moves not in the engine facts: {', '.join(bad)}")
        if leaks := prompts.meta_leaks(text):
            warnings.append(f"mentions internal data ({', '.join(leaks)})")
        if msg.stop_reason == "max_tokens":
            warnings.append("response was cut off")
        return Explanation(text, "claude", warnings, cost)

    def _record_usage(self, msg) -> float:
        u = msg.usage
        inp = u.input_tokens or 0
        out = u.output_tokens or 0
        cr = getattr(u, "cache_read_input_tokens", 0) or 0
        cw = getattr(u, "cache_creation_input_tokens", 0) or 0
        p_in, p_out, p_cr = PRICES.get(msg.model, PRICES["claude-sonnet-5-5"])
        cost = (inp * p_in + cw * p_in * 1.25 + cr * p_cr + out * p_out) / 1_000_000
        t = self.usage
        t.calls += 1
        t.input_tokens += inp
        t.output_tokens += out
        t.cache_read_tokens += cr
        t.cache_write_tokens += cw
        t.cost_usd += cost
        return cost


def detect_user_color(headers: dict[str, str], usernames: list[str]) -> chess.Color | None:
    names = {u.strip().lower() for u in usernames if u.strip()}
    if not names:
        return None
    if headers.get("White", "").lower() in names:
        return chess.WHITE
    if headers.get("Black", "").lower() in names:
        return chess.BLACK
    return None
