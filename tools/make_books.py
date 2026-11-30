"""Собрать дебютные книги Polyglot (.bin) для каждого варианта.

    python tools/make_books.py                 # все варианты из config.yml
    python tools/make_books.py --variants atomic,standard
    python tools/make_books.py --plies 8 --breadth 2

Идея: книгу пишем не «из интернета», а из игры наших же сильнейших движков.
Движок на каждый вариант делает поиск в позиции, мы берём 2-3 лучших хода
и складываем их в книгу с весами, равными их оценкам. Так книга:
  * не тянет бота в слабые/устаревшие варианты дебюта;
  * экономит время в пуле (ход из книги делается мгновенно);
  * полностью воспроизводима (никаких сторонних файлов).

Формат — стандартный Polyglot, lichess-bot читает его через python-chess.
"""
from __future__ import annotations

import argparse
import os
import struct
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import chess  # noqa: E402
import chess.engine  # noqa: E402
import chess.polyglot  # noqa: E402

import variants  # noqa: E402
from lib.config import load_config  # noqa: E402
from lib.engine_wrapper import engine_settings  # noqa: E402

BOOKS_DIR = os.path.join(ROOT, "engines", "books")

# Ключ варианта (engine.per_variant) -> ключ книги в polyglot (как в lichess-bot).
BOOK_KEYS = {
    "standard": "standard",
    "fromPosition": "standard",
    "chess960": "chess960",
    "atomic": "atomic",
    "antichess": "antichess",
    "crazyhouse": "crazyhouse",
    "horde": "horde",
    "kingOfTheHill": "kingofthehill",
    "racingKings": "racingkings",
    "threeCheck": "3check",
}


class FakeGame:
    """Заглушка модели партии — engine_settings нужен только variant_name."""

    def __init__(self, variant_name: str) -> None:
        self.variant_name = variant_name


def write_polyglot_entry(handle, board: chess.Board, move: chess.Move, weight: int, learn: int = 0) -> None:
    """Записать одну запись в формате Polyglot (16 байт)."""
    key = chess.polyglot.zobrist_hash(board)
    raw_move = ((move.from_square & 0x3F) << 6) | (move.to_square & 0x3F)
    raw_move |= ((move.promotion or 0) & 0x7) << 12
    handle.write(struct.pack(">QHHI", key, raw_move, weight, learn))


def engine_for_variant(config, variant_key: str):
    """Создать движок под вариант так же, как это делает бот."""
    settings = engine_settings(config, FakeGame(variants.LICHESS_NAMES[variant_key]))
    path = os.path.join(settings.lookup("dir"), settings.lookup("name"))
    options = dict(settings.lookup("uci_options").items()) if settings.lookup("uci_options") else {}
    options.pop("UCI_Variant", None)
    options.pop("UCI_Chess960", None)
    options["Threads"] = 4
    options["Hash"] = 512
    engine = chess.engine.SimpleEngine.popen_uci(os.path.abspath(path))
    engine.configure({name: value for name, value in options.items()
                      if name.lower() in {key.lower() for key in engine.options}})
    return engine


def build_book(config, variant_key: str, plies: int, breadth: int, depth: int) -> tuple[str, int]:
    """Сгенерировать книгу для варианта. Возвращает (путь, число записей)."""
    book_key = BOOK_KEYS[variant_key]
    os.makedirs(BOOKS_DIR, exist_ok=True)
    path = os.path.join(BOOKS_DIR, f"{book_key}.bin")

    board = variants.board_for(variant_key)
    engine = engine_for_variant(config, variant_key)
    entries = 0
    try:
        with open(path, "wb") as handle:
            frontier = [board.copy()]
            for ply in range(plies):
                next_frontier = []
                for position in frontier:
                    if position.is_game_over():
                        continue
                    limit = chess.engine.Limit(depth=depth, time=2.0)
                    info_list = engine.analyse(position, limit, multipv=breadth)
                    written = 0
                    for info in info_list:
                        moves = info.get("pv") or []
                        if not moves:
                            continue
                        move = moves[0]
                        if move not in position.legal_moves:
                            continue
                        score = info.get("score")
                        # Вес: чем лучше оценка, тем больше вес (Polyglot: 0..65535).
                        if score is not None:
                            white_score = score.white().score(mate_score=10000) or 0
                            weight = max(1, min(65535, 1000 + white_score // 10))
                        else:
                            weight = 1000
                        write_polyglot_entry(handle, position, move, weight)
                        entries += 1
                        written += 1
                        child = position.copy()
                        child.push(move)
                        if not child.is_game_over():
                            next_frontier.append(child)
                    if written == 0:
                        continue
                # Убираем дубли позиций, чтобы не раздувать книгу.
                unique = {}
                for position in next_frontier:
                    unique[chess.polyglot.zobrist_hash(position)] = position
                frontier = list(unique.values())
                if not frontier:
                    break
    finally:
        engine.quit()

    return path, entries


def main() -> int:
    parser = argparse.ArgumentParser(description="Сгенерировать дебютные книги Polyglot")
    parser.add_argument("--variants", default="", help="список через запятую (по умолчанию все из config.yml)")
    parser.add_argument("--plies", type=int, default=8, help="глубина книги в полуходах")
    parser.add_argument("--breadth", type=int, default=2, help="сколько ходов писать из позиции")
    parser.add_argument("--depth", type=int, default=18, help="глубина поиска движка при генерации")
    args = parser.parse_args()

    config = load_config("config.yml")
    per_variant = dict(config.engine.lookup("per_variant").items()) if config.engine.lookup("per_variant") else {}
    wanted = [name.strip() for name in args.variants.split(",") if name.strip()] or list(per_variant)

    print(f"Варианты: {', '.join(wanted)} | полуходов {args.plies}, ширина {args.breadth}, глубина {args.depth}")
    for variant_key in wanted:
        if variant_key not in variants.VARIANT_KEYS:
            print(f"  {variant_key}: неизвестный вариант, пропускаю")
            continue
        print(f"  {variant_key}: считаю ...", flush=True)
        path, entries = build_book(config, variant_key, args.plies, args.breadth, args.depth)
        size = os.path.getsize(path)
        print(f"  {variant_key}: {os.path.relpath(path, ROOT)} — {entries} записей, {size / 1024:.1f} КБ")

    print("\nГотово.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
