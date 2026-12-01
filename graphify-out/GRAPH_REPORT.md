# Graph Report - Chess game reviewer  (2026-12-01)

## Corpus Check
- Corpus is ~24,510 words - fits in a single context window. You may not need a graph.

## Summary
- 663 nodes · 1737 edges · 19 communities (15 shown, 4 thin omitted)
- Extraction: 90% EXTRACTED · 10% INFERRED · 0% AMBIGUOUS · INFERRED: 181 edges (avg confidence: 0.89)
- Token cost: 57,370 input · 0 output

## Community Hubs (Navigation)
- Coach Agent & Claude Client
- Fact Sheets & Move Facts
- Follow-up Chat Engine
- Chess.com & Lichess Sources
- Review Page Controller
- Stockfish Engine Service
- Move Labels & Coach Panel
- Main Window & App Flow
- Product Concepts & Principles
- Eval Bar Widget
- UI Modules & Config
- Game Analysis Pipeline
- Game Report Screen
- Board, Icons & Theme
- Chessboard Widget
- Accuracy & Win-Probability Math
- Eval Graph Interactions

## God Nodes (most connected - your core abstractions)
1. `ReviewPage` - 64 edges
2. `Settings` - 36 edges
3. `Label` - 33 edges
4. `CoachAgent` - 31 edges
5. `CoachPanel` - 31 edges
6. `build_fact_sheet()` - 26 edges
7. `GameSummary` - 25 edges
8. `FactSheet` - 24 edges
9. `MainWindow` - 23 edges
10. `analyze_game()` - 21 edges

## Surprising Connections (you probably didn't know these)
- `make_ply()` --uses--> `Label`  [INFERRED]
  tests/test_facts.py → chess_reviewer/engine/classify.py
- `test_label_counts_cover_every_move_of_each_side()` --uses--> `Label`  [INFERRED]
  tests/test_report.py → chess_reviewer/engine/classify.py
- `test_pgn_garbage()` --uses--> `SourceError`  [INFERRED]
  tests/test_sources.py → chess_reviewer/sources/models.py
- `test_chat_bad_tool_input_is_error_result()` --calls--> `CoachAgent`  [EXTRACTED]
  tests/test_playout_chat.py → chess_reviewer/agent/client.py
- `test_chat_offline_message()` --calls--> `CoachAgent`  [EXTRACTED]
  tests/test_playout_chat.py → chess_reviewer/agent/client.py

## Import Cycles
- None detected.

## Hyperedges (group relationships)
- **Product Principles** — product_principle_engine_truth, product_principle_explain_why, product_principle_skill_range, product_principle_personality_layer, product_principle_respect_machine_wallet [EXTRACTED 1.00]
- **Positioning Pillars** — product_grounded_explanations, product_follow_up_chat_engine_tools, product_coach_personas, product_free_and_local [EXTRACTED 1.00]

## Communities (19 total, 4 thin omitted)

### Community 0 - "Coach Agent & Claude Client"
Cohesion: 0.05
Nodes (32): CoachAgent, detect_user_color(), Explanation, UsageTotals, get_persona(), Persona, allowed_moves(), meta_leaks() (+24 more)

### Community 1 - "Fact Sheets & Move Facts"
Cohesion: 0.08
Nodes (35): PlyAnalysis, build_fact_sheet(), game_phase(), _mover_mate(), _strong(), describe(), exchange_value(), hanging_pieces() (+27 more)

### Community 2 - "Follow-up Chat Engine"
Cohesion: 0.06
Nodes (18): ChatContext, ChatReply, CoachChat, is_sacrifice(), numbered_line(), EngineService, mover_win(), _unhide_qt_plugins() (+10 more)

### Community 3 - "Chess.com & Lichess Sources"
Cohesion: 0.10
Nodes (25): fetch_recent(), _get(), _opening_from_url(), parse_game(), _result(), _time_control(), fetch_recent(), _headers() (+17 more)

### Community 5 - "Stockfish Engine Service"
Cohesion: 0.07
Nodes (11): score_to_cp(), QuickEval, find_stockfish(), _is_native_binary(), _make_runnable(), open_engine(), StockfishNotFound, _short() (+3 more)

### Community 6 - "Move Labels & Coach Panel"
Cohesion: 0.09
Nodes (10): classify(), Label, CoachPanel, Entry, test_accuracy_bounds(), test_brilliant_sacrifice(), test_great_only_move(), test_labels() (+2 more)

### Community 7 - "Main Window & App Flow"
Cohesion: 0.07
Nodes (8): _dark_palette(), main(), MainWindow, SettingsDialog, PgnTab, PlatformTab, StartPage, FetchWorker

### Community 8 - "Product Concepts & Principles"
Cohesion: 0.07
Nodes (29): Per-game API Spend Display, Chess Game Reviewer (Product), Coach Personas (Friendly Coach, Brutal GM, Sarcastic Trash-Talker, Captain Checkmate), Follow-up Chat with Engine Tools (evaluate_move, top_lines), LABEL_COLORS (chess_reviewer/ui/theme.py), Move Labels (Brilliant through Blunder), Settings Dialog, Templated Explanation Fallback (agent/templates.py) (+21 more)

### Community 9 - "Eval Bar Widget"
Cohesion: 0.06
Nodes (8): _Bar, EvalBar, icon(), _mirrored(), _path(), MoveList, _SelectionDelegate, tool()

### Community 10 - "UI Modules & Config"
Cohesion: 0.12
Nodes (4): has_api_key(), _Cancelled, ChatWorker, ExplainWorker

### Community 11 - "Game Analysis Pipeline"
Cohesion: 0.12
Nodes (11): AnalysisSettings, analyze_game(), _evaluate(), Line, _merge_top(), _mover_win(), PositionEval, _pv_to_san() (+3 more)

### Community 12 - "Game Report Screen"
Cohesion: 0.12
Nodes (9): GameAnalysis, _dot(), ReportPage, label_text(), muted(), player_info(), PlayerBlock, result_html() (+1 more)

### Community 13 - "Board, Icons & Theme"
Cohesion: 0.11
Nodes (4): avatar(), side_chip(), swatch(), tint()

### Community 14 - "Chessboard Widget"
Cohesion: 0.16
Nodes (3): BoardWidget, test_board_click_to_move_emits(), test_board_square_mapping()

### Community 15 - "Accuracy & Win-Probability Math"
Cohesion: 0.17
Nodes (4): game_accuracy(), move_accuracy(), win_percent(), fmt_eval()

## Knowledge Gaps
- **10 isolated node(s):** `LABEL_COLORS (chess_reviewer/ui/theme.py)`, `Settings Dialog`, `Live Eval Bar`, `Critical Move Navigation (N / P)`, `Command Line Interface (chess_reviewer.cli)` (+5 more)
  These have ≤1 connection - possible missing edges or undocumented components. (Counts symbols only; 198 node(s) total have ≤1 connection when file, concept and rationale nodes are included.)
- **4 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `ReviewPage` connect `Review Page Controller` to `Coach Agent & Claude Client`, `Fact Sheets & Move Facts`, `Follow-up Chat Engine`, `Chess.com & Lichess Sources`, `Stockfish Engine Service`, `Move Labels & Coach Panel`, `Main Window & App Flow`, `Eval Bar Widget`, `UI Modules & Config`, `Game Report Screen`, `Chessboard Widget`, `Eval Graph Interactions`?**
  _High betweenness centrality (0.155) - this node is a cross-community bridge._
- **Are the 20 inferred relationships involving `ReviewPage` (e.g. with `MainWindow` and `ChatContext`) actually correct?**
  _`ReviewPage` has 20 INFERRED edges - model-reasoned connections that need verification._
- **What connects `LABEL_COLORS (chess_reviewer/ui/theme.py)`, `Settings Dialog`, `Live Eval Bar` to the rest of the system?**
  _10 weakly-connected nodes found - possible documentation gaps or missing edges._
- **Should `Coach Agent & Claude Client` be split into smaller, more focused modules?**
  _Cohesion score 0.05389876880984952 - nodes in this community are weakly interconnected._
- **Why does `Settings` connect `Coach Agent & Claude Client` to `Follow-up Chat Engine`, `Review Page Controller`, `Main Window & App Flow`, `Eval Bar Widget`, `UI Modules & Config`, `Game Analysis Pipeline`?**
  _High betweenness centrality (0.081) - this node is a cross-community bridge._
- **Are the 8 inferred relationships involving `Settings` (e.g. with `CoachAgent` and `main()`) actually correct?**
  _`Settings` has 8 INFERRED edges - model-reasoned connections that need verification._
- **Should `Fact Sheets & Move Facts` be split into smaller, more focused modules?**
  _Cohesion score 0.07814207650273224 - nodes in this community are weakly interconnected._