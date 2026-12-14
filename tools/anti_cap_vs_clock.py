"""Сравнить два способа управления временем в antichess на 30+0.

A: жёсткий лимит на ход (movetime) — как сейчас в боте.
B: обычные часы wtime/btime, движок сам распоряжается временем.

Проверяем, не теряем ли мы силу из-за movetime.
"""
from __future__ import annotations

import sys
import time

import chess
import chess.variant

sys.path.insert(0, "tools")
sys.path.insert(0, ".")
from uci import UciEngine  # noqa: E402

EXE = "engines/fairy-stockfish-largeboard-dev-bmi2.exe"
OPTS = {
    "Threads": 6,
    "Hash": 512,
    "Move Overhead": 80,
    "EvalFile": "engines/antichess-dd3cbe53cd4e.nnue",
}
CLOCK_MS = 30_000
FRACTION = 0.05
GAMES = 10


def new_engine() -> UciEngine:
    engine = UciEngine(EXE)
    config = {"UCI_Variant": "antichess"}
    config.update(OPTS)
    engine.initialize(config)
    return engine


def play_game(capped_white: bool) -> tuple[str, str]:
    capped = new_engine()
    clocks_engine = new_engine()
    board = chess.variant.AntichessBoard()
    clocks = {chess.WHITE: CLOCK_MS, chess.BLACK: CLOCK_MS}

    def side(mover: chess.Color) -> str:
        return "capped" if (mover == chess.WHITE) == capped_white else "clocks"

    try:
        while not board.is_game_over() and len(board.move_stack) < 300:
            mover = board.turn
            ours = side(mover)
            engine = capped if ours == "capped" else clocks_engine
            started = time.monotonic()
            if ours == "capped":
                limit = max(50, int(clocks[mover] * FRACTION))
                move_uci = engine.play(board.fen(), limit)
            else:
                move_uci = engine.play_with_clock(board.fen(), clocks[chess.WHITE], clocks[chess.BLACK])
            clocks[mover] -= max(int((time.monotonic() - started) * 1000), 1)

            if clocks[mover] <= 0:
                other = chess.BLACK if mover == chess.WHITE else chess.WHITE
                return side(other), "флаг"
            if not move_uci:
                other = chess.BLACK if mover == chess.WHITE else chess.WHITE
                return side(other), "нет хода"
            move = chess.Move.from_uci(move_uci)
            if move not in board.legal_moves:
                other = chess.BLACK if mover == chess.WHITE else chess.WHITE
                return side(other), "нелегальный"
            board.push(move)
    finally:
        capped.quit()
        clocks_engine.quit()

    outcome = board.outcome()
    if outcome is None or outcome.winner is None:
        return "draw", "ничья"
    return side(outcome.winner), outcome.termination.name


def main() -> int:
    wins = draws = losses = 0
    lines: list[str] = []
    for index in range(1, GAMES + 1):
        capped_white = index % 2 == 1
        result, reason = play_game(capped_white)
        if result == "draw":
            draws += 1
            mark = "="
        elif result == "capped":
            wins += 1
            mark = "+"
        else:
            losses += 1
            mark = "-"
        colour = "белыми" if capped_white else "чёрными"
        line = f"  {index:2d}: {mark} ({reason[:18]:18s}) лимит {colour} -> {wins}/{draws}/{losses}"
        lines.append(line)
        print(line, flush=True)
    lines.append(f"\nmovetime против часов: {wins} побед, {draws} ничьих, {losses} поражений из {GAMES}")
    with open(".tmp/anti_cap_vs_clock.txt", "w", encoding="utf-8") as out:
        out.write("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
