from contextlib import contextmanager
from types import SimpleNamespace

import chess

from chess_reviewer.agent import prompts
from chess_reviewer.agent.client import CoachAgent, detect_user_color
from chess_reviewer.config import Settings
from chess_reviewer.engine.facts import FactSheet


def sheet(**kw):
    base = dict(
        move_label="10... cxb5", mover="Black", label="Mistake", played="cxb5", best="Qb4+",
        phase="middlegame", eval_before="+5.21", eval_after="+8.21", win_before=13.0,
        win_after=5.0, win_loss=8.0, best_line=["Qb4+", "Qxb4", "Bxb4+", "c3"],
        refutation_line=["Bxb5+", "Nbd7"],
        best_move_ideas=["Qb4+ forks the king on e1 and the knight on b5 with the queen"],
        fen_before="rn2kb1r/p3qppp/2p2n2/1N2p1B1/2B1P3/1Q6/PPP2PPP/R3K2R b KQkq - 0 10",
    )
    base.update(kw)
    return FactSheet(**base)


def test_unknown_moves_flags_invented_move():
    fs = sheet()
    assert prompts.unknown_moves("Best was Qb4+ hitting the knight.", fs) == []
    assert prompts.unknown_moves("You should have played Qh4 and Rxa1.", fs) != []


def test_perspective():
    fs = sheet()
    assert "USER's move" in prompts.user_message(fs, chess.BLACK)
    assert "OPPONENT's move" in prompts.user_message(fs, chess.WHITE)
    assert "neutrally" in prompts.user_message(fs, None)


def test_detect_user_color():
    h = {"White": "Morphy", "Black": "Duke"}
    assert detect_user_color(h, ["morphy"]) == chess.WHITE
    assert detect_user_color(h, ["DUKE"]) == chess.BLACK
    assert detect_user_color(h, []) is None


class FakeStream:
    def __init__(self, chunks, stop="end_turn", model="claude-sonnet-5-5"):
        self.text_stream = iter(chunks)
        self._msg = SimpleNamespace(
            stop_reason=stop, model=model,
            usage=SimpleNamespace(input_tokens=1000, output_tokens=200,
                                  cache_read_input_tokens=0, cache_creation_input_tokens=0),
        )

    def get_final_message(self):
        return self._msg


class FakeClient:
    def __init__(self, stream):
        self.calls = []
        outer = self

        class Msgs:
            @contextmanager
            def stream(self, **kw):
                outer.calls.append(kw)
                yield stream

        self.beta = SimpleNamespace(messages=Msgs())
        self.messages = Msgs()


def test_agent_streams_and_tracks_cost():
    fc = FakeClient(FakeStream(["Best was ", "Qb4+, forking."]))
    agent = CoachAgent(Settings(), client=fc)
    got = []
    exp = agent.explain(sheet(), chess.BLACK, on_text=got.append)
    assert exp.source == "claude" and exp.text == "Best was Qb4+, forking."
    assert "".join(got) == exp.text
    kw = fc.calls[0]
    assert kw["model"] == "claude-sonnet-5-5"
    assert kw["fallbacks"] == "default" and kw["betas"] == ["server-side-fallback-2026-07-01"]
    assert kw["system"][-1]["cache_control"] == {"type": "ephemeral"}
    assert agent.usage.cost_usd > 0


def test_agent_refusal_falls_back_to_template():
    agent = CoachAgent(Settings(), client=FakeClient(FakeStream([], stop="refusal")))
    exp = agent.explain(sheet(), chess.BLACK)
    assert exp.source == "template" and "Qb4+" in exp.text


def test_haiku_has_no_fallback_param():
    fc = FakeClient(FakeStream(["ok"]))
    agent = CoachAgent(Settings(model="claude-haiku-5-5"), client=fc)
    agent.explain(sheet(), None)
    assert "fallbacks" not in fc.calls[0]
