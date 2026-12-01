"""Offline explanations built only from the fact sheet (no LLM)."""
from __future__ import annotations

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


def render(fs: FactSheet, heading: bool = True) -> str:
    """heading=False drops the "12. Nf3 — Mistake." lead for UIs that show it already."""
    line = " ".join(fs.best_line[:6])
    parts = [f"{fs.move_label} — {fs.label}."] if heading else []

    if fs.is_error:
        parts.append(f"{_cap(_join(fs.played_move_problems))}.")
        if fs.best:
            idea = _join(fs.best_move_ideas)
            parts.append(f"Best was {fs.best}" + (f": {idea}." if idea else "."))
            if line:
                parts.append(f"Engine line: {line}.")
        parts.append(f"Eval {fs.eval_before} → {fs.eval_after}.")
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
