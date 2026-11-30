"""Соответствие вариантов lichess доскам python-chess и UCI-опциям.

Общий модуль для tools/test_all_variants.py и tools/match.py.
"""
from __future__ import annotations

import chess
import chess.variant

# Ключи совпадают с идентификаторами вариантов в API lichess
# и с ключами секции `engine:per_variant` в config.yml.
VARIANT_KEYS = [
    "standard", "fromPosition", "chess960", "antichess", "atomic",
    "crazyhouse", "horde", "kingOfTheHill", "racingKings", "threeCheck",
]

_FACTORIES = {
    "standard": chess.Board,
    "fromPosition": chess.Board,
    "chess960": lambda: chess.Board(chess960=True),
    "antichess": chess.variant.AntichessBoard,
    "atomic": chess.variant.AtomicBoard,
    "crazyhouse": chess.variant.CrazyhouseBoard,
    "horde": chess.variant.HordeBoard,
    "kingOfTheHill": chess.variant.KingOfTheHillBoard,
    "racingKings": chess.variant.RacingKingsBoard,
    "threeCheck": chess.variant.ThreeCheckBoard,
}

# Название варианта так, как его присылает lichess (для lib.model.Game.variant_name).
LICHESS_NAMES = {
    "standard": "Standard",
    "fromPosition": "From Position",
    "chess960": "Chess960",
    "antichess": "Antichess",
    "atomic": "Atomic",
    "crazyhouse": "Crazyhouse",
    "horde": "Horde",
    "kingOfTheHill": "King of the Hill",
    "racingKings": "Racing Kings",
    "threeCheck": "Three-check",
}


def board_for(variant_key: str) -> chess.Board:
    """Пустая доска нужного варианта."""
    return _FACTORIES[variant_key]()


def uci_variant_options(board: chess.Board) -> dict[str, str]:
    """Опции UCI, которые python-chess передаёт движку для такой доски."""
    options: dict[str, str] = {}
    if board.uci_variant != "chess":
        options["UCI_Variant"] = str(board.uci_variant)
    if getattr(board, "chess960", False):
        options["UCI_Chess960"] = "true"
    return options
