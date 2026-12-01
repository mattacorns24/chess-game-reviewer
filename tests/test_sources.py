import json
from pathlib import Path

import chess
import pytest

from chess_reviewer.sources import chesscom, lichess
from chess_reviewer.sources.models import filter_games
from chess_reviewer.sources.pgn_input import parse_pgn_text

FIX = Path(__file__).parent / "fixtures"


def test_chesscom_parse_real_sample():
    raw = json.loads((FIX / "chesscom_month.json").read_text())["games"]
    games = [g for g in (chesscom.parse_game(x) for x in raw) if g]
    assert games, "fixture should contain standard games"
    g = games[-1]
    assert g.source == "chess.com" and g.url.startswith("https://www.chess.com/game/")
    assert g.result in ("1-0", "0-1", "1/2-1/2")
    assert g.time_class in ("bullet", "blitz", "rapid", "daily")
    assert g.game().headers["White"] == g.white
    assert "Hikaru" in (g.white, g.black)
    assert g.user_result("hikaru") in ("win", "loss", "draw")


def test_chesscom_helpers():
    assert chesscom._time_control("180") == "3+0"
    assert chesscom._time_control("600+5") == "10+5"
    assert chesscom._time_control("1/259200") == "3 days/move"
    assert chesscom._opening_from_url(
        "https://www.chess.com/openings/Modern-Defense-3.Nc3-Bg7-4.Nf3-Nc6") == "Modern Defense"
    assert chesscom._result({"result": "agreed"}, {"result": "agreed"}) == "1/2-1/2"
    assert chesscom._result({"result": "checkmated"}, {"result": "win"}) == "0-1"


def lichess_games():
    lines = (FIX / "lichess_games.ndjson").read_text().splitlines()
    return [g for g in (lichess.parse_game(json.loads(l)) for l in lines) if g]


def test_lichess_parse_and_skip_variants():
    games = lichess_games()
    assert len(games) == 2  # chess960 skipped
    a, b = games
    assert (a.white, a.black, a.result, a.time_class, a.time_control) == ("TestUser", "Rival", "1-0", "blitz", "3+2")
    assert a.opening == "Philidor Defense" and a.url == "https://lichess.org/abcd1234"
    assert b.result == "1/2-1/2" and b.user_color("testuser") == chess.BLACK


def test_filters():
    games = lichess_games()
    assert [g.id for g in filter_games(games, "TestUser", result="win")] == ["abcd1234"]
    assert [g.id for g in filter_games(games, "TestUser", time_class="rapid")] == ["efgh5678"]
    assert filter_games(games, "TestUser", result="loss") == []


def test_pgn_multi_game():
    text = (Path(__file__).parents[1] / "samples" / "opera_game.pgn").read_text()
    games = parse_pgn_text(text + "\n\n" + text)
    assert len(games) == 2 and games[0].white == "Paul Morphy"
    assert games[0].game().end().board().is_checkmate()


def test_pgn_garbage():
    from chess_reviewer.sources.models import SourceError
    with pytest.raises(SourceError):
        parse_pgn_text("hello world")
