"""Game summary shared by every source (Chess.com, Lichess, PGN)."""
from __future__ import annotations

import io
from dataclasses import dataclass
from functools import cached_property
from datetime import datetime

import chess
import chess.pgn

TIME_CLASSES = ["bullet", "blitz", "rapid", "classical", "daily"]


class SourceError(RuntimeError):
    """User-facing fetch error."""


class UserNotFound(SourceError):
    pass


@dataclass
class GameSummary:
    source: str  # "chess.com" | "lichess" | "pgn"
    id: str
    url: str
    white: str
    black: str
    white_rating: int | None
    black_rating: int | None
    result: str  # "1-0" | "0-1" | "1/2-1/2" | "*"
    time_class: str  # bullet/blitz/rapid/classical/daily/unknown
    time_control: str  # human readable, e.g. "3+0"
    end_time: datetime | None
    opening: str
    pgn: str

    def user_color(self, username: str | None) -> chess.Color | None:
        if not username:
            return None
        u = username.lower()
        if self.white.lower() == u:
            return chess.WHITE
        if self.black.lower() == u:
            return chess.BLACK
        return None

    def user_result(self, username: str | None) -> str | None:
        """'win' | 'loss' | 'draw' from username's side, None if not a player."""
        color = self.user_color(username)
        if color is None or self.result == "*":
            return None
        if self.result == "1/2-1/2":
            return "draw"
        white_won = self.result == "1-0"
        return "win" if white_won == (color == chess.WHITE) else "loss"

    @cached_property
    def move_count(self) -> int | None:
        """Full moves in the game (17 for a 33-ply game), or None if the PGN won't parse."""
        try:
            g = chess.pgn.read_game(io.StringIO(self.pgn))
        except Exception:  # noqa: BLE001  (bad PGN must never break the games table)
            return None
        if g is None:
            return None
        plies = sum(1 for _ in g.mainline_moves())
        return (plies + 1) // 2

    def game(self) -> chess.pgn.Game:
        g = chess.pgn.read_game(io.StringIO(self.pgn))
        if g is None:
            raise SourceError("Could not parse this game's PGN")
        return g


def format_clock(initial_s: int, increment_s: int) -> str:
    base = f"{initial_s // 60}" if initial_s % 60 == 0 else f"{initial_s / 60:g}"
    return f"{base}+{increment_s}"


def filter_games(
    games: list[GameSummary],
    username: str | None,
    time_class: str | None = None,
    result: str | None = None,
) -> list[GameSummary]:
    out = []
    for g in games:
        if time_class and g.time_class != time_class:
            continue
        if result and g.user_result(username) != result:
            continue
        out.append(g)
    return out
