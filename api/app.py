# -*- coding: utf-8 -*-
from __future__ import annotations

import asyncio
import logging
import re
import subprocess
import time
from contextlib import asynccontextmanager
from pathlib import Path

from aiogram import Bot
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from fastapi import Depends, FastAPI, HTTPException, Query, status
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

import config
from api.auth import TelegramWebAppUser, get_current_webapp_user
from api.control import router as control_router
from database import connect, ensure_user, init_db, now
from dungeon.constants import a_death_penalty, get_dungeon
from dungeon.rewards import RunResult, settle_run
from utils import esc, safe_int

logger = logging.getLogger("femboy_bot.api")

BASE_DIR = Path(__file__).resolve().parent.parent
WEBAPP_DIR = BASE_DIR / "webapp"


def _ensure_bot_running() -> None:
    """Песочница проснулась вместе с API — значит и бота надо поднять."""
    marker = BASE_DIR / "run" / "logs" / "boot.marker"
    try:
        if subprocess.run(["pgrep", "-f", "[b]ot.py"], capture_output=True).returncode == 0:
            return
        if marker.exists() and time.time() - marker.stat().st_mtime < 90:
            return
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.touch()
        subprocess.Popen(
            ["setsid", "nohup", "bash", str(BASE_DIR / "run" / "boot.sh")],
            cwd=str(BASE_DIR),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        logger.info("бота не было — запустил run/boot.sh")
    except Exception as exc:
        logger.warning("не смог поднять бота: %s", exc)


PING_FILE = BASE_DIR / "run" / "logs" / "pings.json"


def _record_ping(client_ip: str) -> None:
    """Считаем внешние пинги: по ним видно, живы ли сторонние сторожа."""
    import json

    data = {"total": 0, "last": 0, "last_ip": ""}
    try:
        if PING_FILE.exists():
            data.update(json.loads(PING_FILE.read_text(encoding="utf-8")))
    except Exception:
        pass

    data["total"] = int(data.get("total") or 0) + 1
    data["last"] = int(time.time())
    data["last_ip"] = client_ip
    try:
        PING_FILE.parent.mkdir(parents=True, exist_ok=True)
        PING_FILE.write_text(json.dumps(data), encoding="utf-8")
    except Exception:
        pass


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    _ensure_bot_running()
    yield


app = FastAPI(title="Femboy Dungeon Mini App API", lifespan=lifespan)
app.include_router(control_router)


@app.middleware("http")
async def count_health_pings(request, call_next):
    response = await call_next(request)
    if request.url.path in {"/health", "/ping"}:
        # Браузерный пинг из юзерскрипта или статус-страницы — это запрос с чужого
        # origin, без этого заголовка fetch падает на CORS.
        response.headers["Access-Control-Allow-Origin"] = "*"
        client = request.client.host if request.client else ""
        if client not in {"127.0.0.1", "::1"} and not request.headers.get("X-Helix-Chain"):
            _record_ping(client)
            # Внешний сторож — ещё и повод проверить, живы ли сервисы:
            # если API поднялся, а бота нет, пинг его вернёт.
            await asyncio.to_thread(_ensure_bot_running)
    return response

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
            "SELECT chat_id, difficulty, status FROM dungeon_runs WHERE dungeon_id = ?",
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
