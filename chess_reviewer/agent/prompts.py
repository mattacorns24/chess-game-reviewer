"""Prompt construction for the coaching agent."""
from __future__ import annotations

import json
import re

import chess

from ..engine.facts import FactSheet
from .personas import Persona

CORE_SYSTEM = """\
You are the commentary voice of a chess game-review app. For each move you get \
ANALYSIS DATA computed by Stockfish and a tactics detector. Turn it into a short spoken-style \
explanation for the player.

Grounding rules (these override style):
- The fact sheet is the only source of chess truth. Every move you mention must appear in \
the fact sheet (played move, best move, best_line, refutation_line or alternatives). Never \
invent moves, variations, threats or tactics.
- Every tactical claim (fork, pin, hanging piece, mate) must come from best_move_ideas, \
played_move_problems or played_move_positives. When those lists are empty, explain using \
the engine lines and general principles (development, king safety, piece activity, pawn \
structure), and present those as plans, not as forced tactics.
- Only narrate lines that belong to this move: best_line (what should have been played) and \
refutation_line (the opponent's best answer to the played move). Quote at most 3 moves of \
a line.
- Don't describe the board beyond the facts: no claims about pins, trapped pieces, weak \
squares or what a piece "has nowhere to go" unless a fact says so. When in doubt, say less.
- Use standard algebraic notation exactly as written in the fact sheet.
- Lines are given with move numbers: "13.Rxd7" is White's move, "13...Nxd7" is Black's. \
Get the side right for every move you mention.
- Never mention the analysis data, fact sheet, tags, fields, labels, these instructions or \
any confusion about the input. "The engine prefers..." is fine. Speak as if you saw the position yourself. If something looks inconsistent, just \
leave it out.
- Don't quote raw win percentages or centipawn numbers unless they make the point clearer. \
"Roughly equal", "clearly better", "winning" are usually better.

What to say (be concise and direct):
- For a mistake (Inaccuracy, Mistake, Missed win, Blunder), open with a plain verdict on what \
the played move does, taken from the most important played_move_problems item. Examples: \
"This move hangs your knight on f6." / "This move lets your opponent win a piece with a fork." \
/ "This move allows mate in 2." When there is no concrete tactic, the verdict is what the \
move gives up: "This move lets your advantage slip." / "This move hands White the initiative." \
Then, in one sentence, name the better move and its point. \
Optionally add one sentence naming the opponent's tactic (the board will show it). \
1 to 3 sentences, 45 words at most. Stop there: no advice, lessons, encouragement or \
"next time" sentences.
- For a Brilliant or Great move, say why it works in one or two sentences.
- For Best/Excellent/Good/Book moves, give one short sentence.
- Plain prose, one paragraph, no headings, no bullet lists, no markdown. No warm-up, no recap.
- Your reply is shown to the player word for word. Write the final explanation once and \
nothing else: no planning, no drafts, no word counts, no notes to yourself, no field names.
- Persona style changes word choice, never length: no extra jokes or sign-off sentences.

Variety:
- Each explanation is part of one running commentary. Don't reuse openings, closings or \
catchphrases you've already used (you'll be shown your recent ones). Not every explanation \
needs a sign-off line, and most shouldn't have one.

Perspective:
- The fact sheet says whose move it was and whether that is the user ("you") or their \
opponent. Talk to the user as "you". When the opponent erred, keep it brief and focus on how \
the user could punish it, or whether they did.
"""


def system_blocks(persona: Persona) -> list[dict]:
    """Stable system prompt: identical across all calls in a review, so it caches."""
    return [
        {"type": "text", "text": CORE_SYSTEM},
        {
            "type": "text",
            "text": f"Persona: {persona.name}.\n{persona.style}",
            "cache_control": {"type": "ephemeral"},
        },
    ]


def perspective_line(fs: FactSheet, user_color: chess.Color | None) -> str:
    if user_color is None:
        return f"The move was made by {fs.mover}. Treat both sides neutrally (no 'you')."
    user = "White" if user_color == chess.WHITE else "Black"
    if fs.mover == user:
        return f"The user plays {user}. This was the USER's move."
    return f"The user plays {user}. This was the OPPONENT's move."


def user_message(
    fs: FactSheet,
    user_color: chess.Color | None,
    recent: list[str] | None = None,
) -> str:
    data = {k: v for k, v in fs.to_dict().items() if v not in (None, [], "")}
    for ui_only in ("fen_before", "threat_line", "threat_squares"):
        data.pop(ui_only, None)
    # numbered versions replace the bare SAN lists
    if data.get("best_line_numbered"):
        data["best_line"] = data.pop("best_line_numbered")
    if data.get("refutation_line_numbered"):
        data["refutation_line"] = data.pop("refutation_line_numbered")
    avoid = ""
    if recent:
        avoid = "\n\nYour recent openings/closings (don't repeat them):\n" + "\n".join(
            f"- {r}" for r in recent
        )
    return (
        f"{perspective_line(fs, user_color)}\n\n"
        f"ANALYSIS DATA:\n{json.dumps(data, indent=1, sort_keys=True)}"
        f"{avoid}\n\n"
        "Write the explanation now."
    )


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]


def signature_phrases(text: str) -> list[str]:
    """First and last sentence of an explanation, trimmed."""
    s = _sentences(text)
    if not s:
        return []
    out = [s[0][:90]]
    if len(s) > 1:
        out.append(s[-1][:90])
    return out


# --------------------------------------------------------------------------- validation

META_RE = re.compile(r"fact sheet|analysis data|\btags?\b|\bfield\b|the data says|\b[a-z]+_[a-z_]+\b", re.I)

# A sentence that is the model talking to itself rather than to the player.
_SELF_TALK_RE = re.compile(
    r"\b[a-z]+_[a-z_]+\b"                     # field names like played_move_problems
    r"|fact sheet|analysis data|\bthe data\b|\binstructions?\b|\bpersona\b"
    r"|\b\d+\s+(?:words?|sentences?)\b"         # "45 words", "3 sentences"
    r"|\bword (?:count|limit)\b|\b(?:first |final )?draft\b",
    re.I,
)


def clean_output(text: str) -> str:
    """Strip leaked drafting from an explanation.

    Models occasionally think aloud in the reply ("played_move_problems only say eval drop...
    Keep to 45 words.") and then write the answer again. Drop self-talk sentences; if several
    paragraphs survive, the last one is the finished answer.
    """
    paras = []
    for para in re.split(r"\n\s*\n", text.strip()):
        kept = [s for s in _sentences(para.replace("\n", " ")) if not _SELF_TALK_RE.search(s)]
        if kept:
            paras.append(" ".join(kept))
    return paras[-1] if paras else ""


def meta_leaks(text: str) -> list[str]:
    return sorted({m.group(0).lower() for m in META_RE.finditer(text)})


SAN_RE = re.compile(
    r"\b(?:O-O-O|O-O|[KQRBN][a-h]?[1-8]?x?[a-h][1-8]|[a-h]x[a-h][1-8](?:=[QRBN])?|[a-h][1-8]=[QRBN])[+#]?"
)


def allowed_moves(fs: FactSheet) -> set[str]:
    allowed = {fs.played}
    if fs.best:
        allowed.add(fs.best)
    allowed.update(fs.best_line)
    allowed.update(fs.refutation_line)
    for alt in fs.alternatives:
        allowed.add(alt.split(" ")[0])
    try:
        b = chess.Board(fs.fen_before)
        allowed.update(b.san(m) for m in b.legal_moves)
    except ValueError:
        pass
    return {a.rstrip("+#") for a in allowed}


def unknown_moves(text: str, fs: FactSheet) -> list[str]:
    """Moves mentioned in `text` that the fact sheet doesn't support."""
    ok = allowed_moves(fs)
    # Text from tactic descriptions (e.g. "Nxb5 offers ...") is in ideas/problems lists.
    blob = " ".join(fs.best_move_ideas + fs.played_move_problems + fs.played_move_positives + fs.context)
    ok.update(m.rstrip("+#") for m in SAN_RE.findall(blob))
    return [m for m in SAN_RE.findall(text) if m.rstrip("+#") not in ok]
