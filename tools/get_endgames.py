"""Скачать таблицы эндшпилей Syzygy с сервера lichess.

    python tools/get_endgames.py                 # standard + atomic, WDL и DTZ (3-4-5)
    python tools/get_endgames.py --sets atomic   # только atomic
    python tools/get_endgames.py --wdl-only      # без DTZ (в 2-3 раза меньше места)
    python tools/get_endgames.py --max-pieces 4  # только 3-4 фигуры (совсем мало места)

Куда кладём:
    engines/syzygy/standard/*.rtbw|*.rtbz   — обычные шахматы (Stockfish 19)
    engines/syzygy/atomic/*.atbw|*.atbz     — атомные (Atomic-Stockfish)

Источник: https://tablebase.lichess.ovh/tables/ (открытые таблицы lichess).
Скрипт докачивает только отсутствующее, так что его можно прерывать.
"""
from __future__ import annotations

import argparse
import os
import re
import sys
import urllib.request

BASE = "https://tablebase.lichess.ovh/tables"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SYZYGY = os.path.join(ROOT, "engines", "syzygy")

SETS = {
    "standard": {
        "wdl": (f"{BASE}/standard/3-4-5-wdl/", ".rtbw", "standard"),
        "dtz": (f"{BASE}/standard/3-4-5-dtz/", ".rtbz", "standard"),
    },
    "atomic": {
        "wdl": (f"{BASE}/atomic/3-4-5/", ".atbw", "atomic"),
        "dtz": (f"{BASE}/atomic/3-4-5/", ".atbz", "atomic"),
    },
}


def list_files(url: str, suffix: str, max_pieces: int) -> list[str]:
    """Список файлов таблиц в каталоге (с фильтром по числу фигур)."""
    request = urllib.request.Request(url, headers={"User-Agent": "BestBotAtomic"})
    html = urllib.request.urlopen(request, timeout=60).read().decode("utf-8", "replace")
    names = [name for name in re.findall(r'href="([^"]+)"', html) if name.endswith(suffix)]
    # Имя вида KQvKR.rtbw: число фигур = буквы до 'v' + буквы после.
    filtered = []
    for name in names:
        stem = name.split(".")[0]
        if "v" not in stem:
            continue
        left, right = stem.split("v", 1)
        if len(left) + len(right) <= max_pieces:
            filtered.append(name)
    return sorted(filtered)


def download(url: str, destination: str) -> None:
    """Скачать файл (с докачкой, если остался .part)."""
    partial = destination + ".part"
    start = os.path.getsize(partial) if os.path.isfile(partial) else 0
    headers = {"User-Agent": "BestBotAtomic"}
    if start:
        headers["Range"] = f"bytes={start}-"
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=180) as response:
        mode = "ab" if start and response.status == 206 else "wb"
        if mode == "wb":
            start = 0
        with open(partial, mode) as handle:
            while chunk := response.read(1 << 20):
                handle.write(chunk)
    os.replace(partial, destination)


def main() -> int:
    parser = argparse.ArgumentParser(description="Скачать таблицы Syzygy (standard/atomic)")
    parser.add_argument("--sets", default="standard,atomic")
    parser.add_argument("--max-pieces", type=int, default=5, choices=[3, 4, 5])
    parser.add_argument("--wdl-only", action="store_true")
    parser.add_argument("--dry-run", action="store_true", help="только показать, что будет скачано")
    args = parser.parse_args()

    wanted = [name.strip() for name in args.sets.split(",") if name.strip()]
    unknown = [name for name in wanted if name not in SETS]
    if unknown:
        print(f"Неизвестные наборы: {', '.join(unknown)}. Доступны: {', '.join(SETS)}")
        return 1

    kinds = ["wdl"] if args.wdl_only else ["wdl", "dtz"]
    plan: list[tuple[str, str]] = []
    for set_name in wanted:
        for kind in kinds:
            url, suffix, folder = SETS[set_name][kind]
            names = list_files(url, suffix, args.max_pieces)
            target_dir = os.path.join(SYZYGY, folder)
            for name in names:
                destination = os.path.join(target_dir, name)
                if os.path.isfile(destination) and os.path.getsize(destination) > 0:
                    continue
                plan.append((url + name, destination))

    if not plan:
        print("Все таблицы уже на месте.")
        return 0

    print(f"Файлов к скачиванию: {len(plan)}")
    if args.dry_run:
        for url, destination in plan[:10]:
            print(f"  {os.path.relpath(destination, ROOT)}")
        if len(plan) > 10:
            print(f"  ... и ещё {len(plan) - 10}")
        return 0

    failures = 0
    for index, (url, destination) in enumerate(plan, start=1):
        os.makedirs(os.path.dirname(destination), exist_ok=True)
        name = os.path.basename(destination)
        try:
            download(url, destination)
            size = os.path.getsize(destination) / 2**20
            print(f"  [{index}/{len(plan)}] {name} — {size:.1f} МБ", flush=True)
        except Exception as error:  # noqa: BLE001
            failures += 1
            print(f"  [{index}/{len(plan)}] {name} — ОШИБКА: {error}", flush=True)

    print()
    if failures:
        print(f"Не удалось скачать {failures} файл(ов). Запустите скрипт ещё раз — он докачает.")
        return 1
    print(f"Готово. Таблицы лежат в {os.path.relpath(SYZYGY, ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
