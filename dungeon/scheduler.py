# -*- coding: utf-8 -*-
from __future__ import annotations

import asyncio
import logging
import random
from typing import Any

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramNetworkError
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from database import connect, now, transaction
from dungeon.constants import (
    DUNGEONS,
    DUNGEON_LOBBY_SECONDS,
    GROUP_AUDIT_INTERVAL,
    PERMISSION_REMINDER_INTERVAL,
    SPAWN_INTERVALS,
    TRAINING_SPAWN_MAX_SECONDS,
    TRAINING_SPAWN_MIN_SECONDS,
)
from dungeon.service import create_lobby, remove_expired_lobbies, set_lobby_message
from utils import safe_float, safe_int

logger = logging.getLogger("dungeon.scheduler")
_scheduler_task: asyncio.Task | None = None


async def get_training_window() -> tuple[float, float]:
    async with connect() as db:
        async with db.execute(
            "SELECT key, value FROM settings WHERE key IN ('dungeon_training_started', 'dungeon_training_until')"
        ) as cursor:
            rows = await cursor.fetchall()

    values = {str(row["key"]): str(row["value"] or "0") for row in rows}
    try:
        return (
            float(values.get("dungeon_training_started", "0")),
            float(values.get("dungeon_training_until", "0")),
        )
    except (TypeError, ValueError):
        return 0.0, 0.0


def spawn_interval_for_members(member_count: int) -> int:
    count = max(0, int(member_count))
    for minimum, maximum, interval in SPAWN_INTERVALS:
        if minimum <= count <= maximum:
            return interval
    return SPAWN_INTERVALS[-1][2]


def choose_normal_difficulty() -> str:
    return random.choices(
        ["D", "C", "B", "A"],
        weights=[15, 45, 25, 15],
        k=1,
    )[0]


def choose_training_difficulty(started_at: float, ends_at: float) -> str:
    current = now()
    duration = max(1.0, ends_at - started_at)
    final_period = duration / 6
    return "D" if current >= ends_at - final_period else "E"


def dungeon_keyboard(dungeon_id: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="\u2694\ufe0f \u0412\u043e\u0439\u0442\u0438",
                    callback_data=f"dungeon:join:{dungeon_id}",
                ),
                InlineKeyboardButton(
                    text="\U0001f465 \u0421\u043e\u0441\u0442\u0430\u0432",
                    callback_data=f"dungeon:members:{dungeon_id}",
                ),
            ],
            [
                InlineKeyboardButton(
                    text="\U0001f392 \u0421\u043d\u0430\u0440\u044f\u0436\u0435\u043d\u0438\u0435",
                    callback_data=f"dungeon:gear:{dungeon_id}",
                )
            ],
        ]
    )


def dungeon_card_text(difficulty: str, slots: int = 1) -> str:
    details = {
        "E": ("\u041e\u0431\u0443\u0447\u0430\u044e\u0449\u0438\u0439 \u0434\u0430\u043d\u0436", "\u041e\u0431\u0443\u0447\u0435\u043d\u0438\u0435", "\u0411\u0435\u0437\u043b\u0438\u043c\u0438\u0442\u043d\u043e", "\u041c\u0438\u043d\u0438\u043c\u0430\u043b\u044c\u043d\u0430\u044f"),
        "D": ("\u041b\u0451\u0433\u043a\u0438\u0439 \u0434\u0430\u043d\u0436", "\u041b\u0451\u0433\u043a\u0430\u044f", "\u0411\u0435\u0437\u043b\u0438\u043c\u0438\u0442\u043d\u043e", "\u041d\u0435\u0431\u043e\u043b\u044c\u0448\u0430\u044f"),
        "C": ("\u0421\u0440\u0435\u0434\u043d\u0438\u0439 \u0434\u0430\u043d\u0436", "\u0421\u0440\u0435\u0434\u043d\u044f\u044f", "5", "\u0425\u043e\u0440\u043e\u0448\u0430\u044f"),
        "B": ("\u0421\u043b\u043e\u0436\u043d\u044b\u0439 \u0434\u0430\u043d\u0436", "\u0421\u043b\u043e\u0436\u043d\u0430\u044f", "3", "\u041a\u0440\u0443\u0442\u0430\u044f"),
        "A": ("\u0425\u0430\u0440\u0434\u043a\u043e\u0440\u043d\u044b\u0439 \u0434\u0430\u043d\u0436", "\u0425\u0430\u0440\u0434\u043a\u043e\u0440", "1", "\u041b\u0443\u0447\u0448\u0430\u044f"),
    }
    title, name, lives, reward = details[difficulty]
    return (
        f"\U0001f3f0\u2728 <b>{title}</b> \u2728\U0001f3f0\n\n"
        f"\U0001f6e1 \u0421\u043b\u043e\u0436\u043d\u043e\u0441\u0442\u044c: <b>{name}</b>\n"
        f"\U0001f465 \u0418\u0433\u0440\u043e\u043a\u0438: <b>0/{slots}</b>\n"
        f"\u2764\ufe0f \u0416\u0438\u0437\u043d\u0438: <b>{lives}</b>\n"
        f"\U0001f381 \u041d\u0430\u0433\u0440\u0430\u0434\u0430: <b>{reward}</b>\n\n"
        "\u0412\u044b\u0431\u0435\u0440\u0438 \u0434\u0435\u0439\u0441\u0442\u0432\u0438\u0435:"
    )


async def known_groups() -> list[dict[str, Any]]:
    async with connect() as db:
        async with db.execute(
            "SELECT chat_id, chat_type, last_dungeon_at, last_permission_reminder_at FROM chats WHERE chat_type IN ('group', 'supergroup')"
        ) as cursor:
            rows = await cursor.fetchall()
    return [dict(row) for row in rows]


async def update_chat_timestamps(chat_id: int, **fields: float) -> None:
    allowed = {
        "last_dungeon_at",
        "last_permission_reminder_at",
        "last_permission_check_at",
    }
    updates = [(key, value) for key, value in fields.items() if key in allowed]
    if not updates:
        return

    sql = ", ".join(f"{key} = ?" for key, _ in updates)
    values = [value for _, value in updates]
    values.append(chat_id)

    async with transaction() as db:
        await db.execute(
            f"UPDATE chats SET {sql} WHERE chat_id = ?",
            values,
        )


GONE_CHATS: set[int] = set()


def _chat_is_gone(error: Exception) -> bool:
    text = str(error).lower()
    return any(
        marker in text
        for marker in ("chat not found", "bot was kicked", "bot is not a member", "chat was deleted")
    )


async def bot_is_admin(bot: Bot, chat_id: int) -> bool:
    if chat_id in GONE_CHATS:
        return False

    try:
        me = await bot.get_me()
        member = await bot.get_chat_member(chat_id=chat_id, user_id=me.id)
        status = str(getattr(member.status, "value", member.status)).lower()
        return status in {"administrator", "creator"}
    except Exception as error:
        if _chat_is_gone(error):
            # Бота выгнали: дальше стучаться бессмысленно и это засоряет лог.
            GONE_CHATS.add(chat_id)
            logger.info("Чат %s больше недоступен, пропускаю", chat_id)
            return False
        logger.info("Permission check failed for chat %s", chat_id, exc_info=True)
        return False


async def send_permission_reminder(bot: Bot, chat_id: int) -> bool:
    markup = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="\u2705 \u041f\u0440\u043e\u0432\u0435\u0440\u0438\u0442\u044c",
                    callback_data="dungeon:check_permissions",
                )
            ]
        ]
    )

    try:
        await bot.send_message(
            chat_id,
            "\u26a0\ufe0f \u042f \u043d\u0435 \u0438\u043c\u0435\u044e \u043f\u0440\u0430\u0432 \u0430\u0434\u043c\u0438\u043d\u0438\u0441\u0442\u0440\u0430\u0442\u043e\u0440\u0430, \u043d\u0435\u043a\u043e\u0442\u043e\u0440\u044b\u0435 \u0444\u0443\u043d\u043a\u0446\u0438\u0438 \u043d\u0435\u0434\u043e\u0441\u0442\u0443\u043f\u043d\u044b!\n\u041f\u043e\u0441\u043b\u0435 \u0434\u043e\u0431\u0430\u0432\u043b\u0435\u043d\u0438\u044f \u043d\u0430\u0436\u043c\u0438\u0442\u0435 \u043a\u043d\u043e\u043f\u043a\u0443 \u043f\u0440\u043e\u0432\u0435\u0440\u043a\u0438.",
            reply_markup=markup,
        )
        await update_chat_timestamps(chat_id, last_permission_reminder_at=now())
        return True
    except (TelegramForbiddenError, TelegramBadRequest, TelegramNetworkError) as error:
        if _chat_is_gone(error):
            GONE_CHATS.add(chat_id)
        logger.info("Could not send permission reminder to %s", chat_id)
    except Exception:
        logger.exception("Reminder error in chat %s", chat_id)
    return False


async def spawn_dungeon(bot: Bot, chat_id: int, difficulty: str) -> bool:
    try:
        dungeon_id = await create_lobby(
            chat_id=chat_id,
            creator_id=0,
            difficulty=difficulty,
            slots=1,
            lifetime_seconds=DUNGEON_LOBBY_SECONDS,
        )
        sent = await bot.send_message(
            chat_id=chat_id,
            text=dungeon_card_text(difficulty, slots=1),
            reply_markup=dungeon_keyboard(dungeon_id),
        )
        await set_lobby_message(dungeon_id, sent.message_id)
        await update_chat_timestamps(chat_id, last_dungeon_at=now())
        return True
    except Exception as error:
        if _chat_is_gone(error):
            GONE_CHATS.add(chat_id)
        logger.exception("Dungeon spawn failed in chat %s", chat_id)
        return False


async def process_group(bot: Bot, group: dict[str, Any]) -> None:
    chat_id = safe_int(group.get("chat_id"))
    if chat_id in GONE_CHATS:
        return

    current = now()

    admin = await bot_is_admin(bot, chat_id)
    await update_chat_timestamps(chat_id, last_permission_check_at=current)

    if not admin:
        previous = safe_float(group.get("last_permission_reminder_at", 0))
        if current - previous >= PERMISSION_REMINDER_INTERVAL:
            await send_permission_reminder(bot, chat_id)
        return

    try:
        members = await bot.get_chat_member_count(chat_id)
    except Exception as error:
        if _chat_is_gone(error):
            GONE_CHATS.add(chat_id)
        logger.info("Member count failed for chat %s", chat_id, exc_info=True)
        return

    if members <= 30:
        return

    last_dungeon = safe_float(group.get("last_dungeon_at", 0))
    started, ends = await get_training_window()

    if ends > current:
        interval = random.randint(TRAINING_SPAWN_MIN_SECONDS, TRAINING_SPAWN_MAX_SECONDS)
        if current - last_dungeon < interval:
            return
        difficulty = choose_training_difficulty(started, ends)
    else:
        interval = spawn_interval_for_members(members)
        if current - last_dungeon < interval:
            return
        difficulty = choose_normal_difficulty()

    await spawn_dungeon(bot, chat_id, difficulty)


async def close_expired_cards(bot: Bot, runs: list[dict[str, Any]]) -> int:
    """Переписывает карточки закрытых лобби: кнопка «Войти» больше не работает.

    Без этого в чатах копятся карточки с живыми на вид кнопками, и люди
    читают алерт «Лобби уже закрыто» как поломку данжа.
    """
    edited = 0
    for run in runs:
        chat_id = safe_int(run.get("chat_id"))
        message_id = safe_int(run.get("message_id"))
        difficulty = str(run.get("difficulty") or "").upper()
        if not chat_id or not message_id or difficulty not in DUNGEONS:
            continue

        cfg = DUNGEONS[difficulty]
        try:
            await bot.edit_message_text(
                chat_id=chat_id,
                message_id=message_id,
                text=(
                    f"\U0001f3f0 <b>{cfg.title} [{cfg.code}]</b>\n\n"
                    "\u231b \u0412\u0440\u0435\u043c\u044f \u043f\u043e\u0434\u0437\u0435\u043c\u0435\u043b\u044c\u044f \u0438\u0441\u0442\u0435\u043a\u043b\u043e: \u0437\u0430\u0431\u0435\u0433 \u0437\u0430\u043a\u0440\u044b\u0442.\n"
                    "\u0421\u043b\u0435\u0434\u0443\u044e\u0449\u0438\u0439 \u0434\u0430\u043d\u0436 \u043f\u0440\u0438\u0434\u0451\u0442 \u0441\u0430\u043c."
                ),
                reply_markup=None,
            )
            edited += 1
        except TelegramBadRequest:
            # Сообщение удалили или оно уже переписано — это нормально.
            continue
        except (TelegramForbiddenError, TelegramNetworkError) as error:
            if _chat_is_gone(error):
                GONE_CHATS.add(chat_id)
            continue

    if edited:
        logger.info("Карточки закрытых лобби обновлены: %s", edited)
    return edited


async def scheduler_loop(bot: Bot) -> None:
    last_audit = 0.0

    while True:
        try:
            current = now()
            if current - last_audit >= GROUP_AUDIT_INTERVAL:
                last_audit = current

            closed = await remove_expired_lobbies()
            if closed:
                await close_expired_cards(bot, closed)
            groups = await known_groups()
            for group in groups:
                await process_group(bot, group)
                await asyncio.sleep(0)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Scheduler iteration failed")

        await asyncio.sleep(30)


def start_scheduler(bot: Bot) -> asyncio.Task:
    global _scheduler_task
    if _scheduler_task is None or _scheduler_task.done():
        _scheduler_task = asyncio.create_task(
            scheduler_loop(bot),
            name="dungeon_scheduler",
        )
    return _scheduler_task


async def stop_scheduler() -> None:
    global _scheduler_task
    if _scheduler_task is None:
        return

    _scheduler_task.cancel()
    try:
        await _scheduler_task
    except asyncio.CancelledError:
        pass
    _scheduler_task = None
