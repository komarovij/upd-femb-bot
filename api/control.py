# -*- coding: utf-8 -*-
"""Пульт управления ботом: статус, старт/стоп, нагрузка на железо, логи."""
from __future__ import annotations

import asyncio
import hmac
import json
import os
import re
import subprocess
import time
from pathlib import Path

import aiohttp
import psutil
from fastapi import APIRouter, Header, HTTPException, Query, Request, status

import backup
import config
from config import BOT_TOKEN

HEARTBEAT = Path("/tmp/femboy-bot.heartbeat")
RENDER_API = "https://api.render.com/v1"

BASE_DIR = Path(__file__).resolve().parent.parent
LOGS = BASE_DIR / "run" / "logs"
DISABLED = BASE_DIR / "run" / "DISABLED"
BOT_OFF = BASE_DIR / "run" / "BOT_OFF"
API_LOG = LOGS / "api.log"


def _log_path() -> Path:
    """В режиме вебхука бот пишет в лог API-процесса, отдельного bot.log нет."""
    if config.BOT_MODE == "webhook" or not (LOGS / "bot.log").exists():
        return API_LOG
    return LOGS / "bot.log"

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
    if not hmac.compare_digest(token or "", expected):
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
    path = _log_path()
    if not path.exists():
        return None
    stamp = None
    with path.open("rb") as handle:
        handle.seek(max(0, path.stat().st_size - 200_000))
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
    path = _log_path()
    if not path.exists():
        return 0
    with path.open("rb") as handle:
        handle.seek(max(0, path.stat().st_size - 120_000))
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
    if config.BOT_MODE == "webhook":
        # Бот живёт в этом процессе: о его здоровье говорит пульс, а не pgrep.
        try:
            beat = int(HEARTBEAT.read_text().strip())
        except (OSError, ValueError):
            beat = 0
        alive = {"api": True, "bot": bool(beat) and time.time() - beat < 90}
        healthy = alive["bot"]
    else:
        alive = {name: pid is not None for name, pid in pids.items()}
        healthy = all(alive.values())
    return {
        "time": int(time.time()),
        "mode": config.BOT_MODE,
        "pids": pids,
        "alive": alive,
        "healthy": healthy,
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
    path = _log_path()
    if not path.exists():
        return {"lines": []}
    with path.open("rb") as handle:
        handle.seek(max(0, path.stat().st_size - 200_000))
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


async def _pkill(args: list[str], **kwargs) -> subprocess.CompletedProcess:
    # subprocess.run блокирует event loop пульта — уводим его в поток.
    return await asyncio.to_thread(subprocess.run, args, **kwargs)


async def _stop_all() -> None:
    DISABLED.touch()
    for pattern in ("[r]un/keepalive.sh", "[r]un/watchdog.sh", "[r]un/supervise.sh", "[b]ot.py", "[u]vicorn api.app"):
        await _pkill(["pkill", "-f", pattern], timeout=10)
        await asyncio.sleep(0.3)


async def _kill_bot() -> None:
    """Гасим бота и ждём, пока он отпустит long-polling Telegram."""
    await _pkill(["pkill", "-TERM", "-f", "[b]ot.py"], timeout=10)
    for _ in range(20):
        result = await _pkill(
            ["pgrep", "-f", "[b]ot.py"], capture_output=True, timeout=5
        )
        if result.returncode != 0:
            return
        await asyncio.sleep(0.25)
    await _pkill(["pkill", "-KILL", "-f", "[b]ot.py"], timeout=10)


async def _delayed_stop() -> None:
    await asyncio.sleep(0.3)
    await _kill_bot()


async def _delayed_restart() -> None:
    await asyncio.sleep(0.3)
    await _kill_bot()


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


async def _db_stats() -> dict:
    from database import connect

    stats: dict = {"users": None, "artifacts": None, "chats": None}
    try:
        async with connect() as db:
            for table in ("users", "artifacts", "chats"):
                async with db.execute(f"SELECT COUNT(*) FROM {table}") as cursor:
                    row = await cursor.fetchone()
                    stats[table] = row[0] if row else None
    except Exception:
        pass
    path = Path(config.DATABASE_PATH)
    stats["path"] = str(path)
    stats["size_mb"] = round(path.stat().st_size / 1048576, 2) if path.exists() else None
    return stats


async def _ai_stats() -> dict:
    """Сколько запросов к ИИ ушло сегодня и сколько людей в них участвовало."""
    from database import connect

    from handlers.ai_limits import today

    stats: dict = {"requests": None, "people": None, "limit_free": config.AI_LIMIT_FREE, "limit_vip": config.AI_LIMIT_VIP}
    try:
        async with connect() as db:
            async with db.execute(
                "SELECT COALESCE(SUM(used), 0), COUNT(*) FROM ai_usage WHERE day = ?",
                (today(),),
            ) as cursor:
                row = await cursor.fetchone()
        if row:
            stats["requests"] = row[0]
            stats["people"] = row[1]
    except Exception:
        pass
    return stats


async def _telegram_info() -> dict:
    if not BOT_TOKEN:
        return {"error": "BOT_TOKEN не задан"}
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/getWebhookInfo"
    timeout = aiohttp.ClientTimeout(total=15)
    try:
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(url) as response:
                data = await response.json(content_type=None)
    except Exception as exc:
        return {"error": str(exc)[:120]}
    if not data.get("ok"):
        return {"error": data.get("description", "Telegram отказал")}
    info = data.get("result") or {}
    error_at = info.get("last_error_date")
    return {
        "url": info.get("url") or "",
        "pending": info.get("pending_update_count"),
        "last_error": info.get("last_error_message") or "",
        "last_error_age": int(time.time() - error_at) if error_at else None,
    }


async def _render_call(path: str, method: str = "GET", body: dict | None = None) -> dict | None:
    key = os.getenv("RENDER_API_KEY", "").strip()
    if not key:
        return None
    timeout = aiohttp.ClientTimeout(total=25)
    headers = {"Authorization": f"Bearer {key}", "Accept": "application/json"}
    async with aiohttp.ClientSession(timeout=timeout, headers=headers) as session:
        async with session.request(
            method, f"{RENDER_API}{path}", json=body
        ) as response:
            raw = await response.text()
            if response.status >= 400:
                return {"error": f"Render ответил {response.status}: {raw[:120]}"}
            return json.loads(raw) if raw.strip() else {}


async def _deploy_info() -> dict | None:
    service_id = os.getenv("RENDER_SERVICE_ID", "").strip()
    if not service_id or not os.getenv("RENDER_API_KEY", "").strip():
        return None
    rows = await _render_call(f"/services/{service_id}/deploys?limit=1")
    if not rows or isinstance(rows, dict) and rows.get("error"):
        return rows if isinstance(rows, dict) else None
    row = rows[0] if isinstance(rows, list) and rows else {}
    deploy = row.get("deploy", row)
    commit = deploy.get("commit") or {}
    return {
        "id": deploy.get("id"),
        "status": deploy.get("status"),
        "commit": (commit.get("id") or "")[:7],
        "commit_message": (commit.get("message") or "").splitlines()[0][:80],
        "finished_at": deploy.get("finishedAt") or deploy.get("createdAt"),
    }


# Пульт правит переменные моделей и расписание резервных копий: остальное
# на стенде трогать нечего.
ENV_PREFIXES = ("AI_",)
ENV_KEYS = {"BACKUP_EVERY_MIN"}


def _env_allowed(key: str) -> bool:
    return key.startswith(ENV_PREFIXES) or key in ENV_KEYS


@router.get("/env")
async def env_view(x_control_token: str | None = Header(default=None)) -> dict:
    """Переменные моделей на хосте: что реально стоит в контейнере."""
    _check(x_control_token)
    service_id = os.getenv("RENDER_SERVICE_ID", "").strip()
    if not service_id:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="нет RENDER_SERVICE_ID на хосте",
        )
    rows = await _render_call(f"/services/{service_id}/env-vars?limit=100")
    if rows is None or isinstance(rows, dict) and rows.get("error"):
        return {"ok": False, "error": (rows or {}).get("error", "Render недоступен")}
    values = {}
    for row in rows or []:
        var = row.get("envVar") or {}
        key = var.get("key") or ""
        if not _env_allowed(key):
            continue
        value = var.get("value") or ""
        values[key] = "задан" if "KEY" in key and value else value
    return {"ok": True, "vars": values}


@router.post("/env")
async def env_set(
    payload: dict,
    request: Request,
    x_control_token: str | None = Header(default=None),
) -> dict:
    """Меняет только AI_-переменные: остальное на стенде трогать нечего."""
    _check(x_control_token)
    service_id = os.getenv("RENDER_SERVICE_ID", "").strip()
    if not service_id:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="нет RENDER_SERVICE_ID на хосте",
        )
    changes = {
        str(key).strip(): str(value)
        for key, value in (payload or {}).items()
        if _env_allowed(str(key).strip())
    }
    if not changes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="нечего менять: принимаются только AI_-переменные и BACKUP_EVERY_MIN",
        )
    for key, value in changes.items():
        # PUT по ключу и создаёт, и обновляет: отдельного POST у Render нет.
        answer = await _render_call(
            f"/services/{service_id}/env-vars/{key}", "PUT", {"value": value}
        )
        if isinstance(answer, dict) and answer.get("error"):
            return {"ok": False, "error": answer["error"], "key": key}
    return {
        "ok": True,
        "changed": sorted(changes),
        "note": "переменные применит следующий деплой — передеплой из пульта",
    }


@router.get("/host")
async def host_view(x_control_token: str | None = Header(default=None)) -> dict:
    """Состояние бота на хостинге: то, что видно только снаружи контейнера."""
    _check(x_control_token)
    beat = None
    try:
        beat = int(HEARTBEAT.read_text().strip())
    except (OSError, ValueError):
        pass
    beat_age = int(time.time() - beat) if beat else None
    last = _last_update()
    return {
        "time": int(time.time()),
        "mode": config.BOT_MODE,
        "bot_alive": beat_age is not None and beat_age < 90,
        "heartbeat_age": beat_age,
        "paused": BOT_OFF.exists(),
        "last_update_age": int(time.time() - last) if last else None,
        "errors_in_tail": _tail_errors(),
        "telegram": await _telegram_info(),
        "db": await _db_stats(),
        "ai": await _ai_stats(),
        "backup": {
            "chat_id": config.BACKUP_CHAT_ID,
            "age": backup.last_upload_age(),
            "every_min": config.BACKUP_EVERY_MIN,
        },
        "deploy": await _deploy_info(),
    }


async def _restart_bot(request: Request) -> dict:
    if config.BOT_MODE != "webhook":
        for flag in (DISABLED, BOT_OFF):
            if flag.exists():
                flag.unlink()
        await _run("bash run/ensure.sh")
        return {"ok": True, "how": "process"}

    bot_module = getattr(request.app.state, "bot_module", None)
    if bot_module is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="бот живёт не в этом процессе",
        )
    await bot_module.bot.delete_webhook()
    await bot_module.shutdown(request.app.state.bot_tasks)
    request.app.state.bot_tasks = await bot_module.prepare()
    await bot_module.start_webhook()
    return {"ok": True, "how": "webhook"}


async def _alert(text: str) -> dict:
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    timeout = aiohttp.ClientTimeout(total=20)
    body = {"chat_id": config.SUPER_ADMIN_ID, "text": text, "parse_mode": "HTML"}
    try:
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.post(url, json=body) as response:
                data = await response.json(content_type=None)
    except Exception as exc:
        return {"ok": False, "error": str(exc)[:120]}
    return {"ok": bool(data.get("ok")), "error": data.get("description")}


@router.post("/host/action")
async def host_action(
    request: Request,
    action: str = Query(...),
    confirm: int = Query(default=0),
    x_control_token: str | None = Header(default=None),
) -> dict:
    """Действия с ботом на хостинге: рестарт, передеплой, бэкап, восстановление."""
    _check(x_control_token)
    action = action.strip().lower()

    if action == "restart":
        return await _restart_bot(request)

    if action == "redeploy":
        service_id = os.getenv("RENDER_SERVICE_ID", "").strip()
        if not service_id:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="нет RENDER_SERVICE_ID на хосте",
            )
        answer = await _render_call(
            f"/services/{service_id}/deploys", "POST", {"clearCache": "do_not_clear"}
        )
        if answer is None or answer.get("error"):
            return {"ok": False, "error": (answer or {}).get("error", "Render недоступен")}
        deploy = (answer.get("deploy") or answer) if isinstance(answer, dict) else {}
        return {"ok": True, "deploy_id": deploy.get("id"), "status": deploy.get("status")}

    if action == "backup":
        if not config.BACKUP_CHAT_ID:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="BACKUP_CHAT_ID не задан",
            )
        bot_module = getattr(request.app.state, "bot_module", None)
        bot = bot_module.bot if bot_module is not None else None
        if bot is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="бот живёт не в этом процессе",
            )
        ok = await backup.upload_snapshot(
            bot, config.BACKUP_CHAT_ID, Path(config.DATABASE_PATH)
        )
        return {"ok": ok}

    if action == "restore":
        if not confirm:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="восстановление затрёт базу: нужен confirm=1",
            )
        if not config.BACKUP_CHAT_ID:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="BACKUP_CHAT_ID не задан",
            )
        bot_module = getattr(request.app.state, "bot_module", None)
        bot = bot_module.bot if bot_module is not None else None
        if bot is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="бот живёт не в этом процессе",
            )
        # Сначала гасим бота: живое соединение SQLite дописывает WAL, и подмена
        # файла под ним вернёт старые страницы при следующем старте.
        await bot_module.bot.delete_webhook()
        await bot_module.shutdown(request.app.state.bot_tasks)
        restored = await backup.restore_snapshot(
            bot, config.BACKUP_CHAT_ID, Path(config.DATABASE_PATH)
        )
        request.app.state.bot_tasks = await bot_module.prepare()
        await bot_module.start_webhook()
        if not restored:
            return {"ok": False, "error": "не удалось скачать слепок"}
        return {"ok": True, "restored": True}

    if action == "alert":
        return await _alert("Helix: проверка уведомлений. Пульт на связи, бот под наблюдением.")

    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail="Неизвестное действие",
    )
