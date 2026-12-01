"""Проверка ВСЕХ вариантов: у каждого свой движок, свои опции, своя нейросеть.

Запуск:
    python tools/test_all_variants.py

Что проверяется для каждого варианта из `challenge.variants`:
  1) движок из `engine.per_variant.<вариант>` существует;
  2) движок поддерживает все опции из конфига (python-chess падает на
     неизвестной опции, поэтому проверяем заранее);
  3) движок умеет нужный вариант (UCI_Variant / UCI_Chess960);
  4) нейросеть (если указана в EvalFile) реально загружена;
  5) движок выдаёт легальный по правилам варианта ход.
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import chess  # noqa: E402

import variants  # noqa: E402
from lib import engine_wrapper  # noqa: E402
from lib.config import load_config  # noqa: E402
from uci import UciEngine  # noqa: E402

MANAGED_OPTIONS = {"uci_variant", "uci_chess960", "multipv", "ponder"}


class FakeGame:
    """Минимальная заглушка lib.model.Game — нужен только variant_name."""

    def __init__(self, variant_name: str) -> None:
        self.variant_name = variant_name


def check_variant(config, variant_key: str) -> list[str]:
    """Проверить один вариант. Возвращает список проблем."""
    problems: list[str] = []
    board = variants.board_for(variant_key)
    settings = engine_wrapper.engine_settings(config, FakeGame(variants.LICHESS_NAMES[variant_key]))

    engine_dir = settings.lookup("dir")
    engine_name = settings.lookup("name")
    engine_path = os.path.join(engine_dir, engine_name)
    uci_options = dict(settings.lookup("uci_options").items()) if settings.lookup("uci_options") else {}

    print(f"\n=== {variant_key} ({variants.LICHESS_NAMES[variant_key]}) ===")
    print(f"  движок: {engine_name}")
    if not os.path.isfile(engine_path):
        problems.append(f"{variant_key}: нет файла движка {engine_path}")
        print(f"  !! НЕТ ФАЙЛА: {engine_path}")
        return problems

    engine = UciEngine(engine_path)
    try:
        # Опции, которыми python-chess управляет сам, в конфиг попадать не должны.
        for option_name in uci_options:
            if option_name.lower() in MANAGED_OPTIONS:
                problems.append(f"{variant_key}: опция {option_name} управляется python-chess, "
                                f"её нельзя задавать в конфиге")

        variant_options = variants.uci_variant_options(board)
        sending: dict[str, object] = {}
        for option_name, option_value in uci_options.items():
            if option_name.lower() in MANAGED_OPTIONS:
                continue
            sending[option_name] = option_value

        engine.send("uci")
        handshake = engine.read_until("uciok")
        for line in handshake:
            if line.startswith("id name"):
                engine.name = line.split(" ", 2)[2]
            elif line.startswith("option name "):
                head, tail = line[len("option name "):].split(" type ", 1)
                engine.options[head] = tail
        print(f"  движок представился: {engine.name}")

        for name, value in sending.items():
            if not engine.supports(name):
                problems.append(f"{variant_key}: движок не знает опцию {name!r} (python-chess выдаст ошибку)")
                print(f"  !! неизвестная опция: {name}")
                continue
            engine.send(f"setoption name {name} value {value}")

        for name, value in variant_options.items():
            if not engine.supports(name):
                problems.append(f"{variant_key}: движок не поддерживает {name} (не сыграет вариант)")
                print(f"  !! не поддерживает {name}")
                continue
            engine.send(f"setoption name {name} value {value}")

        engine.send("isready")
        transcript = engine.read_until("readyok")

        # Команда `eval` заставляет движок напечатать, какая сеть загружена
        # (в свежих сборках Fairy-Stockfish это сообщение только здесь).
        engine.send(f"position fen {board.fen()}")
        engine.send("eval")
        engine.send("isready")
        transcript.extend(engine.read_until("readyok"))

        engine.send(f"position fen {board.fen()}")
        engine.send("go movetime 800")
        answers = engine.read_until("bestmove")
        transcript.extend(answers)

        eval_file = sending.get("EvalFile")
        if eval_file:
            # Fairy-Stockfish ????? "... enabled", Atomic-Stockfish ??????
            # "... (45MiB, (45056, ...))" ? ????????? ?? ????? ?????.
            net_name = os.path.basename(str(eval_file))
            loaded = any("NNUE evaluation using" in line and net_name in line for line in transcript)
            print(f"  нейросеть {os.path.basename(str(eval_file))}: {'загружена' if loaded else 'НЕ загружена'}")
            if not loaded:
                problems.append(f"{variant_key}: нейросеть {eval_file} не загрузилась")

        for line in transcript:
            lowered = line.lower()
            if "unknown option" in lowered or "error" in lowered:
                problems.append(f"{variant_key}: движок ругается: {line}")

        best = next((line for line in answers if line.startswith("bestmove")), "")
        move_uci = best.split(" ")[1] if len(best.split(" ")) > 1 else ""
        if not move_uci or move_uci == "(none)":
            problems.append(f"{variant_key}: движок не дал хода")
            print("  !! нет хода")
        else:
            move = chess.Move.from_uci(move_uci)
            if board.is_legal(move):
                print(f"  ход: {board.san(move)} ({move_uci}) — легален")
            else:
                problems.append(f"{variant_key}: ход {move_uci} нелегален")
                print(f"  !! нелегальный ход {move_uci}")
    finally:
        engine.quit()

    return problems


def check_books_and_tables(config) -> list[str]:
    """Проверить дебютные книги и таблицы эндшпилей."""
    problems: list[str] = []

    polyglot = config.engine.lookup("polyglot")
    if polyglot and polyglot.enabled:
        books = dict(polyglot.lookup("book").items()) if polyglot.lookup("book") else {}
        for variant, paths in books.items():
            for path in (paths if isinstance(paths, list) else [paths]):
                if not os.path.isfile(path):
                    problems.append(f"книга {path} для {variant} не найдена (python tools/make_books.py)")
                    continue
                size = os.path.getsize(path)
                # Запись Polyglot — 16 байт.
                print(f"  книга {os.path.basename(path)} ({variant}): {size // 16} записей, {size / 1024:.1f} КБ")
    else:
        print("  дебютные книги выключены")

    seen_paths: dict[str, int] = {}
    for variant in variants.VARIANT_KEYS:
        settings = engine_wrapper.engine_settings(config, FakeGame(variants.LICHESS_NAMES[variant]))
        options = dict(settings.lookup("uci_options").items()) if settings.lookup("uci_options") else {}
        syzygy_path = options.get("SyzygyPath")
        if not syzygy_path:
            continue
        if syzygy_path not in seen_paths:
            suffixes = (".rtbw", ".rtbz", ".atbw", ".atbz")
            count = len([name for name in os.listdir(syzygy_path) if name.endswith(suffixes)]) \
                if os.path.isdir(syzygy_path) else 0
            seen_paths[syzygy_path] = count
            print(f"  таблицы {syzygy_path}: {count} файлов")
            if count == 0:
                problems.append(f"нет файлов таблиц в {syzygy_path} (python tools/get_endgames.py)")
    return problems


def main() -> int:
    args = [arg for arg in sys.argv[1:] if not arg.startswith("-")]
    config_path = "config.yml"
    only = ""
    for arg in args:
        if arg.endswith((".yml", ".yaml")):
            config_path = arg
        else:
            only = arg
    print(f"Конфиг: {config_path}")
    config = load_config(config_path)
    wanted = list(config.challenge.variants)
    if only:
        wanted = [only]
    per_variant = dict(config.engine.lookup("per_variant").items()) if config.engine.lookup("per_variant") else {}

    print(f"Варианты в challenge.variants: {', '.join(wanted)}")
    missing = [variant for variant in wanted if variant not in per_variant]
    for variant in missing:
        print(f"  (для {variant} нет per_variant — будет взят базовый движок)")

    problems: list[str] = []
    for variant in wanted:
        problems.extend(check_variant(config, variant))

    print()
    print("=== дебютные книги и таблицы эндшпилей ===")
    problems.extend(check_books_and_tables(config))

    print()
    if problems:
        print("ПРОБЛЕМЫ:")
        for problem in problems:
            print(f"  - {problem}")
        return 1

    print("Все варианты готовы: движки, опции, сети, книги и таблицы на месте.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
