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
    service: str | None = Query(default=None),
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

    if action == "restart_service":
        name = (service or "").strip().lower()
        if name not in SERVICES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Неизвестный сервис",
            )
        asyncio.create_task(_restart_service(name))
        return {"ok": True, "action": action, "service": name}

    if action == "pull":
        # Обновление кода из GitHub и полный перезапуск после него.
        output = await asyncio.to_thread(_git, "pull", "--ff-only")
        _spawn_full_restart()
        return {"ok": True, "action": action, "output": output[-400:]}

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


# --- сервисы по отдельности ------------------------------------------------

def _service_details() -> list[dict]:
    details = []
    for name, pattern in SERVICES.items():
        try:
            out = subprocess.run(
                ["pgrep", "-f", pattern], capture_output=True, text=True, timeout=5
            ).stdout.split()
        except Exception:
            out = []
        pid = int(out[0]) if out else None
        item: dict = {"name": name, "pid": pid, "alive": pid is not None}
        if pid:
            try:
                proc = psutil.Process(pid)
                item["rss_mb"] = round(proc.memory_info().rss / 1048576, 1)
                item["cpu"] = round(proc.cpu_percent(interval=None), 1)
                item["uptime_sec"] = int(time.time() - proc.create_time())
                item["cmd"] = " ".join(proc.cmdline()[:3])[:80]
            except Exception:
                pass
        details.append(item)
    return details


@router.get("/services")
async def services_view(x_control_token: str | None = Header(default=None)) -> dict:
    _check(x_control_token)
    services = _service_details()
    return {"services": services, "healthy": all(item["alive"] for item in services)}


async def _restart_service(name: str) -> None:
    pattern = SERVICES[name]
    subprocess.run(["pkill", "-f", pattern], timeout=10)
    await asyncio.sleep(1.5)
    if name in {"bot", "api"}:
        # Их поднимает супервизор, если он жив; иначе будим всё целиком.
        if not subprocess.run(
            ["pgrep", "-f", r"[r]un/supervise\.sh"], capture_output=True, timeout=5
        ).returncode == 0:
            subprocess.Popen(["bash", "run/boot.sh"], cwd=str(BASE_DIR),
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)
    elif name == "supervise":
        subprocess.Popen(["bash", "run/boot.sh"], cwd=str(BASE_DIR),
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
    else:
        subprocess.Popen(["bash", "run/ensure.sh"], cwd=str(BASE_DIR),
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)


# --- git ------------------------------------------------------------------

def _git(*args: str) -> str:
    try:
        return subprocess.run(
            ["git", *args], cwd=str(BASE_DIR), capture_output=True, text=True, timeout=30
        ).stdout.strip()
    except Exception:
        return ""


@router.get("/git")
async def git_view(x_control_token: str | None = Header(default=None)) -> dict:
    _check(x_control_token)
    log = _git("log", "-3", "--pretty=%h|%s|%cr")
    commits = []
    for line in log.splitlines():
        parts = line.split("|", 2)
        if len(parts) == 3:
            commits.append({"hash": parts[0], "subject": parts[1], "when": parts[2]})
    return {
        "branch": _git("rev-parse", "--abbrev-ref", "HEAD"),
        "commit": _git("rev-parse", "--short", "HEAD"),
        "dirty": bool(_git("status", "--porcelain")),
        "commits": commits,
    }


# --- база ----------------------------------------------------------------

@router.get("/db/backup")
async def db_backup(x_control_token: str | None = Header(default=None)):
    from fastapi.responses import FileResponse

    _check(x_control_token)
    source = BASE_DIR / "fem_bot.db"
    if not source.exists():
        raise HTTPException(status_code=404, detail="База не найдена")
    target = Path("/tmp") / f"fem_bot_{time.strftime('%Y%m%d_%H%M%S')}.db"
    try:
        import sqlite3

        with sqlite3.connect(str(source)) as src, sqlite3.connect(str(target)) as dst:
            src.backup(dst)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Бэкап не удался: {exc}") from exc
    return FileResponse(str(target), filename=target.name, media_type="application/octet-stream")


# --- ИИ -------------------------------------------------------------------

@router.get("/ai")
async def ai_view(x_control_token: str | None = Header(default=None)) -> dict:
    _check(x_control_token)
    import config
    from database import connect

    async with connect() as db:
        async with db.execute(
            """
            SELECT c.chat_id, c.chat_type, c.last_activity,
                   COALESCE(a.enabled, 0) AS enabled
            FROM chats c
            LEFT JOIN ai_chats a ON a.chat_id = c.chat_id
            ORDER BY c.last_activity DESC
            LIMIT 30
            """
        ) as cursor:
            rows = await cursor.fetchall()

    persona_path = BASE_DIR / "run" / "persona.txt"
    persona = persona_path.read_text(encoding="utf-8").strip() if persona_path.exists() else ""

    return {
        "model": config.AI_MODEL,
        "fast_model": config.AI_MODEL_FAST,
        "web": bool(config.AI_WEB_ENABLED),
        "persona": persona,
        "chats": [
            {
                "chat_id": row[0],
                "chat_type": row[1],
                "last_activity": row[2],
                "enabled": bool(row[3]),
            }
            for row in rows
        ],
    }


@router.post("/ai/toggle")
async def ai_toggle(
    payload: dict, x_control_token: str | None = Header(default=None)
) -> dict:
    _check(x_control_token)
    try:
        chat_id = int(payload.get("chat_id"))
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="Нужен chat_id")
    enabled = bool(payload.get("enabled"))

    from handlers.ai_chat import set_ai_enabled

    await set_ai_enabled(chat_id, enabled, 0)
    return {"ok": True, "chat_id": chat_id, "enabled": enabled}


@router.post("/ai/test")
async def ai_test(
    payload: dict, x_control_token: str | None = Header(default=None)
) -> dict:
    """Пробный ответ модели: видно, что и за сколько она отвечает."""
    _check(x_control_token)
    text = str(payload.get("text") or "").strip()
    if not text:
        raise HTTPException(status_code=400, detail="Пустой текст")

    from handlers.ai_chat import ask_model

    started = time.time()
    try:
        answer = await asyncio.wait_for(ask_model(0, text[:500], "пульт"), timeout=90)
    except asyncio.TimeoutError:
        return {"ok": False, "error": "модель не ответила за 90 секунд"}
    return {
        "ok": True,
        "answer": answer or "(пусто)",
        "seconds": round(time.time() - started, 1),
    }


# --- пинги ----------------------------------------------------------------

@router.get("/pings")
async def pings_view(x_control_token: str | None = Header(default=None)) -> dict:
    _check(x_control_token)
    path = LOGS / "pings.json"
    if not path.exists():
        return {"total": 0, "last": None, "last_age": None, "last_ip": None}
    try:
        import json

        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {"total": 0, "last": None, "last_age": None, "last_ip": None}
    last = data.get("last")
    return {
        "total": int(data.get("total") or 0),
        "last": int(last) if last else None,
        "last_age": int(time.time() - last) if last else None,
        "last_ip": data.get("last_ip"),
    }
