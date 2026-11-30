"""Матч двух движков в выбранном варианте: какой сильнее — тот и в бота.

Примеры:
    # atomic: Atomic-Stockfish против Fairy-Stockfish + atomic-нейросеть
    python tools/match.py --variant atomic \
        --a engines/fairy-stockfish-largeboard_x86-64.exe --a-eval engines/atomic-2cf13ff256cc.nnue \
        --b engines/atomic-stockfish-windows-x86-64-bmi2.exe --games 40

    # crazyhouse: Fairy-Stockfish + нейросеть против varifish
    python tools/match.py --variant crazyhouse \
        --a engines/fairy-stockfish-largeboard_x86-64.exe --a-eval engines/crazyhouse-8ebf84784ad2.nnue \
        --b engines/varifish.exe --games 20 --movetime 300

Партии играются парами (с переменой цвета), начало разыгрывается случайными
ходами, чтобы не играть одну и ту же партию много раз. Конец партии
определяется по правилам варианта через python-chess.
"""
from __future__ import annotations

import argparse
import math
import os
import random
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import chess  # noqa: E402

import variants  # noqa: E402
from uci import UciEngine  # noqa: E402

MAX_PLIES = {"standard": 300, "chess960": 300, "fromPosition": 300, "crazyhouse": 400}
DEFAULT_MAX_PLIES = 240


def engine_options(engine: UciEngine, threads: int, hash_mb: int,
                   eval_file: str | None, board: chess.Board) -> dict[str, object]:
    """Опции, которые движок реально поддерживает, включая вариант игры."""
    options: dict[str, object] = {}
    if engine.supports("Threads"):
        options["Threads"] = threads
    if engine.supports("Hash"):
        options["Hash"] = hash_mb
    if engine.supports("Move Overhead"):
        options["Move Overhead"] = 0
    for name, value in variants.uci_variant_options(board).items():
        if engine.supports(name):
            options[name] = value
    if eval_file and engine.supports("EvalFile"):
        options["EvalFile"] = os.path.abspath(eval_file)
        if engine.supports("Use NNUE"):
            options["Use NNUE"] = "true"
    return options


def play_game(white: UciEngine, black: UciEngine, variant_key: str, movetime_ms: int,
              opening_plies: int, rng: random.Random,
              clock_ms: int | None = None, increment_ms: int = 0) -> tuple[str, str]:
    """Сыграть партию. Возвращает (победитель, причина); победитель 'white'/'black'/'draw'.

    Если задан clock_ms, играем с настоящими часами (например 30+0): движок сам
    распоряжается временем, и проигрыш по времени — такое же поражение, как в игре.
    """
    board = variants.board_for(variant_key)
    max_plies = MAX_PLIES.get(variant_key, DEFAULT_MAX_PLIES)

    for _ in range(opening_plies):
        moves = list(board.legal_moves)
        if not moves or board.is_game_over():
            break
        board.push(rng.choice(moves))

    remaining = {chess.WHITE: clock_ms or 0, chess.BLACK: clock_ms or 0}

    while not board.is_game_over() and len(board.move_stack) < max_plies:
        engine = white if board.turn == chess.WHITE else black
        loser = "black" if board.turn == chess.WHITE else "white"
        started = time.monotonic()
        if clock_ms is None:
            move_uci = engine.play(board.fen(), movetime_ms)
        else:
            move_uci = engine.play_with_clock(board.fen(), remaining[chess.WHITE], remaining[chess.BLACK],
                                              increment_ms, increment_ms)
        spent_ms = (time.monotonic() - started) * 1000
        if clock_ms is not None:
            remaining[board.turn] -= spent_ms
            if remaining[board.turn] < 0:
                return loser, f"{engine.name}: флаг (время вышло)"
            remaining[board.turn] += increment_ms
        if not move_uci or move_uci == "(none)":
            return loser, f"{engine.name}: нет хода"
        try:
            move = chess.Move.from_uci(move_uci)
        except ValueError:
            return loser, f"{engine.name}: нечитаемый ход {move_uci}"
        if move not in board.legal_moves:
            return loser, f"{engine.name}: нелегальный ход {move_uci} в {board.fen()}"
        board.push(move)

    outcome = board.outcome()
    if outcome is not None and outcome.winner is not None:
        return ("white" if outcome.winner == chess.WHITE else "black"), outcome.termination.name.lower()
    if outcome is not None:
        return "draw", outcome.termination.name.lower()
    return "draw", "лимит ходов"


def elo_difference(score: float) -> float:
    """Пересчёт доли очков в разницу Эло."""
    if score <= 0.0:
        return -math.inf
    if score >= 1.0:
        return math.inf
    return -400.0 * math.log10(1.0 / score - 1.0)


def main() -> int:
    parser = argparse.ArgumentParser(description="Матч двух движков в одном варианте")
    parser.add_argument("--variant", default="atomic", choices=variants.VARIANT_KEYS)
    parser.add_argument("--a", required=True, help="Путь к движку A")
    parser.add_argument("--b", required=True, help="Путь к движку B")
    parser.add_argument("--a-eval", default=None, help="NNUE-файл для A (если не встроен)")
    parser.add_argument("--b-eval", default=None, help="NNUE-файл для B (если не встроен)")
    parser.add_argument("--games", type=int, default=40, help="Сколько партий всего")
    parser.add_argument("--movetime", type=int, default=300, help="Мс на ход")
    parser.add_argument("--threads", type=int, default=2, help="Потоков на движок")
    parser.add_argument("--hash", type=int, default=256, help="Хеш, МБ")
    parser.add_argument("--opening-plies", type=int, default=2, help="Случайных ходов в начале")
    parser.add_argument("--seed", type=int, default=12345)
    args = parser.parse_args()

    games = args.games if args.games % 2 == 0 else args.games + 1
    rng = random.Random(args.seed)
    board = variants.board_for(args.variant)

    print(f"Вариант: {args.variant}")
    print(f"A: {args.a}" + (f"  (net: {args.a_eval})" if args.a_eval else ""))
    print(f"B: {args.b}" + (f"  (net: {args.b_eval})" if args.b_eval else ""))
    print(f"Партий: {games}, {args.movetime} мс/ход, потоков на движок: {args.threads}")
    print()

    engine_a = UciEngine(args.a)
    engine_a.initialize(engine_options(engine_a, args.threads, args.hash, args.a_eval, board))
    engine_b = UciEngine(args.b)
    engine_b.initialize(engine_options(engine_b, args.threads, args.hash, args.b_eval, board))
    print(f"A = {engine_a.name}")
    print(f"B = {engine_b.name}")
    print()

    score_a = 0.0
    wins_a = wins_b = draws = 0
    started = time.time()

    try:
        for game_number in range(1, games + 1):
            if game_number % 2 == 1:
                white, black, a_is_white = engine_a, engine_b, True
            else:
                white, black, a_is_white = engine_b, engine_a, False

            winner, reason = play_game(white, black, args.variant, args.movetime,
                                       args.opening_plies, rng)
            if winner == "draw":
                draws += 1
                score_a += 0.5
                mark = "="
            elif (winner == "white") == a_is_white:
                wins_a += 1
                score_a += 1.0
                mark = "+"
            else:
                wins_b += 1
                mark = "-"

            print(f"  партия {game_number:3d}: {mark}  ({reason})  "
                  f"A {wins_a} / ничьи {draws} / B {wins_b}", flush=True)

    finally:
        engine_a.quit()
        engine_b.quit()

    score = score_a / games
    elapsed = time.time() - started
    print()
    print(f"Итог: A побед {wins_a}, ничьих {draws}, B побед {wins_b}  ({elapsed:.0f} c)")
    print(f"Доля очков A: {score:.3f}  =>  разница ~{elo_difference(score):+.0f} Эло")
    stronger = "A" if score > 0.5 else ("B" if score < 0.5 else "равны")
    print(f"Сильнее: {stronger}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
