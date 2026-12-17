# -*- coding: utf-8 -*-
"""Пульт управления ботом: статус, старт/стоп, нагрузка на железо, логи."""
from __future__ import annotations

import asyncio
import os
import re
import subprocess
import time
from pathlib import Path

import aiohttp
import psutil
from fastapi import APIRouter, Header, HTTPException, Query, status

from config import BOT_TOKEN

BASE_DIR = Path(__file__).resolve().parent.parent
LOGS = BASE_DIR / "run" / "logs"
DISABLED = BASE_DIR / "run" / "DISABLED"
BOT_OFF = BASE_DIR / "run" / "BOT_OFF"
BOT_LOG = LOGS / "bot.log"

router = APIRouter(prefix="/api/control", tags=["control"])

SERVICES = {
    "bot": r"[b]ot\.py",
    "api": r"[u]vicorn api\.app",
    "supervise": r"[r]un/supervise\.sh",
    "watchdog": r"[r]un/watchdog\.sh",
    "keepalive": r"[r]un/keepalive\.sh",
}


def _token() -> str:
    return os.getenv("CONTROL_TOKEN", "").strip()


def _check(token: str | None) -> None:
    expected = _token()
    if not expected:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="CONTROL_TOKEN не задан на хосте",
        )
    if token != expected:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Неверный токен",
        )


def _pids() -> dict[str, int | None]:
    found: dict[str, int | None] = {}
    for name, pattern in SERVICES.items():
        try:
            out = subprocess.run(
                ["pgrep", "-f", pattern], capture_output=True, text=True, timeout=5
            ).stdout.split()
        except Exception:
            out = []
        found[name] = int(out[0]) if out else None
    return found


def _last_update() -> float | None:
    """Время последнего обработанного апдейта Telegram."""
    if not BOT_LOG.exists():
        return None
    stamp = None
    with BOT_LOG.open("rb") as handle:
        handle.seek(max(0, BOT_LOG.stat().st_size - 200_000))
        for raw in handle.read().decode("utf-8", "ignore").splitlines():
            if "Update id=" not in raw:
                continue
            match = re.match(r"(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})", raw)
            if match:
                stamp = match.group(1)
    if not stamp:
        return None
    try:
        return time.mktime(time.strptime(stamp, "%Y-%m-%d %H:%M:%S"))
    except ValueError:
        return None


def _tail_errors(lines: int = 300) -> int:
    if not BOT_LOG.exists():
        return 0
    with BOT_LOG.open("rb") as handle:
        handle.seek(max(0, BOT_LOG.stat().st_size - 120_000))
        chunk = handle.read().decode("utf-8", "ignore").splitlines()[-lines:]
    return sum(1 for line in chunk if "Traceback" in line or "| ERROR" in line)


def _running_tasks() -> list[str]:
    names = []
    for name, pattern in SERVICES.items():
        if subprocess.run(
            ["pgrep", "-f", pattern], capture_output=True, timeout=5
        ).returncode == 0:
            names.append(name)
    return names


@router.get("/status")
async def status_view(x_control_token: str | None = Header(default=None)) -> dict:
    _check(x_control_token)
    pids = _pids()
    last = _last_update()
    return {
        "time": int(time.time()),
        "pids": pids,
        "alive": {name: pid is not None for name, pid in pids.items()},
        "healthy": all(pid is not None for pid in pids.values()),
        "paused": BOT_OFF.exists(),
        "last_update": int(last) if last else None,
        "last_update_age": int(time.time() - last) if last else None,
        "errors_in_tail": _tail_errors(),
        "host_uptime": int(time.time() - psutil.boot_time()),
    }


@router.get("/stats")
async def stats_view(x_control_token: str | None = Header(default=None)) -> dict:
    _check(x_control_token)
    memory = psutil.virtual_memory()
    disk = psutil.disk_usage(str(BASE_DIR))
    load1, load5, load15 = psutil.getloadavg()
    bot = None
    for proc in psutil.process_iter(["pid", "cmdline", "cpu_percent", "memory_info"]):
        try:
            cmdline = " ".join(proc.info["cmdline"] or [])
        except Exception:
            continue
        if "bot.py" in cmdline:
            info = proc.info
            bot = {
                "pid": info["pid"],
                "cpu": round(info["cpu_percent"] or 0.0, 1),
                "rss_mb": round((info["memory_info"].rss if info["memory_info"] else 0) / 1048576, 1),
            }
            break
    temperature = None
    try:
        temps = psutil.sensors_temperatures()
        for entries in temps.values():
            if entries:
                temperature = round(entries[0].current, 1)
                break
    except Exception:
        temperature = None
    return {
        "time": int(time.time()),
        "cpu": round(psutil.cpu_percent(interval=None), 1),
        "cpu_count": psutil.cpu_count(),
        "load": [round(load1, 2), round(load5, 2), round(load15, 2)],
        "ram_used_mb": round(memory.used / 1048576),
        "ram_total_mb": round(memory.total / 1048576),
        "ram_percent": memory.percent,
        "disk_used_gb": round(disk.used / 1073741824, 1),
        "disk_total_gb": round(disk.total / 1073741824, 1),
        "disk_percent": disk.percent,
        "temperature": temperature,
        "bot": bot,
    }


@router.get("/logs")
async def logs_view(
    lines: int = Query(default=80, ge=1, le=500),
    x_control_token: str | None = Header(default=None),
) -> dict:
    _check(x_control_token)
    if not BOT_LOG.exists():
        return {"lines": []}
    with BOT_LOG.open("rb") as handle:
        handle.seek(max(0, BOT_LOG.stat().st_size - 200_000))
        chunk = handle.read().decode("utf-8", "ignore").splitlines()
    return {"lines": chunk[-lines:]}


async def _run(command: str) -> None:
    process = await asyncio.create_subprocess_shell(
        command,
        cwd=str(BASE_DIR),
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.DEVNULL,
    )
    await process.wait()


async def _stop_all() -> None:
    DISABLED.touch()
    for pattern in ("[r]un/keepalive.sh", "[r]un/watchdog.sh", "[r]un/supervise.sh", "[b]ot.py", "[u]vicorn api.app"):
        subprocess.run(["pkill", "-f", pattern], timeout=10)
        await asyncio.sleep(0.3)


async def _kill_bot() -> None:
    """Гасим бота и ждём, пока он отпустит long-polling Telegram."""
    subprocess.run(["pkill", "-TERM", "-f", "[b]ot.py"], timeout=10)
    for _ in range(20):
        if subprocess.run(
            ["pgrep", "-f", "[b]ot.py"], capture_output=True, timeout=5
        ).returncode != 0:
            return
        await asyncio.sleep(0.25)
    subprocess.run(["pkill", "-KILL", "-f", "[b]ot.py"], timeout=10)


async def _delayed_stop() -> None:
    await asyncio.sleep(0.3)
    await _kill_bot()


async def _delayed_restart() -> None:
    await asyncio.sleep(0.3)
    await _kill_bot()
    # Если связка жива, бота поднимет супервизор. Если нет — поднимаем всё.
    if not _alive("run/supervise.sh") or not _alive("run/watchdog.sh"):
        _spawn_full_restart()
    else:
        await _run("bash run/ensure.sh")


def _alive(pattern: str) -> bool:
    return subprocess.run(
        ["pgrep", "-f", pattern], capture_output=True, timeout=5
    ).returncode == 0


def _spawn_full_restart() -> None:
    """Отвязанный перезапуск всей связки: переживает смерть того, кто позвал."""
    subprocess.Popen(
        ["setsid", "bash", "run/full_restart.sh"],
        cwd=str(BASE_DIR),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )


@router.post("/action")
async def action_view(
    action: str = Query(...),
    x_control_token: str | None = Header(default=None),
) -> dict:
    _check(x_control_token)
    action = action.strip().lower()

    if action == "start":
        for flag in (DISABLED, BOT_OFF):
            if flag.exists():
                flag.unlink()
        await _run("bash run/ensure.sh")
        return {"ok": True, "action": action, "running": _running_tasks()}

    if action == "stop":
        # Гасим только бота: сам пульт должен остаться на связи.
        BOT_OFF.touch()
        if DISABLED.exists():
            DISABLED.unlink()
        asyncio.create_task(_delayed_stop())
        return {"ok": True, "action": action, "running": _running_tasks()}

    if action == "restart":
        for flag in (DISABLED, BOT_OFF):
            if flag.exists():
                flag.unlink()
        asyncio.create_task(_delayed_restart())
        return {"ok": True, "action": action, "running": _running_tasks()}

    if action == "full":
        # Полное подключение: гасим и поднимаем заново все сервисы.
        for flag in (DISABLED, BOT_OFF):
            if flag.exists():
                flag.unlink()
        _spawn_full_restart()
        return {"ok": True, "action": action, "restarting": "all"}

    if action == "autostart_on":
        if BOT_OFF.exists():
            BOT_OFF.unlink()
        return {"ok": True, "action": action, "paused": False}

    if action == "autostart_off":
        # Бот работает, но после падения не поднимется сам.
        BOT_OFF.touch()
        return {"ok": True, "action": action, "paused": True}

    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail="Неизвестное действие",
    )


@router.get("/chats")
async def chats_view(x_control_token: str | None = Header(default=None)) -> dict:
    """Свежие чаты из базы: чтобы не выдумывать chat_id руками."""
    _check(x_control_token)
    from database import connect

    async with connect() as db:
        async with db.execute(
            """
            SELECT chat_id, chat_type, last_activity
            FROM chats
            ORDER BY last_activity DESC
            LIMIT 30
            """
        ) as cursor:
            rows = await cursor.fetchall()
    return {
        "chats": [
            {"chat_id": row[0], "chat_type": row[1], "last_activity": row[2]}
            for row in rows
        ]
    }


@router.post("/say")
async def say_view(
    payload: dict, x_control_token: str | None = Header(default=None)
) -> dict:
    """Отправка сообщения от лица бота: пульт пишет в чат вместо владельца."""
    _check(x_control_token)
    text = str(payload.get("text") or "").strip()
    chat_id = payload.get("chat_id")
    if not text:
        raise HTTPException(status_code=400, detail="Пустой текст")
    if chat_id in (None, ""):
        raise HTTPException(status_code=400, detail="Не указан chat_id")
    if not BOT_TOKEN:
        raise HTTPException(status_code=503, detail="BOT_TOKEN не задан на хосте")

    body: dict = {"chat_id": chat_id, "text": text}
    parse_mode = str(payload.get("parse_mode") or "").strip()
    if parse_mode:
        body["parse_mode"] = parse_mode

    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    timeout = aiohttp.ClientTimeout(total=20)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with session.post(url, json=body) as response:
            data = await response.json(content_type=None)

    if not data.get("ok"):
        return {"ok": False, "error": data.get("description", "Telegram отказал")}
    message = data.get("result") or {}
    chat = message.get("chat") or {}
    return {
        "ok": True,
        "message_id": message.get("message_id"),
        "chat": chat.get("title") or chat.get("username") or str(chat_id),
    }
