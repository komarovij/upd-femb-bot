# -*- coding: utf-8 -*-
from __future__ import annotations

import asyncio
import hmac
import logging
import os
import re
import time
from contextlib import asynccontextmanager
from pathlib import Path

import aiohttp
from aiogram import Bot
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.types import Update
from fastapi import Depends, FastAPI, HTTPException, Query, Request, status
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

import config
from api.auth import TelegramWebAppUser, get_current_webapp_user
from api.control import router as control_router
from database import connect, ensure_user, init_db, now
from dungeon.constants import (
    DUNGEON_FINISH_GRACE_SECONDS,
    a_death_penalty,
    get_dungeon,
)
from dungeon.rewards import RunResult, settle_run
from utils import esc, safe_int

logger = logging.getLogger("femboy_bot.api")

BASE_DIR = Path(__file__).resolve().parent.parent
WEBAPP_DIR = BASE_DIR / "webapp"


PING_MARK = Path("/tmp/femboy-bot-last-ping")


async def self_ping_worker(url: str, every: int) -> None:
    """Трафик по своему публичному адресу не даёт бесплатному инстансу уснуть."""
    while True:
        await asyncio.sleep(every)
        code = 0
        try:
            timeout = aiohttp.ClientTimeout(total=30)
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.get(url) as response:
                    code = response.status
        except Exception:
            logger.warning("самопинг не прошёл", exc_info=True)
        try:
            PING_MARK.write_text(f"{int(time.time())} {code}")
        except OSError:
            pass


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.bot_module = None
    app.state.bot_tasks = []
    app.state.ping_task = None
    app.state.webhook_tasks = set()
    if config.BOT_MODE == "webhook":
        # Бот живёт в этом же процессе: спящий инстанс будит POST от Телеграма.
        import bot as bot_module

        app.state.bot_tasks = await bot_module.prepare()
        await bot_module.start_webhook()
        app.state.bot_module = bot_module
    else:
        # В поллинге бот живёт отдельным процессом, здесь нужна только схема базы.
        # Восстановление из канала делает уже сам бот.
        await init_db()
    if config.SELF_PING and config.WEBAPP_URL:
        app.state.ping_task = asyncio.create_task(
            self_ping_worker(f"{config.WEBAPP_URL}/health", config.SELF_PING_EVERY),
            name="self_ping",
        )
    yield
    if app.state.ping_task is not None:
        app.state.ping_task.cancel()
    bot_module = app.state.bot_module
    if bot_module is not None:
        await bot_module.bot.delete_webhook()
        await bot_module.shutdown(app.state.bot_tasks)
        await bot_module.bot.session.close()


app = FastAPI(title="Femboy Dungeon Mini App API", lifespan=lifespan)
app.include_router(control_router)

@app.get("/api/host/keepalive")
async def keepalive_state() -> dict:
    """Наружу отдаём только факт самопинга: монитору и пульту этого хватает."""
    try:
        stamp, code = PING_MARK.read_text().split()
        return {
            "enabled": bool(config.SELF_PING and config.WEBAPP_URL),
            "every_s": config.SELF_PING_EVERY,
            "last_age_s": max(0, int(time.time() - int(stamp))),
            "last_status": int(code),
        }
    except (OSError, ValueError):
        return {
            "enabled": bool(config.SELF_PING and config.WEBAPP_URL),
            "every_s": config.SELF_PING_EVERY,
            "last_age_s": None,
            "last_status": None,
        }

if WEBAPP_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(WEBAPP_DIR)), name="static")


class FinishRunRequest(BaseModel):
    dungeon_id: str = Field(min_length=16, max_length=16)
    success: bool
    deaths: int = Field(default=0, ge=0, le=999)
    damage_dealt: int = Field(default=0, ge=0, le=10_000_000)
    damage_taken: int = Field(default=0, ge=0, le=10_000_000)
    time_seconds: int = Field(default=0, ge=0, le=86400)
    rooms_cleared: int = Field(default=0, ge=0, le=100)
    hero_class: str = Field(default="melee", max_length=32)


def _validate_dungeon_id(dungeon_id: str) -> str:
    value = dungeon_id.strip().lower()
    if not re.fullmatch(r"[a-f0-9]{16}", value):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="\u041d\u0435\u043a\u043e\u0440\u0440\u0435\u043a\u0442\u043d\u044b\u0439 ID \u043f\u043e\u0434\u0437\u0435\u043c\u0435\u043b\u044c\u044f",
        )
    return value


@app.get("/control")
async def control_panel() -> FileResponse:
    return FileResponse(WEBAPP_DIR / "control.html")


@app.get("/health")
async def health_check() -> dict[str, str]:
    return {"status": "ok"}


LOG_DIR = Path(__file__).resolve().parents[1] / "run" / "logs"
HEARTBEAT_PATH = Path("/tmp/femboy-bot.heartbeat")


@app.get("/status")
async def status_probe(request: Request) -> dict[str, object]:
    """Пульс бота и хвост его лога: на PaaS иначе не видно, что с ботом."""
    token = os.getenv("STATUS_TOKEN", "").strip()
    if not token or request.headers.get("x-status-token") != token:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)

    heard = 0
    try:
        heard = int(HEARTBEAT_PATH.read_text().strip())
    except (OSError, ValueError):
        pass

    # В режиме вебхука бот пишет в лог API-процесса, отдельного bot.log нет.
    log_path = LOG_DIR / "bot.log"
    if config.BOT_MODE == "webhook" or not log_path.exists():
        log_path = LOG_DIR / "api.log"

    lines: list[str] = []
    try:
        with log_path.open("rb") as fh:
            fh.seek(0, os.SEEK_END)
            fh.seek(max(0, fh.tell() - 8000))
            lines = fh.read().decode("utf-8", "replace").splitlines()[-40:]
    except OSError:
        pass

    age = int(now() - heard) if heard > 0 else None
    return {
        "bot_alive": age is not None and age < 90,
        "heartbeat_age_s": age,
        "bot_log_tail": lines,
    }


@app.post("/telegram/webhook")
async def telegram_webhook(request: Request) -> dict[str, bool]:
    """Приём апдейтов от Телеграма в режиме BOT_MODE=webhook."""
    bot_module = app.state.bot_module
    if bot_module is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)
    # Раньше пустой секрет означал «принимай всех»: поддельный апдейт от имени
    # владельца проходил в админские команды. Теперь без секрета — отказ.
    if not config.WEBHOOK_SECRET:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="секрет вебхука не настроен",
        )
    if not hmac.compare_digest(
        request.headers.get("x-telegram-bot-api-secret-token", ""),
        config.WEBHOOK_SECRET,
    ):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN)

    payload = await request.json()
    try:
        update = Update.model_validate(payload)
    except ValueError:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST) from None

    # Отвечаем сразу: медленный обработчик не должен вызывать повторную доставку.
    tasks: set[asyncio.Task] = app.state.webhook_tasks
    task = asyncio.create_task(bot_module.dp.feed_update(bot_module.bot, update))
    tasks.add(task)
    task.add_done_callback(tasks.discard)
    return {"ok": True}


@app.get("/")
@app.get("/dungeon")
@app.get("/webhook")
async def dungeon_page():
    index_path = WEBAPP_DIR / "index.html"
    if not index_path.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Mini App frontend not found",
        )
    return FileResponse(str(index_path))


@app.get("/api/dungeon/state")
async def get_dungeon_state(
    dungeon_id: str = Query(..., min_length=16, max_length=16),
    user: TelegramWebAppUser = Depends(get_current_webapp_user),
):
    clean_id = _validate_dungeon_id(dungeon_id)
    display_username = user.username or user.first_name or str(user.user_id)
    await ensure_user(user.user_id, display_username)

    async with connect() as db:
        async with db.execute(
            """
            SELECT dungeon_id, chat_id, difficulty, status, slots, expires_at
            FROM dungeon_runs
            WHERE dungeon_id = ?
            """,
            (clean_id,),
        ) as cursor:
            run = await cursor.fetchone()

        if not run:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="\u041f\u043e\u0434\u0437\u0435\u043c\u0435\u043b\u044c\u0435 \u043d\u0435 \u043d\u0430\u0439\u0434\u0435\u043d\u043e",
            )

        async with db.execute(
            """
            SELECT settled
            FROM dungeon_participants
            WHERE dungeon_id = ? AND user_id = ?
            """,
            (clean_id, user.user_id),
        ) as cursor:
            participant = await cursor.fetchone()

        if not participant:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="\u0421\u043d\u0430\u0447\u0430\u043b\u0430 \u043d\u0430\u0436\u043c\u0438 \u00ab\u0412\u043e\u0439\u0442\u0438\u00bb \u043d\u0430 \u043a\u0430\u0440\u0442\u043e\u0447\u043a\u0435 \u0434\u0430\u043d\u0436\u0430 \u0432 \u0447\u0430\u0442\u0435!",
            )

        async with db.execute(
            "SELECT femcoins, level, experience FROM users WHERE user_id = ?",
            (user.user_id,),
        ) as cursor:
            db_user = await cursor.fetchone()

        async with db.execute(
            """
            SELECT artifact_type, COALESCE(SUM(amount), 0) AS total
            FROM artifacts
            WHERE user_id = ? AND amount > 0
            GROUP BY artifact_type
            """,
            (user.user_id,),
        ) as cursor:
            artifact_rows = await cursor.fetchall()

    if str(run["status"]) == "expired" or float(run["expires_at"]) <= now():
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail="\u0412\u0440\u0435\u043c\u044f \u0434\u0430\u043d\u0436\u0430 \u0438\u0441\u0442\u0435\u043a\u043b\u043e",
        )

    if safe_int(participant["settled"]) != 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="\u042d\u0442\u043e\u0442 \u0437\u0430\u0431\u0435\u0433 \u0443\u0436\u0435 \u0437\u0430\u0432\u0435\u0440\u0448\u0451\u043d",
        )

    cfg = get_dungeon(str(run["difficulty"]))
    level = max(1, safe_int(db_user["level"] if db_user else 1, 1))
    artifacts = {str(r["artifact_type"]): safe_int(r["total"]) for r in artifact_rows}

    return {
        "dungeon_id": clean_id,
        "status": str(run["status"]),
        "dungeon": {
            "code": cfg.code,
            "title": cfg.title,
            "difficulty": cfg.difficulty,
            "lives": cfg.lives,
            "training": cfg.training,
            "respawn_penalty": cfg.respawn_penalty,
            "a_penalty": a_death_penalty(level) if cfg.code == "A" else 0,
        },
        "player": {
            "user_id": user.user_id,
            "username": display_username,
            "level": level,
            "femcoins": safe_int(db_user["femcoins"] if db_user else 0),
            "blades": artifacts.get("blade", 0),
            "shields": artifacts.get("shield", 0),
            "armor": artifacts.get("armor", 0),
        },
    }


async def _send_chat_summary(
    chat_id: int,
    user: TelegramWebAppUser,
    difficulty: str,
    payload: FinishRunRequest,
    result: RunResult,
) -> None:
    token = getattr(config, "BOT_TOKEN", "")
    if not token or chat_id == 0:
        return

    cfg = get_dungeon(difficulty)
    name = esc(user.username or user.first_name or f"ID {user.user_id}").lstrip("@")
    mins = payload.time_seconds // 60
    secs = payload.time_seconds % 60
    time_str = f"{mins} \u043c\u0438\u043d {secs} \u0441\u0435\u043a"

    if result.success:
        header = f"\U0001f3c6\u2728 <b>\u041f\u041e\u0414\u0417\u0415\u041c\u0415\u041b\u042c\u0415 [{cfg.code}] \u0417\u0410\u0427\u0418\u0429\u0415\u041d\u041e!</b> \u2728\U0001f3c6"
        outcome = (
            f"\U0001f4b0 \u041d\u0430\u0433\u0440\u0430\u0434\u0430: <b>+{result.coins_awarded} \U0001fa99</b> | "
            f"\u2b50 \u041e\u043f\u044b\u0442: <b>+{result.experience_awarded}</b>"
        )
        if result.loot:
            loot_text = ", ".join(esc(item) for item in result.loot)
            outcome += f"\n\U0001f381 \u041b\u0443\u0442: <b>{loot_text}</b>"
    else:
        header = f"\U0001f494 <b>\u041f\u041e\u0420\u0410\u0416\u0415\u041d\u0418\u0415 \u0412 \u041f\u041e\u0414\u0417\u0415\u041c\u0415\u041b\u042c\u0415 [{cfg.code}]</b>"
        if result.coins_lost > 0:
            outcome = f"\U0001f4b8 \u0428\u0442\u0440\u0430\u0444 \u0437\u0430 \u0441\u043c\u0435\u0440\u0442\u044c: <b>-{result.coins_lost} \U0001fa99</b>"
        else:
            outcome = "\u041f\u043e\u0442\u0435\u0440\u044c \u043c\u043e\u043d\u0435\u0442 \u043d\u0435\u0442 \u2014 \u043f\u043e\u043f\u0440\u043e\u0431\u0443\u0439 \u0435\u0449\u0451 \u0440\u0430\u0437!"

    text = (
        f"{header}\n\n"
        f"\U0001f464 \u0413\u0435\u0440\u043e\u0439: <b>{name}</b>\n"
        f"\u23f1 \u0412\u0440\u0435\u043c\u044f: <b>{time_str}</b>\n"
        f"\u2694\ufe0f \u041d\u0430\u043d\u0435\u0441\u0435\u043d\u043e \u0443\u0440\u043e\u043d\u0430: <b>{payload.damage_dealt}</b>\n"
        f"\U0001f6e1 \u041f\u043e\u043b\u0443\u0447\u0435\u043d\u043e \u0443\u0440\u043e\u043d\u0430: <b>{payload.damage_taken}</b>\n"
        f"{outcome}"
    )

    bot = Bot(token=token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    try:
        await bot.send_message(chat_id=chat_id, text=text)
    except Exception:
        logger.exception("Failed to send dungeon summary to chat %s", chat_id)
    finally:
        await bot.session.close()


@app.post("/api/dungeon/finish")
async def finish_dungeon_run(
    payload: FinishRunRequest,
    user: TelegramWebAppUser = Depends(get_current_webapp_user),
):
    clean_id = _validate_dungeon_id(payload.dungeon_id)

    async with connect() as db:
        async with db.execute(
            "SELECT chat_id, difficulty, status, expires_at FROM dungeon_runs WHERE dungeon_id = ?",
            (clean_id,),
        ) as cursor:
            run = await cursor.fetchone()

    if not run:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="\u041f\u043e\u0434\u0437\u0435\u043c\u0435\u043b\u044c\u0435 \u043d\u0435 \u043d\u0430\u0439\u0434\u0435\u043d\u043e",
        )

    difficulty = str(run["difficulty"]).upper()
    cfg = get_dungeon(difficulty)

    # Итог принимаем только пока забег жив: просроченные карточки закрыты,
    # платить по ним нельзя. Запас нужен тем, кто вошёл под конец окна.
    if now() > float(run["expires_at"]) + DUNGEON_FINISH_GRACE_SECONDS:
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail="\u0412\u0440\u0435\u043c\u044f \u0434\u0430\u043d\u0436\u0430 \u0438\u0441\u0442\u0435\u043a\u043b\u043e",
        )

    # Server-side validation of life limits:
    # For C (5 lives), B (3 lives), A (1 life), exceeding lives forces defeat.
    effective_success = bool(payload.success)
    if cfg.lives > 0 and payload.deaths >= cfg.lives:
        effective_success = False

    try:
        result = await settle_run(
            clean_id,
            user.user_id,
            success=effective_success,
            contribution=100,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    await _send_chat_summary(
        safe_int(run["chat_id"]),
        user,
        difficulty,
        payload,
        result,
    )

    return {
        "success": result.success,
        "coins_awarded": result.coins_awarded,
        "coins_lost": result.coins_lost,
        "penalty": result.penalty,
        "experience_awarded": result.experience_awarded,
        "loot": list(result.loot),
    }
