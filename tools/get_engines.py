"""Скачать все движки и нейросети, которые использует бот.

Запуск из папки бота:
    python tools/get_engines.py             # скачать отсутствующее
    python tools/get_engines.py --force     # перекачать всё
    python tools/get_engines.py atomic      # только один движок/сеть по ключу

Состав:
  * fairy-stockfish-largeboard-dev-bmi2.exe — Fairy-Stockfish 16 (dev, bmi2):
    играет antichess, crazyhouse, horde, kingOfTheHill, racingKings, threeCheck.
  * atomic-stockfish-windows-x86-64-bmi2.exe — Atomic-Stockfish (atomic только),
    со встроенной atomic-нейросетью.
  * stockfish-windows-x86-64-universal.exe — официальный Stockfish 19
    (standard, fromPosition, chess960).
  * атомные и вариантные NNUE-сети Fairy-Stockfish (.nnue).

Только стандартная библиотека: pip не нужен.
"""
from __future__ import annotations

import os
import platform
import stat
import sys
import tarfile
import urllib.request
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENGINES = os.path.join(ROOT, "engines")
WINDOWS = platform.system() == "Windows"
MIN_ENGINE_SIZE = 500_000
MIN_NET_SIZE = 500_000

FSF_NIGHTLY = ("https://nightly.link/fairy-stockfish/Fairy-Stockfish/workflows/release/master/"
               "fairy-stockfish-windows-x86-64-bmi2.zip")
ASF_ROLLING = ("https://github.com/Belzedar94/Atomic-Stockfish/releases/download/rolling-main/"
               "atomic-stockfish-windows-x86-64-bmi2.exe")
ASF_ROLLING_LINUX = ("https://github.com/Belzedar94/Atomic-Stockfish/releases/download/rolling-main/"
                     "atomic-stockfish-linux-x86-64-bmi2")
SF_ZIP = ("https://github.com/official-stockfish/Stockfish/releases/download/sf_19/"
          "stockfish-windows-x86-64-universal.zip")
SF_ZIP_MEMBER = "stockfish/stockfish-windows-x86-64-universal.exe"

# Horde-Stockfish: специализированный движок для horde со встроенной нейросетью.
HORDE_ZIP = ("https://github.com/Belzedar94/Horde-Stockfish/releases/download/v1.0.0/"
             "Horde-Stockfish-1.0.0-windows-x86-64-bmi2.zip")

# Сети Fairy-Stockfish (официальный список: https://fairy-stockfish.github.io/nnue/)
NETS = {
    "atomic-net": ("atomic-2cf13ff256cc.nnue", "1bC7T3iDft8Kbuxlu3Vm2fERxk7cOSoDy"),
    "antichess": ("antichess-dd3cbe53cd4e.nnue", "1a6j61utWpCTADQ8k6BBqYMcKjJ5ESdbl"),
    "crazyhouse": ("crazyhouse-8ebf84784ad2.nnue", "1nieguR4yCb0BlME-AUhcrFYkmyIOGvqs"),
    "horde": ("horde-28173ddccabe.nnue", "16BQztGqFIS1n_dYtmdfFVE2EexF-KagX"),
    "kingofthehill": ("kingofthehill-978b86d0e6a4.nnue", "1x25r_1PgB5XqttkfR494M4rseiIm0BAV"),
    "racingkings": ("racingkings-636b95f085e3.nnue", "1Tiq8FqSu7eiekE2iaWQzSdJPg-mhvLzJ"),
    "3check": ("3check-cb5f517c228b.nnue", "1z5oUQbqiE0ZIoQ8Z64y2lF91Rz1rUoWP"),
}


def download(url: str, destination: str) -> int:
    """Скачать url в destination. Возвращает размер файла."""
    request = urllib.request.Request(url, headers={"User-Agent": "BestBotAtomic-setup"})
    partial = destination + ".part"
    with urllib.request.urlopen(request, timeout=600) as response, open(partial, "wb") as handle:
        total = int(response.headers.get("Content-Length") or 0)
        done = 0
        while chunk := response.read(1 << 18):
            handle.write(chunk)
            done += len(chunk)
            if total:
                print(f"\r    {done / 1e6:7.1f} / {total / 1e6:.1f} МБ", end="", flush=True)
            else:
                print(f"\r    {done / 1e6:7.1f} МБ", end="", flush=True)
        print()
    os.replace(partial, destination)
    return os.path.getsize(destination)


def is_present(path: str, min_size: int) -> bool:
    return os.path.isfile(path) and os.path.getsize(path) >= min_size


def make_executable(path: str) -> None:
    if not WINDOWS:
        mode = os.stat(path).st_mode
        os.chmod(path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def fetch_nightly_zip(url: str, destination: str, prefer: str) -> int:
    """Скачать zip с несколькими сборками и распаковать нужную (содержащую prefer)."""
    archive = destination + ".zip"
    download(url, archive)
    with zipfile.ZipFile(archive) as z:
        members = [m for m in z.namelist()
                   if prefer in m and m.lower().endswith((".exe", "bmi2", "largeboards", "modern"))]
        if not members:
            members = [m for m in z.namelist() if m.lower().endswith(".exe")]
        if not members:
            raise RuntimeError(f"в архиве {archive} нет подходящих бинарников")
        with z.open(members[0]) as src, open(destination, "wb") as dst:
            dst.write(src.read())
        print(f"    распакован {members[0]}")
    os.remove(archive)
    return os.path.getsize(destination)


def fetch_stockfish_zip(destination: str) -> int:
    archive = destination + ".zip"
    download(SF_ZIP, archive)
    with zipfile.ZipFile(archive) as z:
        with z.open(SF_ZIP_MEMBER) as src, open(destination, "wb") as dst:
            dst.write(src.read())
    os.remove(archive)
    return os.path.getsize(destination)


def fetch_from_tar(url: str, destination: str, prefer: str) -> int:
    """Скачать tar/tar.xz и вытащить бинарник, в имени которого есть prefer."""
    suffix = ".tar.xz" if url.endswith(".tar.xz") else ".tar"
    archive = destination + suffix
    download(url, archive)
    with tarfile.open(archive, "r:*") as tar:
        candidates = [m for m in tar.getmembers()
                      if m.isfile()
                      and not m.name.endswith((".md", ".txt", ".json", ".nnue", ".cff", ".yml", ".sh"))
                      and os.path.basename(m.name).startswith(prefer)]
        # ???????????? ??????? ????????: universal/avx2/bmi2, ? ?? ?????????.
        preferred = [m for m in candidates
                     if any(tag in os.path.basename(m.name) for tag in ("universal", "bmi2", "avx2"))]
        members = preferred or candidates
        if not members:
            raise RuntimeError(f"в архиве {archive} не найден бинарник {prefer}")
        source = tar.extractfile(members[0])
        if source is None:
            raise RuntimeError(f"не удалось прочитать {members[0].name}")
        with open(destination, "wb") as dst:
            dst.write(source.read())
        print(f"    распакован {members[0].name}")
    os.remove(archive)
    return os.path.getsize(destination)


ATOMIC_NET_URL = ("https://github.com/Belzedar94/Atomic-Stockfish/releases/download/"
                  "net-ft3b-1p2B/atomic-ft3b-1p2B.nnue")


def build_plan() -> dict[str, tuple[str, callable]]:
    """Ключ -> (имя файла, функция загрузки)."""
    plan: dict[str, tuple[str, callable]] = {}
    if WINDOWS:
        plan["fairy-stockfish"] = ("fairy-stockfish-largeboard-dev-bmi2.exe",
                                   lambda dst: fetch_nightly_zip(FSF_NIGHTLY, dst, "largeboards"))
        plan["atomic-stockfish"] = ("atomic-stockfish-windows-x86-64-bmi2.exe",
                                    lambda dst: download(ASF_ROLLING, dst))
        plan["stockfish"] = ("stockfish-windows-x86-64-universal.exe", fetch_stockfish_zip)
        plan["horde-stockfish"] = ("horde-stockfish.exe",
                                   lambda dst: fetch_nightly_zip(HORDE_ZIP, dst, "horde-stockfish"))
    else:
        plan["fairy-stockfish"] = ("fairy-stockfish-largeboard-dev-bmi2",
                                   lambda dst: fetch_nightly_zip(FSF_NIGHTLY.replace("windows", "linux"),
                                                                 dst, "largeboards"))
        plan["atomic-stockfish"] = ("atomic-stockfish-linux-x86-64-bmi2",
                                    lambda dst: download(ASF_ROLLING_LINUX, dst))
        plan["stockfish"] = ("stockfish", lambda dst: fetch_from_tar(
            "https://github.com/official-stockfish/Stockfish/releases/download/sf_19/"
            "stockfish-linux-x86-64-universal.tar.gz", dst, "stockfish"))
        plan["horde-stockfish"] = ("horde-stockfish", lambda dst: fetch_from_tar(
            "https://github.com/Belzedar94/Horde-Stockfish/releases/download/v1.0.0/"
            "Horde-Stockfish-1.0.0-linux-x86-64-bmi2.tar.xz", dst, "horde-stockfish"))
    # ???? ??? Atomic-Stockfish: ??????? ?? 1.2 ???? ???????, ???? ??? +70 ???
    # ?????? ?????????? ft5-0p8B (40 ??????, 0.60 ?????? 0.40).
    plan["atomic-net-asf"] = ("atomic-ft3b-1p2B.nnue",
                              lambda dst: download(ATOMIC_NET_URL, dst))
    for key, (name, net_id) in NETS.items():
        plan[key] = (name, lambda dst, net_id=net_id: download(
            f"https://drive.google.com/u/0/uc?id={net_id}&export=download", dst))
    return plan


def main() -> int:
    force = "--force" in sys.argv
    only = [arg for arg in sys.argv[1:] if not arg.startswith("-")]
    plan = build_plan()
    os.makedirs(ENGINES, exist_ok=True)

    unknown = [key for key in only if key not in plan]
    if unknown:
        print(f"Неизвестные ключи: {', '.join(unknown)}")
        print(f"Доступные: {', '.join(plan)}")
        return 1

    failures: list[str] = []
    for key, (filename, fetcher) in plan.items():
        if only and key not in only:
            continue
        destination = os.path.join(ENGINES, filename)
        min_size = MIN_NET_SIZE if filename.endswith(".nnue") else MIN_ENGINE_SIZE
        if is_present(destination, min_size) and not force:
            print(f"[есть] {filename}")
            continue
        print(f"[качаю] {filename}")
        try:
            size = fetcher(destination)
        except Exception as error:  # noqa: BLE001
            print(f"    ОШИБКА: {error}")
            failures.append(key)
            continue
        if size < min_size:
            print(f"    ОШИБКА: файл слишком маленький ({size} байт)")
            os.remove(destination)
            failures.append(key)
            continue
        make_executable(destination)
        print(f"    готово: {size / 1e6:.1f} МБ")

    print()
    if failures:
        print(f"Не удалось скачать: {', '.join(failures)}")
        print("Проверьте интернет и запустите скрипт ещё раз (он докачает пропущенное).")
        return 1
    print("Все движки и нейросети на месте.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
