"""Move counts, the Caveman persona, verdict-first explanations and the tactic data behind them."""
import json
import re
from pathlib import Path

import chess

from chess_reviewer.agent import prompts, templates
from chess_reviewer.agent.personas import PERSONAS, get_persona
from chess_reviewer.engine.facts import build_fact_sheet
from chess_reviewer.sources import chesscom, lichess
from chess_reviewer.sources.pgn_input import parse_pgn_text

from test_facts import make_ply

ROOT = Path(__file__).resolve().parents[1]
FIX = Path(__file__).parent / "fixtures"
QUEEN_BLUNDER = ("4k3/8/4p3/8/8/8/8/3QK3 w - - 0 1", "d1d5", "e6d5", "d1d2")


def test_move_count_from_pgn_and_fixtures():
    assert parse_pgn_text((ROOT / "samples" / "opera_game.pgn").read_text())[0].move_count == 17
    raw = json.loads((FIX / "chesscom_month.json").read_text())["games"]
    cc = [g for g in (chesscom.parse_game(x) for x in raw) if g]
    li = [g for g in (lichess.parse_game(json.loads(l)) for l in (FIX / "lichess_games.ndjson").read_text().splitlines()) if g]
    for g in cc + li:
        plies = sum(1 for _ in g.game().mainline_moves())
        assert g.move_count == (plies + 1) // 2


def test_move_count_survives_bad_pgn():
    g = parse_pgn_text((ROOT / "samples" / "opera_game.pgn").read_text())[0]
    g.pgn = "\x00 not a pgn"
    assert g.move_count in (None, 0)


def test_caveman_persona():
    p = get_persona("caveman")
    assert "caveman" in PERSONAS and p.name == "Grug the Caveman"
    assert "exact" in p.style  # chess facts stay exact whatever the voice


def test_template_is_verdict_first_and_short():
    fs = build_fact_sheet(make_ply(*QUEEN_BLUNDER))
    text = templates.render(fs, heading=False)
    assert text.startswith("This move leaves the queen on d5 hanging.")
    assert "Qd2" in text
    assert len(re.findall(r"[.!?](?:\s|$)", text)) <= 3


def test_threat_data_is_ui_only():
    fs = build_fact_sheet(make_ply(*QUEEN_BLUNDER))
    assert fs.threat_line == ["e6d5"]
    assert chess.D5 in fs.threat_squares
    msg = prompts.user_message(fs, chess.WHITE)
    assert "threat_line" not in msg and "threat_squares" not in msg


def test_prompt_asks_for_short_direct_explanations():
    assert "This move hangs your knight" in prompts.CORE_SYSTEM
    assert "1 to 3 sentences" in prompts.CORE_SYSTEM
    assert "60-110" not in prompts.CORE_SYSTEM


def test_clean_output_strips_leaked_drafting():
    from chess_reviewer.agent.prompts import clean_output
    leaked = ("Nb3 let good edge slip away. Played_move_problems only say eval drop, no tactic. "
              "Best is h3, Bh5 follows. Opponent answer a5, then 11.O-O.\n\n"
              "Keep to 45 words, caveman.\n\n"
              "Nb3 not good. Grug see edge go away. h3 better, make Bishop ask question first. "
              "After Nb3, Black play a5, and your good edge gone.")
    assert clean_output(leaked) == ("Nb3 not good. Grug see edge go away. h3 better, make Bishop ask "
                                    "question first. After Nb3, Black play a5, and your good edge gone.")
    clean = "This move hangs your knight on f6. Better was Nd7, keeping it guarded."
    assert clean_output(clean) == clean
    assert clean_output("Keep to 45 words.") == ""
