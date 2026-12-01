"""Command-line review: python -m chess_reviewer.cli game.pgn"""
from __future__ import annotations

import argparse
import sys

import chess.pgn

import chess

from .agent.client import CoachAgent, detect_user_color
from .agent.personas import PERSONAS
from .agent.templates import render
from .config import MODELS, Settings
from .engine.analyzer import AnalysisSettings, GameAnalysis, analyze_game
from .engine.facts import build_fact_sheet
from .engine.classify import MATE_CP
from .engine.stockfish import open_engine


def fmt_eval(cp: int, mate: int | None) -> str:
    if mate is not None:
        return f"#{mate}" if mate != 0 else "#"
    if abs(cp) >= MATE_CP - 1000:
        return "#"
    return f"{cp / 100:+.2f}"


def print_report(ga: GameAnalysis) -> None:
    h = ga.headers
    print(f"{h.get('White', '?')} vs {h.get('Black', '?')}  {h.get('Result', '')}")
    if ga.accuracy_white is not None:
        print(f"Accuracy  White {ga.accuracy_white:.1f}%   Black {ga.accuracy_black:.1f}%")
    print()
    for p in ga.plies:
        tag = f"{p.label.value}{(' ' + p.label.symbol) if p.label.symbol else ''}"
        line = (
            f"{p.move_label:<14} {tag:<16} eval {fmt_eval(p.cp_after, p.mate_after):>7}"
            f"  win {p.win_before:5.1f}->{p.win_after:5.1f}"
        )
        if p.best_san and p.best_san != p.san:
            line += f"  best {p.best_san} ({' '.join(p.best_pv_san[:5])})"
        print(line)


def print_explanations(
    ga: GameAnalysis,
    show_facts: bool = False,
    agent: CoachAgent | None = None,
    user_color: chess.Color | None = None,
) -> None:
    print("\n=== Key moments ===\n")
    prev = None
    for p in ga.plies:
        if p.label.is_error or p.label.value in ("Brilliant", "Great"):
            fs = build_fact_sheet(p, prev=prev)
            if agent is None:
                print(render(fs))
            else:
                print(f"[{fs.move_label} — {fs.label}]")
                exp = agent.explain(fs, user_color, on_text=lambda t: print(t, end="", flush=True))
                print()
                for w in exp.warnings:
                    print(f"   ! {w}")
            if show_facts:
                print("   facts:", {k: v for k, v in fs.to_dict().items()
                                    if k in ("best_move_ideas", "played_move_problems", "played_move_positives", "context") and v})
            print()
        prev = p


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Review a chess game with Stockfish")
    ap.add_argument("pgn")
    ap.add_argument("--game", type=int, default=1, help="game number in multi-game PGN")
    ap.add_argument("--fast-time", type=float, default=0.3)
    ap.add_argument("--deep-depth", type=int, default=22)
    ap.add_argument("--deep-time", type=float, default=2.0)
    ap.add_argument("--stockfish", default=None)
    ap.add_argument("--explain", action="store_true", help="print offline explanations of key moments")
    ap.add_argument("--facts", action="store_true", help="with --explain, also dump raw facts")
    ap.add_argument("--agent", action="store_true", help="use the Claude coach for --explain")
    ap.add_argument("--persona", choices=sorted(PERSONAS), default=None)
    ap.add_argument("--model", choices=sorted(MODELS), default=None)
    ap.add_argument("--me", choices=["white", "black", "auto", "none"], default="auto",
                    help="which side you played (auto = match saved usernames)")
    args = ap.parse_args(argv)

    with open(args.pgn, encoding="utf-8", errors="replace") as f:
        game = None
        for _ in range(args.game):
            game = chess.pgn.read_game(f)
    if game is None:
        print("No game found", file=sys.stderr)
        return 1

    def progress(phase: str, done: int, total: int) -> None:
        print(f"\r{phase} pass {done}/{total}", end="", file=sys.stderr, flush=True)

    settings = AnalysisSettings(fast_time=args.fast_time, deep_depth=args.deep_depth, deep_time=args.deep_time)
    with open_engine(args.stockfish) as engine:
        ga = analyze_game(game, engine, settings, progress)
    print(file=sys.stderr)
    print_report(ga)
    if args.explain or args.agent:
        agent = None
        user_color = None
        if args.agent:
            st = Settings.load()
            if args.persona:
                st.persona = args.persona
            if args.model:
                st.model = MODELS[args.model]
            agent = CoachAgent(st)
            user_color = {"white": chess.WHITE, "black": chess.BLACK, "none": None}.get(
                args.me, detect_user_color(ga.headers, st.usernames))
        print_explanations(ga, args.facts, agent, user_color)
        if agent and agent.usage.calls:
            u = agent.usage
            print(f"\n[{u.calls} Claude calls, {u.input_tokens} in / {u.output_tokens} out tokens, "
                  f"cache read {u.cache_read_tokens}, ~${u.cost_usd:.3f}]")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
