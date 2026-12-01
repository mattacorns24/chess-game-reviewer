"""Pasted or file PGN -> GameSummary list."""
from __future__ import annotations

import io
from datetime import datetime

import chess.pgn

from .models import GameSummary, SourceError


def _int(v: str | None) -> int | None:
    try:
        return int(v) if v else None
    except ValueError:
        return None


def _date(h) -> datetime | None:
    for key in ("UTCDate", "Date"):
        v = h.get(key, "")
        try:
            return datetime.strptime(v, "%Y.%m.%d")
        except ValueError:
            continue
    return None


def _time_class(tc: str) -> tuple[str, str]:
    try:
        base, _, inc = tc.partition("+")
        total = int(base) + 40 * int(inc or 0)
        label = f"{int(base) // 60}+{inc or 0}"
    except ValueError:
        return "unknown", tc or "?"
    cls = "bullet" if total < 180 else "blitz" if total < 480 else "rapid" if total < 1500 else "classical"
    return cls, label


def parse_pgn_text(text: str) -> list[GameSummary]:
    stream = io.StringIO(text)
    out: list[GameSummary] = []
    i = 0
    while True:
        game = chess.pgn.read_game(stream)
        if game is None:
            break
        if game.errors or not any(True for _ in game.mainline_moves()):
            if not out and game.errors:
                raise SourceError(f"PGN error: {game.errors[0]}")
            continue
        h = game.headers
        i += 1
        cls, tc = _time_class(h.get("TimeControl", ""))
        exporter = chess.pgn.StringExporter(headers=True, variations=False, comments=True)
        out.append(GameSummary(
            source="pgn", id=f"pgn-{i}", url=h.get("Link", h.get("Site", "")),
            white=h.get("White", "?"), black=h.get("Black", "?"),
            white_rating=_int(h.get("WhiteElo")), black_rating=_int(h.get("BlackElo")),
            result=h.get("Result", "*"), time_class=cls, time_control=tc,
            end_time=_date(h), opening=h.get("Opening", h.get("ECO", "")),
            pgn=game.accept(exporter),
        ))
    if not out:
        raise SourceError("No games found in that PGN")
    return out
