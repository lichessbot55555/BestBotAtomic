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
from config import Config  # noqa: E402

BOOKS_DIR = os.path.join(ROOT, "engines", "books")

# ?????????? ?????? ???? ?????: ?? ??? ?????? ?????, ????? ??? ???????? ??
# ????? ????? ?????????, ? ?? ?????? ?? ?? ?????, ??? ???????? ?????????.
COMMON_ROOTS = ["e2e4", "d2d4", "g1f3", "b1c3", "c2c4", "e2e3", "g2g3", "b2b3",
                "g1h3", "b1a3", "f2f4", "h2h3"]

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


def _has_pockets(position: chess.Board) -> bool:
    """Есть ли в позиции фигуры в карманах (crazyhouse)."""
    pockets = getattr(position, "pockets", None)
    return bool(pockets) and any(len(pocket) > 0 for pocket in pockets)


def raw_move_bits(move: chess.Move) -> int:
    """Упаковать ход в 16 бит формата Polyglot.

    Сброс фигуры (drop) в Polyglot-книге python-chess кодируется иначе, чем
    обычный ход; такие записи ломают чтение книги (и ключ не учитывает
    карманы), поэтому для crazyhouse в книгу пишем только позиции без
    карманов и обычные ходы.
    """
    if move.drop is not None:
        raise ValueError("drop moves are not written to the opening book")
    bits = ((move.from_square & 0x3F) << 6) | (move.to_square & 0x3F)
    bits |= ((move.promotion or 0) & 0x7) << 12
    return bits


class _Score:
    def __init__(self, cp: int) -> None:
        self.cp = cp

    def pov(self, _colour: chess.Color) -> "_Score":
        return self

    def score(self, mate_score: int = 10000) -> int:
        return max(-mate_score, min(mate_score, self.cp))


class _Info(dict):
    pass


class _SyncEngine:
    """Синхронная обёртка над tools/uci.py для генерации книг.

    Штатный chess.engine.SimpleEngine использует asyncio и именованные каналы
    на Windows, что не работает в песочнице; обычные pipe из UciEngine — работают.
    """

    def __init__(self, path: str, options: dict[str, object]) -> None:
        from uci import UciEngine

        self.uci = UciEngine(path)
        self.uci.initialize(options)

    def analyse(self, position: chess.Board, limit: chess.engine.Limit,
                multipv: int = 1) -> list[_Info]:
        self.uci.send(f"setoption name MultiPV value {multipv}")
        self.uci.send("isready")
        self.uci.read_until("readyok")
        self.uci.send(f"position fen {position.fen()}")
        parts = ["go"]
        if limit.depth is not None:
            parts += ["depth", str(max(1, int(limit.depth)))]
        if limit.time is not None:
            parts += ["movetime", str(max(1, round(limit.time * 1000)))]
        self.uci.send(" ".join(parts))
        lines = self.uci.read_until("bestmove", timeout=180)
        answers: dict[int, _Info] = {}
        for line in lines:
            if not line.startswith("info"):
                continue
            tokens = line.split()
            index = 1
            if "multipv" in tokens:
                try:
                    index = int(tokens[tokens.index("multipv") + 1])
                except (ValueError, IndexError):
                    pass
            score = None
            if "score" in tokens:
                try:
                    kind = tokens[tokens.index("score") + 1]
                    value = int(tokens[tokens.index("score") + 2])
                    if kind == "cp":
                        score = _Score(value)
                    elif kind == "mate":
                        score = _Score(10000 if value > 0 else -10000)
                except (ValueError, IndexError):
                    pass
            pv: list[chess.Move] = []
            if "pv" in tokens:
                for uci_move in tokens[tokens.index("pv") + 1:]:
                    try:
                        pv.append(chess.Move.from_uci(uci_move))
                    except ValueError:
                        break
            if score is not None and pv:
                info = _Info()
                info["pv"] = pv
                info["score"] = score
                answers[index] = info
        return [answers[i] for i in sorted(answers)]

    def quit(self) -> None:
        self.uci.quit()


def write_polyglot_book(path: str, entries: dict[tuple[int, int], int]) -> None:
    """Записать книгу. Polyglot требует, чтобы записи шли по возрастанию ключа."""
    with open(path, "wb") as handle:
        for (key, raw_move), weight in sorted(entries.items()):
            handle.write(struct.pack(">QHHI", key, raw_move, max(1, min(65535, weight)), 0))


def engine_for_variant(config, variant_key: str):
    """Создать движок под вариант так же, как это делает бот (конфиг BotLi)."""
    # Ключи движков в BotLi совпадают с именами книг: atomic, kingofthehill, 3check…
    engine_cfg = None
    for candidate in (BOOK_KEYS[variant_key], "variants", "standard"):
        if candidate in config.engines:
            engine_cfg = config.engines[candidate]
            break
    if engine_cfg is None:
        raise RuntimeError(f"В конфиге нет движка для варианта {variant_key}")

    options = dict(engine_cfg.uci_options)
    options.pop("UCI_Variant", None)
    options.pop("UCI_Chess960", None)
    board = variants.board_for(variant_key)
    options.update(variants.uci_variant_options(board))
    options["Threads"] = 4
    options["Hash"] = 512
    eval_file = options.get("EvalFile")
    if isinstance(eval_file, str) and not os.path.isabs(eval_file):
        candidate = os.path.join(os.path.dirname(engine_cfg.path), eval_file)
        if os.path.isfile(candidate):
            options["EvalFile"] = os.path.abspath(candidate)
    return _SyncEngine(os.path.abspath(engine_cfg.path), options)


def build_book(config, variant_key: str, plies: int, breadth: int, depth: int,
               roots: list[str] | None = None, time_limit: float = 2.0) -> tuple[str, int]:
    """Сгенерировать книгу для варианта. Возвращает (путь, число записей).

    :param roots: если задано, книга строится не по одной линии, а по нескольким
        стартовым ходам белых (например e2e4, d2d4, g1f3) — иначе книга покрывает
        только ту линию, которую разыграл генератор, и в реальных партиях почти
        не используется.
    """
    book_key = BOOK_KEYS[variant_key]
    os.makedirs(BOOKS_DIR, exist_ok=True)
    path = os.path.join(BOOKS_DIR, f"{book_key}.bin")

    base = variants.board_for(variant_key)
    engine = engine_for_variant(config, variant_key)
    collected: dict[tuple[int, int], int] = {}

    starts: list[chess.Board] = [base.copy()]
    if roots:
        starts = []
        for uci in roots:
            try:
                move = chess.Move.from_uci(uci)
            except ValueError:
                continue
            if move not in base.legal_moves:
                continue
            child = base.copy()
            child.push(move)
            starts.append(child)
        if not starts:
            starts = [base.copy()]

    try:
        frontier = [position.copy() for position in starts]
        for _ply in range(plies):
            next_frontier = []
            for position in frontier:
                if position.is_game_over():
                    continue
                if _has_pockets(position):
                    # Polyglot-ключ не учитывает карманы crazyhouse, а drop-ходы
                    # нельзя надёжно закодировать; такие позиции пропускаем.
                    continue
                limit = chess.engine.Limit(depth=depth, time=time_limit)
                info_list = engine.analyse(position, limit, multipv=breadth)
                key = chess.polyglot.zobrist_hash(position)

                # Оценки берём ОТ ЛИЦА ТОГО, КТО ХОДИТ. Раньше считалось от белых,
                # из-за чего у чёрных сильные ходы получали меньший вес, и книга
                # подсовывала чёрными плохие ответы.
                scored: list[tuple[chess.Move, int]] = []
                for info in info_list:
                    pv = info.get("pv") or []
                    if not pv:
                        continue
                    move = pv[0]
                    if move not in position.legal_moves or move.drop is not None:
                        continue
                    score = info.get("score")
                    mover_cp = score.pov(position.turn).score(mate_score=10000) if score is not None else 0
                    scored.append((move, mover_cp or 0))
                if not scored:
                    continue
                best_cp = max(cp for _move, cp in scored)
                for move, cp in scored:
                    # Вес относительно лучшего хода: отставание на 200 сантов
                    # уменьшает вес вдвое, на 400 — вчетверо и так далее.
                    weight = max(1, min(65535, int(round(1000 * 2 ** ((cp - best_cp) / 200)))))
                    entry_key = (key, raw_move_bits(move))
                    collected[entry_key] = max(collected.get(entry_key, 0), weight)
                    child = position.copy()
                    child.push(move)
                    if not child.is_game_over() and not _has_pockets(child):
                        next_frontier.append(child)
            # Убираем дубли позиций, чтобы не раздувать книгу.
            unique: dict[int, chess.Board] = {}
            for position in next_frontier:
                unique[chess.polyglot.zobrist_hash(position)] = position
            frontier = list(unique.values())
            print(f"    {variant_key}: полуход {_ply + 1}/{plies}, "
                  f"позиций {len(frontier)}, записей {len(collected)}", flush=True)
            if not frontier:
                break
    finally:
        engine.quit()

    write_polyglot_book(path, collected)
    return path, len(collected)


def build_chess960_book(config, depth: int, breadth: int, per_position_plies: int) -> tuple[str, int]:
    """
    Книга для Chess960.

    Готовых публичных 960-книг нет (расстановок 960, и позиции между ними не
    пересекаются), поэтому собираем сами: берём все 960 стартовых расстановок,
    для каждой просим движок лучший ход и разыгрываем первые ходы. Для 960 этого
    достаточно: дальше движок всё равно сильнее любой книги.
    """
    os.makedirs(BOOKS_DIR, exist_ok=True)
    path = os.path.join(BOOKS_DIR, "chess960.bin")

    engine = engine_for_variant(config, "chess960")
    collected: dict[tuple[int, int], int] = {}
    try:
        for index in range(960):
            root = chess.Board.from_chess960_pos(index)
            frontier = [root]
            for _ply in range(per_position_plies):
                next_frontier = []
                for position in frontier:
                    if position.is_game_over():
                        continue
                    infos = engine.analyse(position, chess.engine.Limit(depth=depth), multipv=breadth)
                    key = chess.polyglot.zobrist_hash(position)
                    scored = []
                    for info in infos:
                        pv = info.get("pv") or []
                        if not pv or pv[0] not in position.legal_moves:
                            continue
                        score = info.get("score")
                        cp = score.pov(position.turn).score(mate_score=10000) if score is not None else 0
                        scored.append((pv[0], cp or 0))
                    if not scored:
                        continue
                    best_cp = max(cp for _m, cp in scored)
                    for move, cp in scored:
                        weight = max(1, min(65535, int(round(1000 * 2 ** ((cp - best_cp) / 200)))))
                        entry_key = (key, raw_move_bits(move))
                        collected[entry_key] = max(collected.get(entry_key, 0), weight)
                        child = position.copy()
                        child.push(move)
                        if not child.is_game_over():
                            next_frontier.append(child)
                unique: dict[int, chess.Board] = {}
                for position in next_frontier:
                    unique[chess.polyglot.zobrist_hash(position)] = position
                frontier = list(unique.values())
                if not frontier:
                    break
            if index % 100 == 0:
                print(f"    расстановка {index}/960, записей {len(collected)}", flush=True)
    finally:
        engine.quit()

    write_polyglot_book(path, collected)
    return path, len(collected)


def main() -> int:
    parser = argparse.ArgumentParser(description="Сгенерировать дебютные книги Polyglot")
    parser.add_argument("--variants", default="", help="список через запятую (по умолчанию все из config.yml)")
    parser.add_argument("--plies", type=int, default=8, help="глубина книги в полуходах")
    parser.add_argument("--breadth", type=int, default=2, help="сколько ходов писать из позиции")
    parser.add_argument("--depth", type=int, default=18, help="глубина поиска движка при генерации")
    parser.add_argument("--time", type=float, default=2.0,
                        help="лимит времени на позицию при генерации, сек")
    args = parser.parse_args()

    config = Config.from_yaml("config.windows.yml" if os.path.exists("config.windows.yml") else "config.yml")
    wanted = [name.strip() for name in args.variants.split(",") if name.strip()] or list(BOOK_KEYS)

    print(f"Варианты: {', '.join(wanted)} | полуходов {args.plies}, ширина {args.breadth}, глубина {args.depth}")
    for variant_key in wanted:
        if variant_key not in variants.VARIANT_KEYS:
            print(f"  {variant_key}: неизвестный вариант, пропускаю")
            continue
        print(f"  {variant_key}: считаю ...", flush=True)
        if variant_key == "chess960":
            # 960 требует обхода всех расстановок: 2 полухода на каждую.
            path, entries = build_chess960_book(config, args.depth, args.breadth, 2)
        else:
            path, entries = build_book(config, variant_key, args.plies, args.breadth, args.depth,
                                       roots=COMMON_ROOTS, time_limit=args.time)
        size = os.path.getsize(path)
        print(f"  {variant_key}: {os.path.relpath(path, ROOT)} — {entries} записей, {size / 1024:.1f} КБ")

    print("\nГотово.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
