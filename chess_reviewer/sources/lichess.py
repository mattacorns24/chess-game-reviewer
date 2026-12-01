"""Lichess game export. Spec: lichess-org/api, operation apiGamesUser.

Anonymous requests are documented as allowed; a personal API token
(LICHESS_TOKEN in .env, no scopes needed) is sent when present.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone

import requests

from .models import GameSummary, SourceError, UserNotFound, filter_games, format_clock

URL = "https://lichess.org/api/games/user/{username}"
TIMEOUT = 30
SPEED_TO_CLASS = {"ultraBullet": "bullet", "bullet": "bullet", "blitz": "blitz",
                  "rapid": "rapid", "classical": "classical", "correspondence": "daily"}
CLASS_TO_PERF = {"bullet": "ultraBullet,bullet", "blitz": "blitz", "rapid": "rapid",
                 "classical": "classical", "daily": "correspondence"}


def _headers() -> dict:
    h = {"Accept": "application/x-ndjson", "User-Agent": "chess-game-reviewer/0.1"}
    if token := os.environ.get("LICHESS_TOKEN", "").strip():
        h["Authorization"] = f"Bearer {token}"
    return h


def _player(players: dict, color: str) -> tuple[str, int | None]:
    p = players.get(color, {})
    name = (p.get("user") or {}).get("name") or ("AI level %s" % p["aiLevel"] if "aiLevel" in p else "Anonymous")
    return name, p.get("rating")


def parse_game(g: dict) -> GameSummary | None:
    if g.get("variant", "standard") not in ("standard", "fromPosition") or not g.get("pgn"):
        return None
    players = g.get("players", {})
    white, wr = _player(players, "white")
    black, br = _player(players, "black")
    winner = g.get("winner")
    status = g.get("status", "")
    if winner == "white":
        result = "1-0"
    elif winner == "black":
        result = "0-1"
    elif status in ("started", "created"):
        result = "*"
    else:  # finished with no winner: draw, stalemate, timeout vs insufficient material...
        result = "1/2-1/2"
    clock = g.get("clock")
    if clock:
        tc = format_clock(clock["initial"], clock["increment"])
    elif g.get("daysPerTurn"):
        tc = f"{g['daysPerTurn']} days/move"
    else:
        tc = "?"
    ts = g.get("lastMoveAt") or g.get("createdAt")
    return GameSummary(
        source="lichess",
        id=g["id"],
        url=f"https://lichess.org/{g['id']}",
        white=white,
        black=black,
        white_rating=wr,
        black_rating=br,
        result=result,
        time_class=SPEED_TO_CLASS.get(g.get("speed", ""), "unknown"),
        time_control=tc,
        end_time=datetime.fromtimestamp(ts / 1000, tz=timezone.utc) if ts else None,
        opening=(g.get("opening") or {}).get("name", ""),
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
        raise SourceError("Enter a Lichess username")
    params = {
        "max": n * 3 if result else n,
        "pgnInJson": "true",
        "opening": "true",
        "clocks": "true",
        "finished": "true",
    }
    if time_class in CLASS_TO_PERF:
        params["perfType"] = CLASS_TO_PERF[time_class]
    s = session or requests.Session()
    try:
        r = s.get(URL.format(username=username), params=params, headers=_headers(),
                  timeout=TIMEOUT, stream=True)
    except requests.RequestException as e:
        raise SourceError(f"Couldn't reach Lichess: {e}") from e
    if r.status_code == 404:
        hint = "" if os.environ.get("LICHESS_TOKEN") else (
            " If the name is right, add a free Lichess API token as LICHESS_TOKEN in .env "
            "(lichess.org/account/oauth/token, no scopes needed)."
        )
        raise UserNotFound(f"Lichess returned 'not found' for {username}.{hint}")
    if r.status_code == 401:
        raise SourceError("Lichess rejected the LICHESS_TOKEN in .env")
    if r.status_code == 429:
        raise SourceError("Lichess is rate limiting requests; wait a minute and retry")
    if r.status_code >= 400:
        raise SourceError(f"Lichess returned HTTP {r.status_code}")
    games = []
    for line in r.iter_lines(decode_unicode=True):
        if not line:
            continue
        if p := parse_game(json.loads(line)):
            games.append(p)
    return filter_games(games, username, time_class, result)[:n]
