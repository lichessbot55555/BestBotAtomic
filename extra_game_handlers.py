"""Хуки lichess-bot: настройка движка под конкретную партию.

`game_specific_options` lichess-bot вызывает перед каждой партией и накладывает
возвращённые UCI-опции поверх конфига. Это штатная точка расширения, поэтому
сам lichess-bot патчить не нужно.

Зачем разные настройки на разные контроли:
  * пуля (и тем более 30 секунд) — решает каждая миллисекунда: много потоков
    даёт заметную задержку на старте поиска и разброс времени хода, а большой
    хеш ещё и перевыделяется; поэтому мало потоков, маленький хеш и маленький
    запас на сеть;
  * блиц — компромисс;
  * рапид и классика — времени достаточно, поэтому больше потоков и больше хеш
    дают реальную прибавку в глубине.

Профили применяются к ЛЮБОМУ варианту (atomic, standard, crazyhouse, ...):
вариант определяет движок и нейросеть (config.yml -> engine.per_variant),
а контроль времени определяет Threads / Hash / Move Overhead (этот файл).
"""
from __future__ import annotations

import logging
import os

from lib import model
from lib.lichess_types import OPTIONS_TYPE

logger = logging.getLogger(__name__)

# Сколько ядер реально есть (на раннере GitHub их 4, дома 20).
AVAILABLE_CORES = os.cpu_count() or 1

# Профили по контролю времени lichess (скорость -> UCI-опции).
SPEED_PROFILES: dict[str, OPTIONS_TYPE] = {
    "ultrabullet": {"Threads": 4, "Hash": 128, "Move Overhead": 10},
    # Пуля (30+0): замер на atomic показал, что 4 потока дают depth 19 за 1.2 с,
    # а 6 потоков — только 17.3, 8 потоков — 15.3. На коротком времени лишние
    # потоки уходят на синхронизацию, поэтому в пуле их меньше.
    "bullet": {"Threads": 4, "Hash": 256, "Move Overhead": 20},
    # Блиц (в т.ч. арены 3+0): ход длится 1-3 с, поэтому 8 потоков ещё успевают
    # дать глубину, а хеш 512 помогает в тактических цепочках. Меняем ТОЛЬКО блиц.
    "blitz": {"Threads": 8, "Hash": 512, "Move Overhead": 25},
    "rapid": {"Threads": 12, "Hash": 1024, "Move Overhead": 60},
    "classical": {"Threads": 16, "Hash": 2048, "Move Overhead": 80},
    "correspondence": {"Threads": 16, "Hash": 2048, "Move Overhead": 80},
}

# Если скорость в данных партии не пришла, определяем профиль по базовому времени
# (границы личless: пуля ~30-179 c, блиц 180-479 c, рапид 480-1499 c, классика >=1500 c).
INITIAL_TIME_FALLBACK: list[tuple[int, str]] = [
    (30, "ultrabullet"),
    (180, "bullet"),
    (480, "blitz"),
    (1500, "rapid"),
]


def profile_for_game(game: model.Game) -> OPTIONS_TYPE:
    """Выбрать профиль опций под контроль времени партии."""
    speed = (getattr(game, "speed", "") or "").strip().lower()
    if speed in SPEED_PROFILES:
        return SPEED_PROFILES[speed]

    initial = getattr(game, "clock_initial", None)
    initial_seconds = initial.total_seconds() if initial is not None else 0.0
    for limit, name in INITIAL_TIME_FALLBACK:
        if 0 < initial_seconds < limit:
            return SPEED_PROFILES[name]
    return SPEED_PROFILES["classical"]


def game_specific_options(game: model.Game) -> OPTIONS_TYPE:
    """
    Вернуть UCI-опции под контроль времени партии.

    :param game: партия, для которой создаётся движок.
    :return: опции Threads / Hash / Move Overhead для этой партии.
    """
    options = dict(profile_for_game(game))

    # Замер этого проекта (матчи 30+0, движки те же, разница только в профиле):
    #   atomic      deep 10/1024 против fast 6/256 -> 0.35 очка на партию (хуже)
    #   standard    deep против fast              -> 0.45 (без разницы)
    #   crazyhouse  deep против fast              -> 0.55 (без разницы)
    # Вывод: в пуле решает задержка, а не число потоков, поэтому цвет на профиль
    # не влияет — влияет только контроль времени (см. SPEED_PROFILES).

    # Не просим больше потоков, чем есть ядер: дома 20, на раннере GitHub 4.
    options["Threads"] = max(1, min(int(options["Threads"]), AVAILABLE_CORES))
    if AVAILABLE_CORES <= 4:
        options["Hash"] = min(int(options["Hash"]), 256)
    speed = (getattr(game, "speed", "") or "?").strip()
    logger.info(f"Time-control profile for {speed}: Threads={options['Threads']}, "
                f"Hash={options['Hash']} MB, Move Overhead={options['Move Overhead']} ms")
    return options


def repetition_safe_moves(board) -> list:
    """
    Ходы, после которых позиция не повторяется в третий раз.

    Нужно для правила «белыми — только победа»: в atomic у белых перевес,
    поэтому ничья равносильна поражению, и движку нельзя давать «соглашаться»
    на повторение позиции.
    """
    safe = []
    for move in board.legal_moves:
        child = board.copy()
        child.push(move)
        if child.is_repetition(3) or child.is_fivefold_repetition():
            continue
        safe.append(move)
    return safe or list(board.legal_moves)


def is_supported_extra(challenge: model.Challenge) -> bool:  # noqa: ARG001
    """
    Determine whether to accept a challenge.

    By default, True is always returned so that there are no extra restrictions beyond those in the config file.
    """
    return True
