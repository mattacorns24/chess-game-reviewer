"""Offline explanations built only from the fact sheet (no LLM)."""
from __future__ import annotations

import re

from ..engine.facts import FactSheet


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:] if s else s


def _join(items: list[str]) -> str:
    items = [i for i in items if i]
    if not items:
        return ""
    if len(items) == 1:
        return items[0]
    return "; ".join(items[:-1]) + "; and " + items[-1]


def _verdict(problem: str) -> str:
    """Fact-sheet phrasing -> a direct sentence: "it leaves the knight on f6 hanging" ->
    "This move leaves the knight on f6 hanging." """
    p = problem.strip().rstrip(".")
    if p.startswith("it "):
        p = "This move " + p[3:]
    p = p.replace(" can answer ", " answers ", 1)
    m = re.match(r"after the best reply \w+ loses (.+)", p)
    if m:
        p = f"This move loses {m.group(1)}"
    return _cap(p) + "."


def render(fs: FactSheet, heading: bool = True) -> str:
    """heading=False drops the "12. Nf3 — Mistake." lead for UIs that show it already."""
    parts = [f"{fs.move_label} — {fs.label}."] if heading else []

    if fs.is_error:
        # Verdict first ("This move hangs ..."), then the better move, then at most one tactic line.
        problems = [_verdict(p) for p in fs.played_move_problems]
        verdict = problems[0] if problems else "This move makes the position worse."
        parts.append(verdict)
        if fs.best:
            idea = fs.best_move_ideas[0] if fs.best_move_ideas else ""
            parts.append(f"Better was {fs.best}" + (f": {idea}." if idea else "."))
        tactic = next((p for p in problems[1:] if " answers " in p), None)
        if tactic:
            parts.append(tactic)
    elif fs.label in ("Brilliant", "Great"):
        why = _join(list(dict.fromkeys(fs.played_move_positives + fs.best_move_ideas)))
        parts.append(f"{fs.played} was the strongest move" + (f": {why}." if why else "."))
        if fs.label == "Great" and fs.alternatives:
            parts.append(f"Other moves were clearly worse ({', '.join(fs.alternatives[:2])}).")
    elif fs.label == "Book":
        parts.append("Known opening theory.")
    else:
        if fs.best and fs.best != fs.played:
            parts.append(f"Fine move. The engine slightly preferred {fs.best}.")
        else:
            pos = _join(fs.played_move_positives)
            parts.append(f"Solid. {_cap(pos)}." if pos else "Solid.")

    if fs.context:
        parts.append(_cap(_join(fs.context)) + ".")
    return " ".join(parts)
