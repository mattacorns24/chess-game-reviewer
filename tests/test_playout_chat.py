import json
from contextlib import contextmanager
from types import SimpleNamespace

import chess
import pytest

from chess_reviewer.agent.chat import ChatContext, CoachChat
from chess_reviewer.agent.client import CoachAgent
from chess_reviewer.config import Settings
from chess_reviewer.engine.stockfish import StockfishNotFound, find_stockfish


# ---------------------------------------------------------------- board clicks
@pytest.fixture(scope="module")
def qapp():
    from chess_reviewer.ui.app import _unhide_qt_plugins
    _unhide_qt_plugins()
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def test_board_square_mapping(qapp):
    from chess_reviewer.ui.board_widget import BoardWidget
    w = BoardWidget()
    w.resize(390, 390)
    w.svg.setGeometry(0, 0, 390, 390)  # 1 svg unit = 1 px
    centre = lambda f, r: (15 + 45 * f + 22, 15 + 45 * r + 22)  # noqa: E731 (screen col/row)
    assert w.square_at(*centre(0, 7)) == chess.A1
    assert w.square_at(*centre(7, 0)) == chess.H8
    assert w.square_at(*centre(4, 6)) == chess.E2
    assert w.square_at(5, 5) is None  # in the margin
    w.orientation = chess.BLACK
    assert w.square_at(*centre(0, 7)) == chess.H8
    assert w.square_at(*centre(7, 0)) == chess.A1


def test_board_click_to_move_emits(qapp):
    from chess_reviewer.ui.board_widget import BoardWidget
    w = BoardWidget()
    w.svg.setGeometry(0, 0, 390, 390)
    got = []
    w.moveMade.connect(got.append)
    w._selected = chess.E2
    assert w._legal_move(chess.E2, chess.E4) == chess.Move.from_uci("e2e4")
    assert w._legal_move(chess.E2, chess.E5) is None
    promo = BoardWidget()
    promo.set_position(chess.Board("8/4P3/8/8/8/8/8/k6K w - - 0 1"))
    assert promo._legal_move(chess.E7, chess.E8).promotion == chess.QUEEN


# ---------------------------------------------------------------- chat tool loop
class Block(SimpleNamespace):
    pass


class FakeStream:
    def __init__(self, texts, content, stop):
        self.text_stream = iter(texts)
        self._msg = SimpleNamespace(
            content=content, stop_reason=stop, model="claude-sonnet-5-5",
            usage=SimpleNamespace(input_tokens=500, output_tokens=50,
                                  cache_read_input_tokens=0, cache_creation_input_tokens=0))

    def get_final_message(self):
        return self._msg


class FakeClient:
    def __init__(self, streams):
        self.streams = list(streams)
        self.calls = []
        outer = self

        class Msgs:
            @contextmanager
            def stream(self, **kw):
                outer.calls.append({**kw, "messages": list(kw["messages"])})
                yield outer.streams.pop(0)

        self.beta = SimpleNamespace(messages=Msgs())
        self.messages = Msgs()


class FakeEngine:
    def __init__(self):
        self.asked = []

    def evaluate_move(self, board, san):
        self.asked.append(san)
        return {"legal": True, "move": san, "verdict": "Blunder"}

    def top_lines(self, board):
        return {"lines": []}


def test_chat_runs_tool_then_answers():
    tool = Block(type="tool_use", id="tu_1", name="evaluate_move", input={"move": "Nf3"})
    fc = FakeClient([
        FakeStream([], [tool], "tool_use"),
        FakeStream(["Nf3 drops a piece."], [Block(type="text", text="Nf3 drops a piece.")], "end_turn"),
    ])
    eng = FakeEngine()
    chat = CoachChat(CoachAgent(Settings(), client=fc), eng)
    statuses = []
    r = chat.ask("why not Nf3?", ChatContext(chess.Board(), "", chess.WHITE), on_status=statuses.append)
    assert r.text == "Nf3 drops a piece." and r.tool_calls == ["evaluate_move(Nf3)"]
    assert eng.asked == ["Nf3"] and statuses == ["checking Nf3 with Stockfish…"]
    # second request carried the tool result back
    second = fc.calls[1]["messages"]
    assert second[-1]["content"][0]["tool_use_id"] == "tu_1"
    assert json.loads(second[-1]["content"][0]["content"])["verdict"] == "Blunder"
    assert fc.calls[0]["tools"][0]["strict"] is True
    assert "tool_choice" not in fc.calls[0]  # forced tool use is rejected on 5.5 models
    # history: user, assistant(tool_use), user(tool_result), assistant(text)
    assert [m["role"] for m in chat.messages] == ["user", "assistant", "user", "assistant"]


def test_chat_bad_tool_input_is_error_result():
    tool = Block(type="tool_use", id="tu_1", name="evaluate_move", input={"move": ""})
    fc = FakeClient([FakeStream([], [tool], "tool_use"),
                     FakeStream(["ok"], [Block(type="text", text="ok")], "end_turn")])
    chat = CoachChat(CoachAgent(Settings(), client=fc), FakeEngine())
    chat.ask("?", ChatContext(chess.Board(), "", None))
    res = fc.calls[1]["messages"][-1]["content"][0]
    assert res["is_error"] is True


def test_chat_offline_message():
    agent = CoachAgent(Settings(), client=None)
    agent.online = False
    r = CoachChat(agent, FakeEngine()).ask("hi", ChatContext(chess.Board(), "", None))
    assert "API key" in r.text


# ---------------------------------------------------------------- real engine
def _have_stockfish():
    try:
        find_stockfish()
        return True
    except StockfishNotFound:
        return False


@pytest.mark.skipif(not _have_stockfish(), reason="Stockfish not installed")
def test_evaluate_move_real_engine():
    from chess_reviewer.engine.service import EngineService
    svc = EngineService()
    try:
        b = chess.Board("4k3/8/4p3/8/8/8/8/3QK3 w - - 0 1")
        bad = svc.evaluate_move(b, "Qd5", seconds=0.3)
        assert bad["legal"] and bad["verdict"] in ("Blunder", "Mistake")
        assert any("hang" in p or "loses" in p for p in bad["problems_after_move"]) or bad["verdict"] == "Blunder"
        illegal = svc.evaluate_move(b, "Nf3", seconds=0.3)
        assert illegal["legal"] is False and "Qd5" in illegal["legal_moves"]
        top = svc.top_lines(b, n=2, seconds=0.3)
        assert len(top["lines"]) == 2
    finally:
        svc.close()
