"""Shared colors."""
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
BEST_ARROW = "#3f9c35"  # QtSvg ignores #RRGGBBAA alpha
