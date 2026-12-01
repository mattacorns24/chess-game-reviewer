"""Chess.com public API (no auth). https://www.chess.com/news/view/published-data-api"""
from __future__ import annotations

import re
from datetime import datetime, timezone

import requests

from .models import GameSummary, SourceError, UserNotFound, filter_games, format_clock

BASE = "https://api.chess.com/pub/player"
HEADERS = {"User-Agent": "chess-game-reviewer/0.1", "Accept": "application/json"}
TIMEOUT = 20
MAX_MONTHS = 12

_month_cache: dict[str, list[dict]] = {}  # finished months never change

DRAW_RESULTS = {"agreed", "repetition", "stalemate", "insufficient", "50move", "timevsinsufficient"}


def _get(url: str, session: requests.Session) -> dict:
    try:
        r = session.get(url, headers=HEADERS, timeout=TIMEOUT)
    except requests.RequestException as e:
        raise SourceError(f"Couldn't reach Chess.com: {e}") from e
    if r.status_code == 404:
        raise UserNotFound("Chess.com user not found")
    if r.status_code == 429:
        raise SourceError("Chess.com is rate limiting requests; wait a minute and retry")
    if r.status_code >= 400:
        raise SourceError(f"Chess.com returned HTTP {r.status_code}")
    return r.json()


def _opening_from_url(url: str | None) -> str:
    if not url:
        return ""
    slug = url.rstrip("/").rsplit("/", 1)[-1]
    slug = re.sub(r"-\d+\..*$", "", slug)  # drop move-sequence suffix
    return slug.replace("-", " ")


def _time_control(tc: str) -> str:
    if not tc or tc == "-":
        return "?"
    if "/" in tc:  # daily: "1/259200"
        days = int(tc.split("/")[1]) // 86400
        return f"{days} day{'s' if days != 1 else ''}/move"
    base, _, inc = tc.partition("+")
    return format_clock(int(base), int(inc or 0))


def _result(white: dict, black: dict) -> str:
    if white.get("result") == "win":
        return "1-0"
    if black.get("result") == "win":
        return "0-1"
    if white.get("result") in DRAW_RESULTS or black.get("result") in DRAW_RESULTS:
        return "1/2-1/2"
    return "*"


def parse_game(g: dict) -> GameSummary | None:
    if g.get("rules", "chess") != "chess" or not g.get("pgn"):
        return None  # skip variants
    w, b = g.get("white", {}), g.get("black", {})
    end = g.get("end_time")
    return GameSummary(
        source="chess.com",
        id=g.get("uuid") or g.get("url", ""),
        url=g.get("url", ""),
        white=w.get("username", "?"),
        black=b.get("username", "?"),
        white_rating=w.get("rating"),
        black_rating=b.get("rating"),
        result=_result(w, b),
        time_class=g.get("time_class", "unknown"),
        time_control=_time_control(g.get("time_control", "")),
        end_time=datetime.fromtimestamp(end, tz=timezone.utc) if end else None,
        opening=_opening_from_url(g.get("eco")),
        pgn=g["pgn"],
    )


def fetch_recent(
    username: str,
    n: int = 20,
    time_class: str | None = None,
    result: str | None = None,
    session: requests.Session | None = None,
) -> list[GameSummary]:
    username = username.strip()
    if not username:
        raise SourceError("Enter a Chess.com username")
    s = session or requests.Session()
    archives = _get(f"{BASE}/{username.lower()}/games/archives", s).get("archives", [])
    if not archives:
        return []
    out: list[GameSummary] = []
    newest = archives[-1]
    for url in reversed(archives[-MAX_MONTHS:]):
        if url in _month_cache and url != newest:
            raw = _month_cache[url]
        else:
            raw = _get(url, s).get("games", [])
            _month_cache[url] = raw
        month = [p for p in (parse_game(g) for g in raw) if p]
        month.sort(key=lambda g: g.end_time or datetime.min.replace(tzinfo=timezone.utc), reverse=True)
        out.extend(filter_games(month, username, time_class, result))
        if len(out) >= n:
            break
    return out[:n]
