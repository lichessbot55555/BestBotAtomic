"""Сравнить наш бот с ботами BeliberdoZavr и GlupoZavr по всем вариантам.

    python tools/compare_bots.py                  # все варианты, 12 партий на вариант
    python tools/compare_bots.py --games 20 --movetime 300
    python tools/compare_bots.py --variants atomic,horde

Как сравниваем: берём движок и UCI-опции, которые реально использует каждый бот
(из их config.yml на GitHub), ставим сторонам ОДИНАКОВЫЕ ресурсы (потоки/хеш) и
одинаковое время на ход, играем партии с переменой цвета. Так меряется сила
движка+оценки, а не размер железа.

Конфиги соперников (по их репозиториям на GitHub):
  BeliberdoZavr (BotLi): standard -> stockfish, atomic -> atomic-stockfish,
                         horde -> horde-stockfish; остальные варианты -> запасной
                         мультивариантный движок (fairy-stockfish), книг и таблиц нет.
  GlupoZavr (lichess-bot): по умолчанию fairy-stockfish, standard -> stockfish;
                         книги gm2001/atomic/horde, NNUE-файлы не указаны.
"""
from __future__ import annotations

import argparse
import os
import random
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

from lib.config import load_config  # noqa: E402
from lib.engine_wrapper import engine_settings  # noqa: E402
from uci import UciEngine  # noqa: E402

import match  # noqa: E402
import variants  # noqa: E402

ENGINES = os.path.join(ROOT, "engines")

# Их движки (как в их конфигах).
THEIR_ENGINES = {
    "standard": "stockfish-windows-x86-64-universal.exe",
    "fromPosition": "stockfish-windows-x86-64-universal.exe",
    "chess960": "stockfish-windows-x86-64-universal.exe",
    "atomic": "atomic-stockfish-windows-x86-64-bmi2.exe",
    "horde": "horde-stockfish.exe",
    "antichess": "fairy-stockfish-largeboard-dev-bmi2.exe",
    "crazyhouse": "fairy-stockfish-largeboard-dev-bmi2.exe",
    "kingOfTheHill": "fairy-stockfish-largeboard-dev-bmi2.exe",
    "racingKings": "fairy-stockfish-largeboard-dev-bmi2.exe",
    "threeCheck": "fairy-stockfish-largeboard-dev-bmi2.exe",
}

# Их нейросети: у Horde-Stockfish своя, у остальных в конфигах EvalFile не задан.
THEIR_NETS = {
    "horde": os.path.join(ENGINES, "Horde_v1.nnue"),
}


# Их настройки движков «как развёрнуто» (из config.yml их репозиториев).
THEIR_OPTIONS = {
    "standard": {"Threads": 1, "Hash": 256, "Move Overhead": 200},
    "fromPosition": {"Threads": 1, "Hash": 256, "Move Overhead": 200},
    "chess960": {"Threads": 1, "Hash": 256, "Move Overhead": 200},
    "atomic": {"Threads": 3, "Hash": 1024, "Move Overhead": 300},
    "horde": {"Threads": 3, "Hash": 1024, "Move Overhead": 300},
}


class FakeGame:
    def __init__(self, variant_name: str) -> None:
        self.variant_name = variant_name


def our_engine(config, variant_key: str) -> tuple[str, str | None, dict]:
    """Наш движок, наша сеть и наши UCI-опции для варианта (из config.yml)."""
    settings = engine_settings(config, FakeGame(variants.LICHESS_NAMES[variant_key]))
    path = os.path.join(settings.lookup("dir"), settings.lookup("name"))
    options = dict(settings.lookup("uci_options").items()) if settings.lookup("uci_options") else {}
    return os.path.abspath(path), options.get("EvalFile"), options


def their_engine(variant_key: str) -> tuple[str, str | None]:
    """Их движок и сеть для варианта."""
    return os.path.join(ENGINES, THEIR_ENGINES[variant_key]), THEIR_NETS.get(variant_key)


def run_variant(config, variant_key: str, games: int, movetime: int,
                threads: int, hash_mb: int, opening_plies: int,
                clock_ms: int | None = None, increment_ms: int = 0,
                as_deployed: bool = False) -> dict:
    """Сыграть матч по одному варианту и вернуть статистику.

    Если задан clock_ms — играем с настоящими часами (например 30+0), иначе
    с фиксированным временем на ход.
    """
    our_path, our_net, our_options = our_engine(config, variant_key)
    their_path, their_net = their_engine(variant_key)
    board = variants.board_for(variant_key)

    engine_ours = UciEngine(our_path)
    our_full = match.engine_options(engine_ours, threads, hash_mb, our_net, board)
    # Наш бот реально играет со своими таблицами/опциями — пусть и в тесте так будет.
    for name, value in our_options.items():
        if name.lower() in {"threads", "hash", "move overhead", "uci_variant", "uci_chess960"}:
            continue
        if engine_ours.supports(name):
            our_full[name] = value
    engine_ours.initialize(our_full)
    engine_theirs = UciEngine(their_path)
    their_full = match.engine_options(engine_theirs, threads, hash_mb, their_net, board)
    if as_deployed:
        # Берём их реальные настройки из конфига их ботов (Threads/Hash/Overhead).
        for name, value in THEIR_OPTIONS.get(variant_key, {}).items():
            if engine_theirs.supports(name):
                their_full[name] = value
    engine_theirs.initialize(their_full)

    rng = random.Random(hash(variant_key) & 0xFFFF)
    score = 0.0
    wins = losses = draws = 0
    details: list[str] = []
    started = time.time()
    try:
        for number in range(1, games + 1):
            if number % 2 == 1:
                white, black, ours_is_white = engine_ours, engine_theirs, True
            else:
                white, black, ours_is_white = engine_theirs, engine_ours, False
            winner, reason = match.play_game(white, black, variant_key, movetime, opening_plies, rng,
                                             clock_ms=clock_ms, increment_ms=increment_ms)
            if winner == "draw":
                draws += 1
                score += 0.5
                mark = "="
            elif (winner == "white") == ours_is_white:
                wins += 1
                score += 1.0
                mark = "+"
            else:
                losses += 1
                mark = "-"
            details.append(f"{mark}({reason})")
            print(f"    партия {number:2d}: {mark} ({reason}) — мы {wins} / ничьи {draws} / они {losses}",
                  flush=True)
    finally:
        engine_ours.quit()
        engine_theirs.quit()

    share = score / games
    return {
        "variant": variant_key,
        "games": games,
        "wins": wins,
        "draws": draws,
        "losses": losses,
        "share": share,
        "elo": match.elo_difference(share),
        "seconds": time.time() - started,
        "our_engine": os.path.basename(our_path),
        "their_engine": os.path.basename(their_path),
        "details": " ".join(details),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Сравнить наш бот с ботами соперников")
    parser.add_argument("--variants", default=",".join(variants.VARIANT_KEYS))
    parser.add_argument("--games", type=int, default=12)
    parser.add_argument("--movetime", type=int, default=200)
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--hash", type=int, default=512)
    parser.add_argument("--opening-plies", type=int, default=2)
    parser.add_argument("--clock", type=int, default=0,
                        help="играть с часами: столько секунд на партию (например 30 для 30+0)")
    parser.add_argument("--increment", type=int, default=0, help="добавка секунд на ход")
    parser.add_argument("--as-deployed", action="store_true",
                        help="играть их реальными настройками из их конфигов (Threads/Hash/Overhead)")
    args = parser.parse_args()

    config = load_config("config.yml")
    wanted = [name.strip() for name in args.variants.split(",") if name.strip()]

    if args.clock:
        mode = f"часы {args.clock}+{args.increment} (реальный пулевой режим)"
    else:
        mode = f"фиксированные {args.movetime} мс/ход"
    print(f"Вариантов: {len(wanted)}, партий на вариант: {args.games}, {mode}, "
          f"{args.threads} потоков / {args.hash} МБ у обеих сторон")
    print()
    results = []
    for variant_key in wanted:
        print(f"--- {variant_key} ---", flush=True)
        result = run_variant(config, variant_key, args.games, args.movetime,
                             args.threads, args.hash, args.opening_plies,
                             clock_ms=args.clock * 1000 if args.clock else None,
                             increment_ms=args.increment * 1000,
                             as_deployed=args.as_deployed)
        results.append(result)
        print(f"    мы {result['wins']} / ничьи {result['draws']} / они {result['losses']} "
              f"-> доля {result['share']:.2f} ({result['elo']:+.0f} Эло), "
              f"{result['seconds']:.0f} c", flush=True)

    print()
    print(f"{'вариант':14s} {'счёт (мы-ничьи-они)':22s} {'доля':>6s} {'Эло':>7s}")
    print("-" * 54)
    for result in results:
        elo = "  ∞" if result["elo"] in (float("inf"), float("-inf")) else f"{result['elo']:+.0f}"
        print(f"{result['variant']:14s} {result['wins']:2d}-{result['draws']:2d}-{result['losses']:2d}"
              f"{'':12s} {result['share']:6.2f} {elo:>7s}")
    print()
    total_games = sum(r["games"] for r in results)
    total_score = sum(r["share"] * r["games"] for r in results)
    overall = total_score / total_games
    print(f"ИТОГО: {int(total_score)} из {total_games} ({overall:.3f}) => "
          f"{match.elo_difference(overall):+.0f} Эло в нашу пользу")
    return 0


if __name__ == "__main__":
    sys.exit(main())
