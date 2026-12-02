# ♞ Chess Game Reviewer

A desktop app that reviews your chess games. It pulls your recent games from chess.com or Lichess (or takes any PGN), analyzes every move with Stockfish on your own machine, and has a Claude coach explain the key moments in plain language. Then you can ask the coach follow-up questions.

- **Move-by-move analysis:** every move is labeled Brilliant, Great, Best, Excellent, Good, Book, Inaccuracy, Mistake, Missed win or Blunder, with an eval graph and accuracy scores.
- **Game report:** after analysis you see how many of each kind of move both players made, before you step through the game.
- **Live eval bar:** a bar beside the board shows who's winning in the current position and how deep Stockfish has searched, updating as you move.
- **Short, direct explanations on request:** press **Explain** (or X) on any move for a 1–3 sentence verdict like "This move hangs your knight on f6." After an explanation, red arrows show the opponent's punishing tactic, and **Show tactic** (or T) plays it out on the board. The coach only describes moves, lines and tactics that Stockfish and the tactics detector actually found. It doesn't make up variations.
- **Follow-up chat:** ask "what about Nf5 here?" and the coach checks the move with Stockfish before it answers.
- **Explore variations:** click pieces to try other moves, ask for the engine's move, then jump back to the game.
- **Coach personas:** Friendly Coach, Brutal GM, Sarcastic Trash-Talker, Captain Checkmate or Grug the Caveman. They change the tone, not the analysis.
- **Free and local:** Stockfish runs on your computer and you use your own Anthropic API key. The coach panel shows what each game cost.

## Requirements

- Python 3.10 or newer
- A Stockfish binary (free, see [Setting up Stockfish](#setting-up-stockfish))
- An [Anthropic API key](https://console.anthropic.com/settings/keys) for the AI coach. **Optional:** without one, the app still analyzes games and shows templated explanations.

Works on macOS, Linux and Windows.

## Quick start

```bash
git clone https://github.com/mattacorns24/chess-game-reviewer.git
cd chess-game-reviewer

python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt

cp .env.example .env               # Windows: copy .env.example .env
# then open .env and paste your ANTHROPIC_API_KEY
```

Get Stockfish (next section), then launch:

```bash
python -m chess_reviewer
```

**On macOS** you can also double-click **`Chess Game Reviewer.app`** in the project folder to launch it without a Terminal window. It runs the app from the `.venv` next to it, so set that up first, and keep the `.app` inside the project folder. The first time, macOS may say it can't verify the app because it was downloaded: right-click it and choose **Open** once. If a launch seems to do nothing, check `~/Library/Logs/chess-game-reviewer.log`.

## Setting up Stockfish

Stockfish is the chess engine that does the analysis. It isn't included in this repo, so you need to download it once. The app looks for it in this order and uses the first one that works:

1. `stockfish_path` in `settings.json` (edit the file by hand; it isn't in the Settings dialog)
2. The `STOCKFISH_PATH` variable in `.env`
3. **Any file named `stockfish*` anywhere in the project folder** (easiest option)
4. `stockfish` on your system `PATH`

### Option A: drop it in the project folder (recommended)

1. Download the build for your system from [stockfishchess.org/download](https://stockfishchess.org/download/).
2. Unzip it into the project folder. Leaving the unzipped folder as it is (for example `stockfish/stockfish-macos-m1-apple-silicon`) is fine.
3. That's it. The app finds it automatically. On macOS and Linux it makes the file executable, and on macOS it also clears the "downloaded from the internet" quarantine flag.

Stockfish files in the project root are gitignored, so they won't be committed.

**Which build should I download?**

| System | Build |
|---|---|
| Mac with Apple Silicon (M1 and later) | `macOS Apple Silicon` |
| Intel Mac | `macOS x86-64` (or the universal build if it's offered) |
| Windows (most PCs from the last 10 years) | `x86-64 AVX2` |
| Linux (most PCs from the last 10 years) | `Ubuntu x86-64 AVX2` |
| Older CPU, or if the AVX2 build crashes | The plain `x86-64` build for your OS |

### Option B: install it with a package manager

```bash
brew install stockfish            # macOS (Homebrew)
sudo apt install stockfish        # Debian / Ubuntu
winget install stockfish          # Windows
```

The installed `stockfish` lands on your `PATH`, and the app finds it there. (On Debian/Ubuntu, apt may put it in `/usr/games`. If the app can't find it, set `STOCKFISH_PATH=/usr/games/stockfish`.)

### Option C: point to it explicitly

Put the full path in `.env`:

```bash
STOCKFISH_PATH=/path/to/stockfish
```

### Check that it works

```bash
python -c "from chess_reviewer.engine.stockfish import find_stockfish; print(find_stockfish())"
```

This prints the path it found, or `Stockfish binary not found...` if it found nothing.

**macOS says the binary "can't be opened because Apple cannot check it":** the app normally removes the quarantine flag on its own. If you still see this, run `xattr -d com.apple.quarantine /path/to/stockfish` once.

## Configuration

### `.env` (secrets, gitignored)

Copy `.env.example` to `.env`. Every variable is optional:

| Variable | Purpose |
|---|---|
| `ANTHROPIC_API_KEY` | Turns on the Claude coach (explanations and chat). Without it, templated explanations are used. |
| `STOCKFISH_PATH` | Full path to Stockfish, if it isn't found automatically |
| `LICHESS_TOKEN` | Free [Lichess token](https://lichess.org/account/oauth/token) (no scopes needed). Fixes "not found" errors from Lichess. |
| `CHESS_REVIEWER_MODEL` | `haiku`, `sonnet`, `opus`, or a full model ID. Overrides the model chosen in Settings. |

### In-app settings

Open **File → Settings…** (`Cmd+,` on macOS, `Ctrl+,` elsewhere) to choose the Claude model, coach persona, thinking effort and analysis time, and to manage saved accounts. **Stop thinking at depth** caps how deep Stockfish searches, both in the live eval bar and in the game analysis. Each step is one half-move; higher is stronger but slower. Accounts are saved when you tick **Remember this account** while fetching, and they tell the app which side you played. Settings are saved to `settings.json` in the project folder, which is gitignored.

**On cost:** Haiku is the cheapest model, Sonnet (the default) balances quality and price, and Opus gives the most thorough explanations. The running cost for the current game is shown in the coach panel.

## Usage

1. **Load games:** on the start page, pick chess.com or Lichess, type a username and click **Fetch games**. Or use the **Paste / Open PGN** tab. The list shows date, players, result, number of moves, time control and opening.
2. **Analyze:** double-click a game, or select it and click **Review selected game ▶**. The app analyzes every move, which takes a minute or so depending on your depth settings.
3. **Read the report:** see how many Brilliant, Great, Best, … Blunder moves each player made. Click **Start review**, or click the graph to start at a specific moment.
4. **Review:** the board opens at the start. Step through with ← and →, or press **N** / **P** to jump to your next or previous critical move (your mistakes plus your Brilliant and Great moves). Press **X** or **Explain this move** for the coach's take; on a mistake, red arrows then mark the opponent's tactic and **T** / **Show tactic** plays it move by move (Esc returns to the game), type a follow-up question, or type a move like `Nf3` (or click pieces) to try other lines. **Report** reopens the game report and **Games** goes back to your list, where you can resume the review.

### Command line

The same analysis works without the GUI:

```bash
python -m chess_reviewer.cli samples/opera_game.pgn                    # move table
python -m chess_reviewer.cli samples/opera_game.pgn --explain          # + offline explanations
python -m chess_reviewer.cli samples/opera_game.pgn --explain --agent --persona gm   # + Claude coach
```

Run `python -m chess_reviewer.cli --help` for all options (`--game`, `--stockfish`, `--model`, `--me`, depth/time settings and more).

## Project layout

```
chess_reviewer/
  engine/    Stockfish lookup, game analysis, move classification, tactic detection, fact sheets
  agent/     Claude coach: prompts, personas, follow-up chat with Stockfish tools, offline templates
  sources/   chess.com and Lichess API clients, PGN parsing
  ui/        PySide6 desktop app: start page, review page, board, eval graph, coach panel
  cli.py     Command-line entry point
tests/       pytest suite with recorded API fixtures
samples/     Example PGN (Morphy's Opera Game)
```

## Running tests

```bash
pip install -r requirements.txt
pytest
```

Some tests run Stockfish, so set it up first.

## Planned

- Voice narration of coach commentary (macOS `say`). The setting exists, but narration isn't wired up yet.
- Packaged app downloads, so you don't have to set up Python.

## License

[MIT](LICENSE) © 2026 Matthew Akins.

Stockfish is a separate program licensed under the [GPL-3.0](https://github.com/official-stockfish/Stockfish/blob/master/Copying.txt). This repo doesn't include or distribute it. You download it yourself, and this app talks to it over the standard UCI protocol. If you distribute a bundle that includes the Stockfish binary, you must follow the GPL's terms for that binary.
