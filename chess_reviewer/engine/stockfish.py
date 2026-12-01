"""Locate and launch the Stockfish binary that lives in the project folder."""
from __future__ import annotations

import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import chess.engine

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class StockfishNotFound(RuntimeError):
    pass


def find_stockfish(explicit: str | os.PathLike | None = None) -> Path:
    """Return path to a Stockfish executable.

    Search order: explicit arg, $STOCKFISH_PATH, project folder (recursive glob
    for files named stockfish*), then $PATH.
    """
    candidates: list[Path] = []
    if explicit:
        candidates.append(Path(explicit))
    if env := os.environ.get("STOCKFISH_PATH"):
        candidates.append(Path(env))

    skip_dirs = {".venv", "__pycache__", "chess_reviewer", ".git"}
    for p in sorted(PROJECT_ROOT.rglob("stockfish*")):
        if skip_dirs & set(p.relative_to(PROJECT_ROOT).parts) or not p.is_file():
            continue
        if _is_native_binary(p):
            candidates.append(p)

    if which := shutil.which("stockfish"):
        candidates.append(Path(which))

    for c in candidates:
        if c.is_file():
            _make_runnable(c)
            if os.access(c, os.X_OK):
                return c
    raise StockfishNotFound(
        "Stockfish binary not found. Put it in the project folder or set STOCKFISH_PATH."
    )


_BINARY_MAGIC = (
    b"\xcf\xfa\xed\xfe",  # Mach-O 64-bit
    b"\xce\xfa\xed\xfe",  # Mach-O 32-bit
    b"\xca\xfe\xba\xbe",  # Mach-O universal
    b"\x7fELF",  # Linux
    b"MZ",  # Windows .exe
)


def _is_native_binary(path: Path) -> bool:
    try:
        with path.open("rb") as f:
            head = f.read(4)
    except OSError:
        return False
    return any(head.startswith(m) for m in _BINARY_MAGIC)


def _make_runnable(path: Path) -> None:
    """chmod +x and strip macOS quarantine flag so downloaded binaries can run."""
    try:
        mode = path.stat().st_mode
        if not mode & stat.S_IXUSR:
            path.chmod(mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    except OSError:
        pass
    if sys.platform != "darwin":
        return
    subprocess.run(
        ["xattr", "-d", "com.apple.quarantine", str(path)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )


def open_engine(
    path: str | os.PathLike | None = None,
    threads: int | None = None,
    hash_mb: int = 256,
) -> chess.engine.SimpleEngine:
    engine = chess.engine.SimpleEngine.popen_uci(str(find_stockfish(path)))
    threads = threads or max(1, (os.cpu_count() or 2) - 1)
    opts = {}
    if "Threads" in engine.options:
        opts["Threads"] = threads
    if "Hash" in engine.options:
        opts["Hash"] = hash_mb
    if opts:
        engine.configure(opts)
    return engine
