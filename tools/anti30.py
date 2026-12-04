"""Матч antichess на реальных часах 30+0.

Наши настройки против другого движка (Fairy-Stockfish с иной конфигурацией).
Каждая партия — свежие процессы, чтобы не было рассинхронизации UCI.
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
# Наша деплой-конфигурация antichess_bullet.
OURS = {
    "Threads": 4,
    "Hash": 256,
    "Move Overhead": 80,
    "EvalFile": "engines/antichess-dd3cbe53cd4e.nnue",
}
# Другой движок: та же база, но без сети и с настройками соперника.
THEIR = {"Threads": 3, "Hash": 1024, "Move Overhead": 300}
CLOCK_MS = 30_000
GAMES = 12


def new_engine(options: dict) -> UciEngine:
    engine = UciEngine(EXE)
    config = {"UCI_Variant": "antichess"}
    config.update(options)
    engine.initialize(config)
    return engine


def play_game(ours_white: bool) -> tuple[str, str]:
    """Сыграть партию. Возвращает (победитель: ours/theirs/draw, причина)."""
    ours = new_engine(OURS)
    theirs = new_engine(THEIR)
    board = chess.variant.AntichessBoard()
    clocks = {chess.WHITE: CLOCK_MS, chess.BLACK: CLOCK_MS}

    def side(mover: chess.Color) -> str:
        return "ours" if (mover == chess.WHITE) == ours_white else "theirs"

    try:
        while not board.is_game_over() and len(board.move_stack) < 300:
            mover = board.turn
            engine = ours if side(mover) == "ours" else theirs
            started = time.monotonic()
            move_uci = engine.play_with_clock(board.fen(), clocks[chess.WHITE], clocks[chess.BLACK])
            clocks[mover] -= max(int((time.monotonic() - started) * 1000), 1)

            if clocks[mover] <= 0:
                return side(chess.BLACK if mover == chess.WHITE else chess.WHITE), "флаг"
            if not move_uci:
                return side(chess.BLACK if mover == chess.WHITE else chess.WHITE), "нет хода"

            move = chess.Move.from_uci(move_uci)
            if move not in board.legal_moves:
                return side(chess.BLACK if mover == chess.WHITE else chess.WHITE), "нелегальный"
            board.push(move)
    finally:
        ours.quit()
        theirs.quit()

    outcome = board.outcome()
    if outcome is None or outcome.winner is None:
        return "draw", "ничья"
    return side(outcome.winner), outcome.termination.name


def main() -> int:
    wins = draws = losses = 0
    lines: list[str] = []
    for index in range(1, GAMES + 1):
        ours_white = index % 2 == 1
        result, reason = play_game(ours_white)
        if result == "draw":
            draws += 1
            mark = "="
        elif result == "ours":
            wins += 1
            mark = "+"
        else:
            losses += 1
            mark = "-"
        colour = "белыми" if ours_white else "чёрными"
        line = f"  {index:2d}: {mark} ({reason[:22]:22s}) наши {colour} -> {wins}/{draws}/{losses}"
        lines.append(line)
        print(line, flush=True)

    score = (wins + 0.5 * draws) / GAMES
    lines.append(f"\nИТОГО 30+0: наши +{wins} ={draws} -{losses} из {GAMES}, доля {score:.2f}")
    with open(".tmp/anti30_result.txt", "w", encoding="utf-8") as out:
        out.write("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
