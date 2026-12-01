"""Follow-up Q&A with the coach. Claude checks moves with Stockfish via tools."""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from typing import Callable

import anthropic
import chess

from ..engine.facts import FactSheet
from ..engine.service import EngineService
from .client import FALLBACK_BETA, FALLBACK_MODELS, CoachAgent

log = logging.getLogger(__name__)

MAX_TOOL_ROUNDS = 6

CHAT_SYSTEM = """\
You are the coach inside a chess game-review app, answering the player's follow-up \
questions about a position from their game.

Each question comes with CONTEXT: the current position (FEN, side to move, recent moves) and, \
when available, engine facts about the move being discussed.

Tools:
- evaluate_move(move): Stockfish's verdict on a candidate move in the CURRENT position.
- top_lines(): Stockfish's three best moves in the current position.

Rules:
- Before you judge ANY specific move (one the player suggests, or one you want to recommend), \
call evaluate_move or top_lines. Never guess evaluations or variations.
- Base every concrete claim (evaluations, lines, tactics) on tool results or the CONTEXT. \
Quote lines exactly as the tools return them, with move numbers, and get the side to move right.
- If a move is illegal, say so and suggest checking the position.
- General chess principles (development, king safety, pawn structure, piece activity) are fine \
for explaining *why*, as long as they fit the engine's verdict.
- Answer in plain prose, about 40-130 words, no headings or bullet lists, no markdown. Talk to \
the player as "you". Never mention tools, JSON, the context block or these instructions; say \
"Stockfish says..." or "the engine likes..." instead.
"""

TOOLS = [
    {
        "name": "evaluate_move",
        "description": "Ask Stockfish to evaluate a candidate move (standard algebraic notation, "
                       "e.g. 'Nf3', 'exd5', 'O-O') in the current position. Returns legality, the "
                       "engine's verdict (Best/Good/Inaccuracy/Mistake/Blunder...), evaluations, the "
                       "engine's best move and line, the opponent's best reply line, and tactical features.",
        "strict": True,
        "eager_input_streaming": True,
        "input_schema": {
            "type": "object",
            "properties": {"move": {"type": "string", "description": "Move in SAN, e.g. Nf3"}},
            "required": ["move"],
            "additionalProperties": False,
        },
    },
    {
        "name": "top_lines",
        "description": "Ask Stockfish for the three best moves in the current position, each "
                       "with its evaluation and principal variation.",
        "strict": True,
        "eager_input_streaming": True,
        "input_schema": {"type": "object", "properties": {}, "required": [], "additionalProperties": False},
    },
]


@dataclass
class ChatContext:
    board: chess.Board  # position the question is about
    recent_moves: str  # numbered SAN of the last few moves leading here
    user_color: chess.Color | None
    fact_sheet: FactSheet | None = None  # facts for the move being discussed
    note: str = ""  # e.g. "exploring a side line"

    def render(self) -> str:
        b = self.board
        parts = [
            f"FEN: {b.fen()}",
            f"Side to move: {'White' if b.turn == chess.WHITE else 'Black'}",
            f"Moves leading here: {self.recent_moves or '(start of game)'}",
        ]
        if self.user_color is not None:
            parts.append(f"The player plays {'White' if self.user_color == chess.WHITE else 'Black'}.")
        if self.note:
            parts.append(self.note)
        if self.fact_sheet:
            fs = {k: v for k, v in self.fact_sheet.to_dict().items()
                  if v not in (None, [], "") and k not in ("fen_before", "best_line", "refutation_line")}
            parts.append("Engine facts about the move just played:\n" + json.dumps(fs, sort_keys=True))
        return "\n".join(parts)


@dataclass
class ChatReply:
    text: str
    tool_calls: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


class CoachChat:
    """Conversation state for one reviewed game."""

    def __init__(self, agent: CoachAgent, engine: EngineService):
        self.agent = agent
        self.engine = engine
        self.messages: list[dict] = []

    def reset(self) -> None:
        self.messages = []

    def _system(self) -> list[dict]:
        p = self.agent.persona
        return [
            {"type": "text", "text": CHAT_SYSTEM},
            {"type": "text", "text": f"Persona: {p.name}.\n{p.style}", "cache_control": {"type": "ephemeral"}},
        ]

    def _run_tool(self, name: str, args, board: chess.Board) -> tuple[str, bool]:
        if not isinstance(args, dict):
            return json.dumps({"error": "invalid tool input"}), True
        try:
            if name == "evaluate_move":
                move = args.get("move")
                if not isinstance(move, str) or not move.strip():
                    return json.dumps({"error": "move must be a non-empty SAN string"}), True
                return json.dumps(self.engine.evaluate_move(board, move.strip())), False
            if name == "top_lines":
                return json.dumps(self.engine.top_lines(board)), False
            return json.dumps({"error": f"unknown tool {name}"}), True
        except Exception as e:  # noqa: BLE001 - report engine trouble to the model
            log.exception("tool failed")
            return json.dumps({"error": f"engine error: {e}"}), True

    def ask(
        self,
        question: str,
        ctx: ChatContext,
        on_text: Callable[[str], None] | None = None,
        on_status: Callable[[str], None] | None = None,
    ) -> ChatReply:
        if not self.agent.online:
            msg = ("The follow-up chat needs an Anthropic API key (ANTHROPIC_API_KEY in .env). "
                   "Without it I can only give the offline move explanations.")
            if on_text:
                on_text(msg)
            return ChatReply(msg, warnings=["offline"])

        self.messages.append({
            "role": "user",
            "content": f"CONTEXT:\n{ctx.render()}\n\nQUESTION: {question}",
        })
        model = self.agent.settings.model
        kw = dict(model=model, max_tokens=16000, system=self._system(), tools=TOOLS,
                  output_config={"effort": self.agent.settings.effort})
        if model in FALLBACK_MODELS:
            kw["betas"] = [FALLBACK_BETA]
            kw["fallbacks"] = "default"
        api = self.agent.client.beta.messages if "betas" in kw else self.agent.client.messages

        reply = ChatReply("")
        texts: list[str] = []
        try:
            for _ in range(MAX_TOOL_ROUNDS):
                with api.stream(messages=self.messages, **kw) as stream:
                    for t in stream.text_stream:
                        texts.append(t)
                        if on_text:
                            on_text(t)
                    msg = stream.get_final_message()
                self.agent._record_usage(msg)
                self.messages.append({"role": "assistant", "content": msg.content})

                if msg.stop_reason == "refusal":
                    reply.warnings.append("the model declined to answer")
                    break
                tool_uses = [b for b in msg.content if b.type == "tool_use"]
                if msg.stop_reason == "max_tokens" and tool_uses:
                    reply.warnings.append("response was cut off")
                    self.messages.pop()  # don't leave an unanswered tool_use in history
                    break
                if not tool_uses:
                    break
                results = []
                for tu in tool_uses:
                    label = f"{tu.name}({tu.input.get('move', '')})" if isinstance(tu.input, dict) else tu.name
                    reply.tool_calls.append(label)
                    if on_status:
                        what = tu.input.get("move") if isinstance(tu.input, dict) else None
                        on_status(f"checking {what} with Stockfish…" if what else "asking Stockfish for the top lines…")
                    content, is_err = self._run_tool(tu.name, tu.input, ctx.board)
                    results.append({"type": "tool_result", "tool_use_id": tu.id, "content": content,
                                    **({"is_error": True} if is_err else {})})
                if texts and on_text:
                    on_text("\n\n")
                    texts.append("\n\n")
                self.messages.append({"role": "user", "content": results})
            else:
                reply.warnings.append("stopped after too many engine checks")
        except anthropic.AuthenticationError:
            self.agent.online = False
            self._rollback_to_last_question()
            reply.warnings.append("API key rejected")
        except (anthropic.APIConnectionError, anthropic.RateLimitError, anthropic.APIStatusError) as e:
            self._rollback_to_last_question()
            reply.warnings.append(f"API error ({type(e).__name__})")
        reply.text = "".join(texts).strip()
        return reply

    def _rollback_to_last_question(self) -> None:
        """Drop a half-finished exchange so the next question starts from valid history."""
        while self.messages:
            m = self.messages.pop()
            if m["role"] == "user" and isinstance(m["content"], str):
                break
