#!/usr/bin/env python3
"""Дозорный цепи: проверяет бота, поднимает его и, если сам не смог, будит субагента.

Запускается из run/chain.sh каждые пять минут. Ничего не делает, пока бот жив.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
LOGS = BASE / "run" / "logs"
CHAIN_LOG = LOGS / "chain.log"
STATE_FILE = LOGS / "chain_state.json"
OFF_SWITCH = BASE / "run" / "CHAIN_OFF"

PUBLIC_HEALTH = os.getenv(
    "PUBLIC_HEALTH_URL",
    "https://work-1-ibllcyrulegzsivq.prod-runtime.all-hands.dev/health",
)
API_BASE = os.getenv("OPENHANDS_API_URL", "https://app.all-hands.dev").rstrip("/")
API_KEY = os.getenv("OPENHANDS_CLOUD_API_KEY") or os.getenv("OPENHANDS_API_KEY", "")
REPO = os.getenv("WATCH_REPO", "komarovij/upd-femb-bot")
BRANCH = os.getenv("WATCH_BRANCH", "graphite-panel")
SUBAGENT_COOLDOWN = int(os.getenv("SUBAGENT_COOLDOWN", "1800"))

REVIVE_PROMPT = (
    "Ты будильник для бота femboy-bot. Песочница только что проснулась, бот может быть мёртв.\n\n"
    "Сделай ровно это и ничего больше:\n"
    "1. cd /workspace/project\n"
    "2. bash run/boot.sh\n"
    "3. подожди 40 секунд и проверь: curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:12000/health\n"
    "4. если не 200 — bash run/full_restart.sh, подожди 40 секунд, проверь снова\n"
    "5. ответь одной строкой: 'поднял' или 'не смог: <причина>'\n\n"
    "Ничего не рефактори, не коммить, не открывай PR. Твоя задача — только поднять сервисы."
)


def log(message: str) -> None:
    LOGS.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    with CHAIN_LOG.open("a", encoding="utf-8") as handle:
        handle.write(f"[{stamp}] {message}\n")


def read_state() -> dict:
    try:
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def write_state(state: dict) -> None:
    try:
        STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        STATE_FILE.write_text(json.dumps(state), encoding="utf-8")
    except Exception:
        pass


def http_code(url: str, timeout: int = 15) -> str:
    request = urllib.request.Request(
        url, headers={"User-Agent": "helix-chain/1.0", "X-Helix-Chain": "1"}
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return str(response.status)
    except urllib.error.HTTPError as exc:
        return str(exc.code)
    except Exception as exc:
        return f"err:{type(exc).__name__}"


def local_alive() -> bool:
    return subprocess.run(
        ["pgrep", "-f", "[b]ot.py"], capture_output=True
    ).returncode == 0


def boot() -> None:
    log("бот мёртв — запускаю run/boot.sh")
    subprocess.run(["bash", "run/boot.sh"], cwd=str(BASE), timeout=120)


def start_subagent(reason: str) -> str:
    """Будит новую конверсацию: она поднимет песочницу и сервисы."""
    if not API_KEY:
        log("субагент не создан: нет OPENHANDS_API_KEY")
        return "no-key"

    state = read_state()
    last = int(state.get("last_subagent") or 0)
    if time.time() - last < SUBAGENT_COOLDOWN:
        log(f"субагент на паузе: прошло {int(time.time() - last)} с из {SUBAGENT_COOLDOWN}")
        return "cooldown"

    payload = {
        "initial_message": {
            "content": [{"type": "text", "text": REVIVE_PROMPT + f"\n\nПричина вызова: {reason}"}]
        },
        "selected_repository": REPO,
        "selected_branch": BRANCH,
        "title": "будильник: поднять бота",
    }
    request = urllib.request.Request(
        f"{API_BASE}/api/v1/app-conversations",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {API_KEY}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            data = json.loads(response.read().decode("utf-8", "ignore") or "{}")
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "ignore")[:200]
        log(f"субагент не создан: HTTP {exc.code} {body}")
        return f"http-{exc.code}"
    except Exception as exc:
        log(f"субагент не создан: {type(exc).__name__}")
        return "error"

    state["last_subagent"] = int(time.time())
    state["last_reason"] = reason
    write_state(state)
    log(f"субагент создан: {data.get('id') or data.get('app_conversation_id') or '?'}")
    return "spawned"


def main() -> int:
    if OFF_SWITCH.exists():
        log("цепь выключена флагом run/CHAIN_OFF")
        return 0

    if (BASE / "run" / "BOT_OFF").exists():
        log("бот выключен с пульта флагом run/BOT_OFF — не поднимаю")
        return 0

    code = http_code(PUBLIC_HEALTH)
    alive = local_alive()
    log(f"проверка: снаружи {code}, бот локально {'жив' if alive else 'мёртв'}")

    if alive and code == "200":
        state = read_state()
        state["last_ok"] = int(time.time())
        write_state(state)
        return 0

    if not alive:
        boot()
        time.sleep(45)
        if local_alive() and http_code(PUBLIC_HEALTH) == "200":
            log("поднял локально")
            return 0

    result = start_subagent(f"снаружи {code}, бот {'жив' if alive else 'мёртв'}")
    log(f"итог: {result}")
    return 0 if result in {"spawned", "cooldown"} else 1


if __name__ == "__main__":
    sys.exit(main())
