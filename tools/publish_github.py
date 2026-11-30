"""Опубликовать проект на GitHub: создать репозиторий и залить текущую ветку.

Запуск:
    python tools/publish_github.py --token <PAT> [--repo BestBotAtomic] [--private]

Токен нужен с правом создания репозиториев (classic: scope `repo`,
fine-grained: Repository permissions -> Administration: Read and write).

Скрипт ничего не печатает из токена и не сохраняет его в .git/config:
используется временный HTTP-заголовок авторизации.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request

API = "https://api.github.com"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def api_request(path: str, token: str, method: str = "GET", payload: dict | None = None) -> tuple[int, dict]:
    data = json.dumps(payload).encode() if payload is not None else None
    request = urllib.request.Request(
        API + path,
        data=data,
        method=method,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "User-Agent": "BestBotAtomic",
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return response.status, json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as error:
        body = error.read().decode("utf-8", "replace")
        try:
            return error.code, json.loads(body)
        except json.JSONDecodeError:
            return error.code, {"message": body[:300]}


def git(*args: str, check: bool = True) -> subprocess.CompletedProcess:
    # http.sslBackend=openssl нужен на этой машине: schannel не может установить TLS.
    command = ["git", "-c", "http.sslBackend=openssl", *args]
    return subprocess.run(command, cwd=ROOT, text=True, capture_output=True, check=check)


def main() -> int:
    parser = argparse.ArgumentParser(description="Создать репозиторий на GitHub и залить код")
    parser.add_argument("--token", default=os.environ.get("GITHUB_TOKEN", ""))
    parser.add_argument("--repo", default="BestBotAtomic")
    parser.add_argument("--private", action="store_true")
    parser.add_argument("--description", default="Lichess bot: all variants + standard chess, best engine per variant")
    args = parser.parse_args()

    token = args.token.strip()
    if not token:
        print("Нужен токен: --token <PAT> или переменная окружения GITHUB_TOKEN")
        return 1

    status, user = api_request("/user", token)
    if status != 200:
        print(f"Токен не принят GitHub (HTTP {status}): {user.get('message')}")
        return 1
    owner = user["login"]
    print(f"GitHub: {owner}")

    status, repo = api_request("/user/repos", token, "POST", {
        "name": args.repo,
        "description": args.description,
        "private": bool(args.private),
        "has_issues": True,
        "has_wiki": False,
        "auto_init": False,
    })
    if status == 201:
        print(f"Репозиторий создан: {repo['html_url']}")
    elif status == 422:
        print(f"Репозиторий уже существует — использую {owner}/{args.repo}")
        status2, repo = api_request(f"/repos/{owner}/{args.repo}", token)
        if status2 != 200:
            print(f"Не удалось получить репозиторий: {repo.get('message')}")
            return 1
    else:
        print(f"Не удалось создать репозиторий (HTTP {status}): {repo.get('message')}")
        return 1

    branch = git("rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    auth = base64.b64encode(f"x-access-token:{token}".encode()).decode()
    url = repo["clone_url"].replace("https://", "")
    print(f"Заливаю ветку {branch} -> https://{url}")

    push = git("-c", f"http.extraheader=Authorization: Basic {auth}",
               "push", "--no-verify", f"https://{url}", f"{branch}:{branch}", check=False)
    if push.returncode != 0:
        print("git push не удался:")
        print((push.stderr or push.stdout)[-800:])
        return 1

    git("remote", "remove", "origin", check=False)
    git("remote", "add", "origin", repo["clone_url"], check=False)
    print(f"Готово: {repo['html_url']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
