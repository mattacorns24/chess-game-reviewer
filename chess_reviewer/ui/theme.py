"""Shared colors and small style helpers for the review UI."""
from ..engine.classify import Label

LABEL_COLORS = {
    Label.BRILLIANT: "#1baca6",
    Label.GREAT: "#5c8bb0",
    Label.BEST: "#81b64c",
    Label.EXCELLENT: "#81b64c",
    Label.GOOD: "#95a98a",
    Label.BOOK: "#a88865",
    Label.INACCURACY: "#e6b422",
    Label.MISTAKE: "#e58f2a",
    Label.MISSED_WIN: "#db6b3d",
    Label.BLUNDER: "#ca3431",
}
MARKED = {Label.BRILLIANT, Label.GREAT, Label.INACCURACY, Label.MISTAKE, Label.MISSED_WIN, Label.BLUNDER}
ERRORS = {Label.INACCURACY, Label.MISTAKE, Label.MISSED_WIN, Label.BLUNDER}
CRITICAL = ERRORS | {Label.BRILLIANT, Label.GREAT}  # what N/P jump between
BEST_ARROW = "#3f9c35"  # QtSvg ignores #RRGGBBAA alpha
THREAT_ARROW = "#d0453f"  # the opponent's punishing moves
THREAT_REPLY = "#8a8580"  # your forced replies inside that line
THREAT_FILL = "#e8a19a"  # pieces the tactic wins or attacks

# Surfaces (warm charcoal, matching the board margin)
WINDOW = "#312e2b"
BASE = "#262421"
RAISED = "#3a3633"  # cards, selected rows
LINE = "#4a4642"  # hairline borders
TEXT = "#e8e6e3"
# Secondary text. #a8a49e is >= 5:1 on WINDOW and >= 6:1 on BASE (WCAG AA for small text).
MUTED = "#a8a49e"
SIDE_LINE = "#8bb7e0"  # side-line mode accent
SIDE_LINE_BOARD = "#2b3a49"  # board margin while exploring a side line


def tint(hex_color: str, alpha: float, over: str = BASE) -> str:
    """Blend hex_color over a surface; QSS/QtSvg can't be trusted with alpha."""
    a = [int(hex_color[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(over[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x * alpha + y * (1 - alpha)):02x}" for x, y in zip(a, b))


def swatch(color: str, width: int = 14) -> str:
    """Inline color chip for rich-text labels."""
    return (f"<span style='background-color:{color}; color:{color}; font-size:8px;'>"
            f"{'&nbsp;' * max(1, width // 4)}</span>")


def label_text(label: Label) -> str:
    """Label color lifted toward white so it stays >= 4.5:1 as text on dark surfaces."""
    c = LABEL_COLORS.get(label, TEXT)
    return c if label == Label.INACCURACY else tint(c, 0.62, "#ffffff")
