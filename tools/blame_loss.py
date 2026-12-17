"""Найти в партии ход, где оценка рухнула — то есть где бот ошибся.

    python tools/blame_loss.py --max 8
"""
from __future__ import annotations

import argparse
import io
import sys
import urllib.request

ROOT = "."
sys.path.insert(0, ROOT)
sys.path.insert(0, "./tools")

import chess  # noqa: E402
import chess.engine  # noqa: E402
import chess.pgn  # noqa: E402

USER = "BestBotAtomic"
API = f"https://lichess.org/api/games/user/{USER}"
ENGINE = "engines/stockfish-windows-x86-64-universal.exe"


def fetch_games(max_games: int) -> str:
    request = urllib.request.Request(
        f"{API}?max={max_games}&perfType=bullet&clocks=true",
        headers={"Accept": "application/x-chess-pgn", "User-Agent": USER},
    )
    return urllib.request.urlopen(request, timeout=60).read().decode()


def analyse(game: chess.pgn.Game, depth: int) -> list[str]:
    ours_white = game.headers.get("White") == USER
    board = game.board()
    lines: list[str] = []
    worst: tuple[int, float, str, float] | None = None

    engine = chess.engine.SimpleEngine.popen_uci(ENGINE)
    try:
        engine.configure({"Threads": 4, "Hash": 256})
        previous_cp: float | None = None
        move_number = 0
        for move in game.mainline_moves():
            move_number += 1
            is_ours = (board.turn == chess.WHITE) == ours_white
            info = engine.analyse(board, chess.engine.Limit(depth=depth))
            score = info.get("score")
            cp = float(score.pov(chess.WHITE).score(mate_score=10000) or 0) if score else 0.0
            if is_ours and previous_cp is not None:
                # насколько ухудшилась наша позиция после нашего хода
                drop = (previous_cp - cp) if ours_white else (cp - previous_cp)
                if drop > (worst[1] if worst else 0):
                    worst = (move_number, drop, board.san(move), cp)
            previous_cp = cp
            board.push(move)
    finally:
        engine.quit()

    if worst:
        number, drop, san, cp = worst
        colour = "белые" if ours_white else "чёрные"
        lines.append(f"  худший ход: {number//2 + (1 if number % 2 else 0)}... {san} — "
                     f"потеря {drop:.0f} сантипешек")
    return lines


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--max", type=int, default=8)
    parser.add_argument("--depth", type=int, default=12)
    args = parser.parse_args()

    text = fetch_games(args.max)
    report: list[str] = []
    stream = io.StringIO(text)
    while True:
        game = chess.pgn.read_game(stream)
        if game is None:
            break
        headers = game.headers
        ours_white = headers.get("White") == USER
        result = headers.get("Result")
        lost = (result == "0-1") if ours_white else (result == "1-0")
        if not lost:
            continue
        colour = "белыми" if ours_white else "чёрными"
        report.append(
            f"{headers.get('UTCTime')} {headers.get('Variant')} {headers.get('TimeControl')} "
            f"{colour} против {headers.get('Black') if ours_white else headers.get('White')} "
            f"({headers.get('Termination')})"
        )
        report.extend(analyse(game, args.depth))
        if len(report) > 30:
            break

    text_out = "\n".join(report) or "поражений не найдено"
    print(text_out)
    with open(".tmp/blame_report.txt", "w", encoding="utf-8") as out:
        out.write(text_out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
