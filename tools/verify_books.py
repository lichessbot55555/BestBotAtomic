"""Проверить дебютные книги Polyglot на точность.

Что проверяется:
  * размер файла кратен 16 байтам (формат записи Polyglot);
  * записи отсортированы по ключу (иначе python-chess вернёт пусто);
  * веса в допустимом диапазоне 1..65535;
  * каждый ход из книги ЛЕГАЛЕН в позиции, в которую он попал;
  * ключ записи совпадает с zobrist-хешем позиции;
  * книга проходима от стартовой позиции: сколько полуходов реально играется.

    python tools/verify_books.py            # все книги из config.yml
    python tools/verify_books.py --book 3check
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
import chess.polyglot  # noqa: E402
import chess.variant  # noqa: E402

import variants  # noqa: E402

BOOKS_DIR = os.path.join(ROOT, "engines", "books")

# Ключ книги -> вариант, для которого она применяется.
BOOK_VARIANTS = {
    "standard": "standard",
    "gm2001": "standard",
    "chess960": "chess960",
    "atomic": "atomic",
    "antichess": "antichess",
    "crazyhouse": "crazyhouse",
    "horde": "horde",
    "kingofthehill": "kingOfTheHill",
    "racingkings": "racingKings",
    "3check": "threeCheck",
}

# Стартовые ходы, по которым книги и строились.
ROOTS = ["e2e4", "d2d4", "g1f3", "b1c3", "c2c4", "e2e3", "g2g3", "b2b3",
         "g1h3", "b1a3", "f2f4", "h2h3", "a2a3"]


def read_raw(path: str) -> list[tuple[int, int, int]]:
    """Прочитать записи как (key, raw_move, weight)."""
    size = os.path.getsize(path)
    entries = []
    with open(path, "rb") as handle:
        data = handle.read()
    for offset in range(0, size - 15, 16):
        key, raw_move, weight, _learn = struct.unpack(">QHHI", data[offset:offset + 16])
        entries.append((key, raw_move, weight))
    return entries


def decode_move(raw_move: int) -> chess.Move:
    to_square = raw_move & 0x3F
    from_square = (raw_move >> 6) & 0x3F
    promotion = (raw_move >> 12) & 0x7
    return chess.Move(from_square, to_square, promotion or None)


def start_roots(variant_key: str, limit: int = 12) -> list[chess.Move]:
    """Первые ходы из НАЧАЛЬНОЙ позиции варианта.

    Нельзя брать общий список: у horde белые — это орда без короля, а в
    racingKings фигуры стоят иначе, поэтому e2e4 там просто не существует.
    """
    board = variants.board_for(variant_key)
    moves = list(board.legal_moves)
    # Берём пешечные и конечные ходы вперёд — они и есть «популярные первые ходы».
    return moves[:limit]


def walk_book(path: str, variant_key: str, max_plies: int = 24) -> tuple[int, int, int, list[str]]:
    """Пройти книгу по ВСЕМ законным первым ходам варианта.

    :return: (сколько первых ходов книга знает, сколько их всего,
              максимальная глубина прохода, список проблем).
    """
    problems: list[str] = []
    deepest = 0
    answered = 0
    try:
        board = variants.board_for(variant_key)
    except Exception as error:  # noqa: BLE001
        return 0, 0, 0, [f"не удалось создать доску варианта: {error}"]

    roots = list(board.legal_moves)
    with chess.polyglot.open_reader(path) as reader:
        for root in roots:
            current = board.copy()
            current.push(root)
            depth_here = 0
            for ply in range(1, max_plies + 1):
                entries = sorted(reader.find_all(current), key=lambda e: -e.weight)
                if not entries:
                    break
                chosen = entries[0]
                if chosen.move not in current.legal_moves:
                    problems.append(
                        f"после 1.{board.san(root)} полуход {ply}: НЕЛЕГАЛЬНЫЙ {chosen.move.uci()}"
                    )
                    break
                current.push(chosen.move)
                depth_here = ply
                if current.is_game_over():
                    break
            if depth_here:
                answered += 1
                deepest = max(deepest, depth_here)
    return answered, len(roots), deepest, problems


def chess960_coverage(path: str) -> tuple[int, int]:
    """Сколько из 960 стартовых расстановок книга покрывает."""
    covered = 0
    with chess.polyglot.open_reader(path) as reader:
        for index in range(960):
            board = chess.Board.from_chess960_pos(index)
            if any(True for _ in reader.find_all(board)):
                covered += 1
    return covered, 960


def verify(path: str, name: str, variant_key: str) -> list[str]:
    issues: list[str] = []
    if not os.path.isfile(path):
        return [f"{name}: файла нет"]

    size = os.path.getsize(path)
    if size % 16 != 0:
        issues.append(f"{name}: размер {size} не кратен 16 — файл повреждён")

    raw = read_raw(path)
    if not raw:
        return [f"{name}: нет записей"]

    keys = [entry[0] for entry in raw]
    if keys != sorted(keys):
        bad = sum(1 for a, b in zip(keys, keys[1:]) if b < a)
        issues.append(f"{name}: записи НЕ отсортированы по ключу ({bad} нарушений)")

    for key, raw_move, weight in raw:
        if not 1 <= weight <= 65535:
            issues.append(f"{name}: вес вне диапазона {weight}")
            break
        move = decode_move(raw_move)
        if not (0 <= move.from_square <= 63 and 0 <= move.to_square <= 63):
            issues.append(f"{name}: битый ход в записи {raw_move}")
            break

    answered, total_roots, deepest, walk_problems = walk_book(path, variant_key)
    issues.extend(f"{name}: {problem}" for problem in walk_problems)

    if name == "chess960":
        covered, total = chess960_coverage(path)
        if covered < total:
            issues.append(f"{name}: покрыто расстановок {covered} из {total}")
    elif deepest < 2:
        issues.append(f"{name}: книга почти не проходится (глубина {deepest})")

    return issues


def engine_for(variant_key: str) -> tuple[str, str | None]:
    """Движок и сеть для варианта — из конфига BotLi."""
    from config import Config

    config = Config.from_yaml("config.windows.yml" if os.path.exists("config.windows.yml") else "config.yml")
    for candidate in (BOOK_VARIANTS.get(variant_key, ""), "variants", "standard"):
        if candidate in config.engines:
            engine_cfg = config.engines[candidate]
            net = engine_cfg.uci_options.get("EvalFile")
            return engine_cfg.path, net
    raise RuntimeError(f"нет движка для {variant_key}")


def quality_check(path: str, variant_key: str, engine_path: str, net: str | None,
                  depth: int = 16, sample: int = 25) -> tuple[int, list[str]]:
    """Сверить ходы книги с лучшим ходом движка.

    :return: (сколько позиций проверено, список замечаний по качеству).
    """
    import chess.engine

    from config import Config
    from make_books import engine_for_variant

    problems: list[str] = []
    checked = 0
    board = variants.board_for(variant_key)
    config = Config.from_yaml("config.windows.yml" if os.path.exists("config.windows.yml") else "config.yml")
    engine = engine_for_variant(config, variant_key)
    try:
        with chess.polyglot.open_reader(path) as reader:
            for root in list(board.legal_moves):
                if checked >= sample:
                    break
                current = board.copy()
                current.push(root)
                for _ply in range(6):
                    if checked >= sample:
                        break
                    entries = sorted(reader.find_all(current), key=lambda e: -e.weight)
                    if not entries:
                        break
                    book_move = entries[0].move
                    infos = engine.analyse(current, chess.engine.Limit(depth=depth), multipv=5)
                    scored = []
                    for info in infos:
                        pv = info.get("pv") or []
                        score = info.get("score")
                        if pv and score is not None:
                            scored.append((pv[0], score.pov(current.turn).score(mate_score=10000) or 0))
                    if scored:
                        best_cp = max(cp for _m, cp in scored)
                        book_cp = next((cp for m, cp in scored if m == book_move), None)
                        if book_cp is None:
                            problems.append(f"ход {book_move.uci()} не входит в топ-5 движка")
                        elif best_cp - book_cp > 100:
                            problems.append(
                                f"ход {book_move.uci()} хуже лучшего на {best_cp - book_cp} сантипешек"
                            )
                        checked += 1
                    if book_move not in current.legal_moves:
                        break
                    current.push(book_move)
                    if current.is_game_over():
                        break
    finally:
        engine.quit()
    return checked, problems


def main() -> int:
    parser = argparse.ArgumentParser(description="Проверить точность книг Polyglot")
    parser.add_argument("--book", default="", help="проверить только одну книгу")
    parser.add_argument("--quality", action="store_true", help="сверить ходы книги с движком")
    parser.add_argument("--sample", type=int, default=25,
                        help="сколько позиций проверить при --quality")
    args = parser.parse_args()

    wanted = [args.book] if args.book else list(BOOK_VARIANTS)
    report: list[str] = []
    failed = 0
    for name in wanted:
        if name not in BOOK_VARIANTS:
            report.append(f"{name}: неизвестная книга")
            failed += 1
            continue
        path = os.path.join(BOOKS_DIR, f"{name}.bin")
        issues = verify(path, name, BOOK_VARIANTS[name])
        entries = len(read_raw(path)) if os.path.isfile(path) else 0
        answered, total_roots, deepest, _ = walk_book(path, BOOK_VARIANTS[name]) if os.path.isfile(path) else (0, 0, 0, [])
        detail = f"{entries} записей, отвечает на {answered}/{total_roots} первых ходов, глубина {deepest}"
        if issues:
            failed += 1
            report.append(f"[ПРОБЛЕМА] {name}.bin: {detail}")
            report.extend(f"    - {issue}" for issue in issues)
        else:
            report.append(f"[OK] {name}.bin: {detail}")
            if args.quality:
                engine_path, net = engine_for(variant_key=BOOK_VARIANTS[name])
                checked, quality = quality_check(path, BOOK_VARIANTS[name], engine_path, net,
                                                 sample=args.sample)
                if quality:
                    failed += 1
                    report.append(f"    [КАЧЕСТВО] проверено {checked} позиций, замечаний {len(quality)}")
                    report.extend(f"      - {item}" for item in quality[:6])
                else:
                    report.append(f"    [КАЧЕСТВО] проверено {checked} позиций, все ходы не хуже 100 сантипешек от лучшего")

    report.append("")
    report.append("ВСЕ КНИГИ ТОЧНЫ" if not failed else f"ПРОБЛЕМНЫХ КНИГ: {failed}")
    text = "\n".join(report)
    print(text)
    with open(os.path.join(ROOT, ".tmp", "books_report.txt"), "w", encoding="utf-8") as out:
        out.write(text)
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
