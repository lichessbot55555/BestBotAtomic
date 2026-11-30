"""Минимальный синхронный UCI-клиент для локальных проверок и матчей.

Используется скриптами tools/test_engine.py и tools/match.py.
Штатный путь lichess-bot (asyncio + именованные каналы) здесь не подходит:
в песочницах с запретом named pipes он падает, а обычные pipe работают.
"""
from __future__ import annotations

import queue
import subprocess
import threading
import time
from typing import Any


class UciEngine:
    """Движок, запущенный как подпроцесс с обычными пайпами."""

    def __init__(self, path: str) -> None:
        self.path = path
        self.proc = subprocess.Popen(
            [path],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )
        self.lines: queue.Queue[str] = queue.Queue()
        threading.Thread(target=self._reader, daemon=True).start()
        self.name = "?"
        self.options: dict[str, str] = {}

    def _reader(self) -> None:
        assert self.proc.stdout is not None
        for line in self.proc.stdout:
            self.lines.put(line.strip())

    def send(self, command: str) -> None:
        assert self.proc.stdin is not None
        self.proc.stdin.write(command + "\n")
        self.proc.stdin.flush()

    def read_until(self, token: str, limit: int = 2000, timeout: float = 120.0) -> list[str]:
        """Прочитать строки до строки, начинающейся с token.

        Если движок завершился (например, не смог загрузить нейросеть),
        чтение прекращается и в результат добавляется маркер <<exited>>.
        """
        collected: list[str] = []
        deadline = time.monotonic() + timeout
        for _ in range(limit):
            try:
                line = self.lines.get(timeout=2.0)
            except queue.Empty:
                if self.proc.poll() is not None:
                    collected.append(f"<<engine exited with code {self.proc.returncode}>>")
                    break
                if time.monotonic() > deadline:
                    collected.append(f"<<timeout waiting for {token}>>")
                    break
                continue
            collected.append(line)
            if line.startswith(token):
                break
            if self.proc.poll() is not None and self.lines.empty():
                collected.append(f"<<engine exited with code {self.proc.returncode}>>")
                break
        return collected

    def initialize(self, options: dict[str, Any] | None = None) -> None:
        """Выполнить рукопожатие и применить опции."""
        self.send("uci")
        handshake = self.read_until("uciok")
        for line in handshake:
            if line.startswith("id name"):
                self.name = line.split(" ", 2)[2]
            elif line.startswith("option name "):
                head, tail = line[len("option name "):].split(" type ", 1)
                self.options[head] = tail
        for key, value in (options or {}).items():
            self.send(f"setoption name {key} value {value}")
        self.send("isready")
        self.read_until("readyok")

    def supports(self, option_name: str) -> bool:
        """Есть ли у движка такая UCI-опция."""
        return option_name in self.options

    def play(self, board_fen: str, movetime_ms: int) -> str:
        """Вернуть ход движка в формате UCI ('' если хода нет)."""
        self.send(f"position fen {board_fen}")
        self.send(f"go movetime {movetime_ms}")
        answers = self.read_until("bestmove")
        best = next((line for line in answers if line.startswith("bestmove")), "")
        parts = best.split(" ")
        return parts[1] if len(parts) > 1 else ""

    def play_with_clock(self, board_fen: str, white_ms: int, black_ms: int,
                        white_inc: int = 0, black_inc: int = 0) -> str:
        """Ход с настоящими часами: движок сам решает, сколько думать.

        Так проверяется реальное поведение в пуле (30+0), где важно не только
        качество хода, но и умение уложиться во время.
        """
        self.send(f"position fen {board_fen}")
        self.send(f"go wtime {white_ms} btime {black_ms} winc {white_inc} binc {black_inc}")
        answers = self.read_until("bestmove", timeout=300)
        best = next((line for line in answers if line.startswith("bestmove")), "")
        parts = best.split(" ")
        return parts[1] if len(parts) > 1 else ""

    def quit(self) -> None:
        try:
            self.send("quit")
            self.proc.wait(timeout=5)
        except Exception:
            self.proc.kill()
