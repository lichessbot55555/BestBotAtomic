"""Проверить версию Python и наличие зависимостей (для start.ps1).

Печатает JSON одной строкой:
    {"version": [3, 14, 0], "ok": true, "missing": [], "too_old": false}
"""
from __future__ import annotations

import importlib
import json
import sys

MODULES = ("chess", "yaml", "requests", "backoff", "rich")
MIN_VERSION = (3, 11)


def main() -> int:
    missing = []
    for name in MODULES:
        try:
            importlib.import_module(name)
        except Exception:
            missing.append(name)

    version = list(sys.version_info[:3])
    too_old = tuple(version[:2]) < MIN_VERSION
    result = {
        "version": version,
        "ok": not missing and not too_old,
        "missing": missing,
        "too_old": too_old,
        "executable": sys.executable,
    }
    print(json.dumps(result))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
