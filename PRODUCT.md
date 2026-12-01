# Product

<!-- impeccable:product-schema 1 -->

## Platform

desktop

(macOS desktop app built with PySide6/Qt. Not web, iOS, or Android: web and native mobile guidance don't apply. Qt widgets, QSS styling and macOS conventions (menu bar, Cmd+, for Settings) are the native layer.)

## Users
The owner and a few friends who run the app on their own machines with their own API key. Skill levels vary, from beginners who need plain language to club players who read notation and lines fluently. The usual moment: right after a game (or a batch of recent games), wanting to know where it went wrong and why.

## Product Purpose
Chess Game Reviewer loads a player's games (fetched from chess.com or lichess by username, or pasted/opened as PGN), analyzes every move with local Stockfish, labels each move (Brilliant through Blunder), and has a Claude coach explain the key moments in plain prose. The player can then ask follow-up questions and explore variations on the board. Success means the player understands *why* a move was wrong and what the better idea was, not just that it was wrong.

## Positioning
- **Grounded explanations.** The coach turns a Stockfish + tactics-detector fact sheet into prose and must not invent moves, lines or tactics. Engine truth comes first, language second.
- **Follow-up chat with engine tools.** The player can ask the coach about a position, and it checks candidate moves with Stockfish (`evaluate_move`, `top_lines`) before it answers.
- **Personality.** Selectable coach personas change tone, never facts: Friendly Coach, Brutal GM, Sarcastic Trash-Talker, Captain Checkmate. Optional macOS voice narration.
- **Free and local.** Bundled local Stockfish, the user's own Anthropic API key, no subscription paywall.

## Operating Context
- Flow: Start page (platform tabs for chess.com / lichess, username and saved-account chips, "Paste / Open PGN" tab, game list) → analysis progress → Review page (board, move list, eval graph, status line, coach panel with chat, variation exploration with "Engine move" / "Back to game").
- Settings dialog: model (Haiku/Sonnet/Opus), persona, effort, saved accounts (used to tell which side the user played), Stockfish path, analysis depth/time, voice.
- The coach panel shows running API spend per game.
- A CLI (`python -m chess_reviewer.cli game.pgn`) prints the same report in the terminal.

## Capabilities and Constraints
- Stack: Python, python-chess, PySide6, pyqtgraph, anthropic, requests. Stockfish binary lives in `stockfish/`.
- Secrets in `.env` (ANTHROPIC_API_KEY); preferences in `settings.json` (gitignored).
- Move-label colors live in `chess_reviewer/ui/theme.py` (`LABEL_COLORS`). Their meanings are fixed, though the exact values aren't brand commitments. QtSvg ignores `#RRGGBBAA` alpha.
- Without an API key the app falls back to templated explanations (`agent/templates.py`).
- Terminology: move labels are Brilliant, Great, Best, Excellent, Good, Book, Inaccuracy, Mistake, Missed win, Blunder. "Coach" is the explainer voice.
- Undecided: distribution and packaging for friends (currently run from source).

## Brand Commitments
- Name: "Chess Game Reviewer" (window title, start-page heading with ♞).
- Persona voices as defined in `chess_reviewer/agent/personas.py`. Personas may roast the move but never insult the person.

## Evidence on Hand
- Sample game: `samples/opera_game.pgn`. Test fixtures: `tests/fixtures/chesscom_month.json`, `tests/fixtures/lichess_games.ndjson`.
- No testimonials, user counts, or benchmarks exist. Don't fabricate any.

## Product Principles
1. **Engine truth before eloquence.** Never show or say a chess claim the analysis can't back.
2. **Explain the why.** A label without the idea behind the better move is half a review.
3. **Serve both ends of the skill range.** Plain language by default, depth on request (chat, variations, effort setting).
4. **Personality is a layer, not the substance.** Personas and voice add fun without changing facts or hiding the lesson.
5. **Respect the user's machine and wallet.** Local engine, visible API cost, no paywall.
