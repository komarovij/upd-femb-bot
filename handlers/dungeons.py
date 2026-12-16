# -*- coding: utf-8 -*-
from __future__ import annotations

import logging
import random
import re
import time

from aiogram import F, Router
from aiogram.enums import ChatType
from aiogram.filters import CommandStart
from aiogram.types import (
    CallbackQuery,
    ChatMemberUpdated,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    WebAppInfo,
)

import config
from config import SUPER_ADMIN_ID
from database import connect, ensure_user, now, transaction
from dungeon.constants import DUNGEON_LOBBY_SECONDS, DUNGEONS
from dungeon.scheduler import bot_is_admin, update_chat_timestamps
from dungeon.service import (
    AlreadyJoined,
    DungeonNotFound,
    LobbyClosed,
    LobbyFull,
    create_lobby,
    join_lobby,
    lobby_members,
    set_lobby_message,
)
from utils import answer_callback, esc, safe_int

router = Router()
logger = logging.getLogger("femboy_bot.dungeons")

DUNGEON_WEIGHTS = {
    "D": 15,
    "C": 45,
    "B": 25,
    "A": 15,
}


def _webapp_url() -> str:
    return str(getattr(config, "WEBAPP_URL", "") or "").strip().rstrip("/")


def _launch_url(dungeon_id: str) -> str:
    base = _webapp_url()
    if base.endswith("/dungeon"):
        base = base[: -len("/dungeon")]
    return f"{base}/dungeon?dungeon_id={dungeon_id}" if base else ""


def dungeon_keyboard(
    dungeon_id: str,
    *,
    bot_username: str = "",
    status: str = "lobby",
) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = [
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

    if bot_username and _webapp_url() and status in {"lobby", "ready"}:
        rows.append(
            [
                InlineKeyboardButton(
                    text="\U0001f3ae \u041e\u0442\u043a\u0440\u044b\u0442\u044c Mini App",
                    url=f"https://t.me/{bot_username}?start=dungeon_{dungeon_id}",
                )
            ]
        )

    return InlineKeyboardMarkup(inline_keyboard=rows)


def private_launch_keyboard(dungeon_id: str) -> InlineKeyboardMarkup | None:
    url = _launch_url(dungeon_id)
    if not url:
        return None
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="\U0001f3ae \u0412\u043e\u0439\u0442\u0438 \u0432 \u043f\u043e\u0434\u0437\u0435\u043c\u0435\u043b\u044c\u0435",
                    web_app=WebAppInfo(url=url),
                )
            ]
        ]
    )


def dungeon_card_text(
    difficulty: str,
    members: int = 0,
    slots: int = 1,
) -> str:
    cfg = DUNGEONS[difficulty]
    lives = (
        "\u0411\u0435\u0437\u043b\u0438\u043c\u0438\u0442\u043d\u043e"
        if cfg.lives == 0
        else str(cfg.lives)
    )
    rewards = {
        "E": "\u041c\u0438\u043d\u0438\u043c\u0430\u043b\u044c\u043d\u0430\u044f",
        "D": "\u041d\u0435\u0431\u043e\u043b\u044c\u0448\u0430\u044f",
        "C": "\u0425\u043e\u0440\u043e\u0448\u0430\u044f",
        "B": "\u041a\u0440\u0443\u0442\u0430\u044f",
        "A": "\u041b\u0443\u0447\u0448\u0430\u044f",
    }

    return (
        f"\U0001f3f0\u2728 <b>{esc(cfg.title)} [{cfg.code}]</b> \u2728\U0001f3f0\n\n"
        f"\U0001f6e1 \u0421\u043b\u043e\u0436\u043d\u043e\u0441\u0442\u044c: <b>{esc(cfg.difficulty)}</b>\n"
        f"\U0001f465 \u0418\u0433\u0440\u043e\u043a\u0438: <b>{members}/{slots}</b>\n"
        f"\u2764\ufe0f \u0416\u0438\u0437\u043d\u0438: <b>{lives}</b>\n"
        f"\U0001f381 \u041d\u0430\u0433\u0440\u0430\u0434\u0430: <b>{esc(rewards[difficulty])}</b>\n\n"
        "\u0412\u044b\u0431\u0435\u0440\u0438 \u0434\u0435\u0439\u0441\u0442\u0432\u0438\u0435:"
    )


async def ensure_chat_registered(chat_id: int, chat_type: str) -> None:
    if chat_type not in {"group", "supergroup"}:
        return
    async with transaction() as db:
        await db.execute(
            """
            INSERT INTO chats(chat_id, chat_type, last_activity)
            VALUES (?, ?, ?)
            ON CONFLICT(chat_id)
            DO UPDATE SET chat_type = excluded.chat_type,
                          last_activity = excluded.last_activity
            """,
            (chat_id, chat_type, now()),
        )


async def post_dungeon(
    message: Message,
    difficulty: str,
    *,
    slots: int = 1,
) -> str | None:
    difficulty = difficulty.upper().strip()
    if difficulty not in DUNGEONS:
        return None

    slots = max(1, min(4, slots))
    dungeon_id = await create_lobby(
        chat_id=message.chat.id,
        creator_id=0,
        difficulty=difficulty,
        slots=slots,
        lifetime_seconds=DUNGEON_LOBBY_SECONDS,
    )

    me = await message.bot.get_me()
    bot_username = me.username or ""

    try:
        sent = await message.answer(
            dungeon_card_text(difficulty, members=0, slots=slots),
            reply_markup=dungeon_keyboard(
                dungeon_id,
                bot_username=bot_username,
            ),
        )
    except Exception:
        logger.exception("Failed to post dungeon card")
        return None

    await set_lobby_message(dungeon_id, sent.message_id)
    await update_chat_timestamps(message.chat.id, last_dungeon_at=now())
    return dungeon_id


@router.my_chat_member()
async def track_bot_membership(event: ChatMemberUpdated) -> None:
    chat_type = str(getattr(event.chat.type, "value", event.chat.type)).lower()
    await ensure_chat_registered(event.chat.id, chat_type)


@router.message(
    CommandStart(),
    lambda message: bool(
        message.text
        and len(message.text.split(maxsplit=1)) > 1
        and message.text.split(maxsplit=1)[1].strip().lower().startswith("dungeon_")
    ),
)
async def start_dungeon_deeplink(message: Message) -> None:
    user = message.from_user
    await ensure_user(user.id, user.username or user.full_name)

    arg = message.text.split(maxsplit=1)[1].strip()
    dungeon_id = arg[8:].strip().lower()

    if not re.fullmatch(r"[a-f0-9]{16}", dungeon_id):
        await message.answer("\u274c \u041d\u0435\u043a\u043e\u0440\u0440\u0435\u043a\u0442\u043d\u0430\u044f \u0441\u0441\u044b\u043b\u043a\u0430 \u043d\u0430 \u043f\u043e\u0434\u0437\u0435\u043c\u0435\u043b\u044c\u0435.")
        return

    try:
        await join_lobby(dungeon_id, user.id)
    except AlreadyJoined:
        pass
    except (DungeonNotFound, LobbyClosed):
        await message.answer("\u23f3 \u041b\u043e\u0431\u0431\u0438 \u044d\u0442\u043e\u0433\u043e \u043f\u043e\u0434\u0437\u0435\u043c\u0435\u043b\u044c\u044f \u0443\u0436\u0435 \u0437\u0430\u043a\u0440\u044b\u0442\u043e.")
        return
    except LobbyFull:
        await message.answer("\U0001f494 \u0412 \u044d\u0442\u043e\u043c \u043f\u043e\u0434\u0437\u0435\u043c\u0435\u043b\u044c\u0435 \u0443\u0436\u0435 \u043d\u0435\u0442 \u0441\u0432\u043e\u0431\u043e\u0434\u043d\u044b\u0445 \u043c\u0435\u0441\u0442.")
        return

    markup = private_launch_keyboard(dungeon_id)
    if not markup:
        await message.answer(
            "\u2699\ufe0f <code>WEBAPP_URL</code> \u043f\u043e\u043a\u0430 \u043d\u0435 \u043d\u0430\u0441\u0442\u0440\u043e\u0435\u043d \u043d\u0430 \u0441\u0435\u0440\u0432\u0435\u0440\u0435."
        )
        return

    await message.answer(
        "\U0001f3f0\u2728 <b>\u041f\u0420\u041e\u0425\u041e\u0414 \u0412 \u041f\u041e\u0414\u0417\u0415\u041c\u0415\u041b\u042c\u0415 \u041e\u0422\u041a\u0420\u042b\u0422!</b>\n\n"
        "\u041d\u0430\u0436\u043c\u0438 \u043a\u043d\u043e\u043f\u043a\u0443 \u043d\u0438\u0436\u0435, \u0447\u0442\u043e\u0431\u044b \u0437\u0430\u043f\u0443\u0441\u0442\u0438\u0442\u044c Mini App:",
        reply_markup=markup,
    )


@router.callback_query(F.data.startswith("dungeon:join:"))
async def dungeon_join_callback(callback: CallbackQuery) -> None:
    dungeon_id = (callback.data or "").removeprefix("dungeon:join:")
    if not re.fullmatch(r"[a-f0-9]{16}", dungeon_id):
        await answer_callback(callback, "\u041d\u0435\u043a\u043e\u0440\u0440\u0435\u043a\u0442\u043d\u044b\u0439 \u0434\u0430\u043d\u0436", alert=True)
        return

    user = callback.from_user
    await ensure_user(user.id, user.username or user.full_name)

    already_in = False
    try:
        count, slots, status = await join_lobby(dungeon_id, user.id)
    except AlreadyJoined:
        already_in = True
        async with connect() as db:
            async with db.execute(
                "SELECT difficulty, slots, status FROM dungeon_runs WHERE dungeon_id = ?",
                (dungeon_id,),
            ) as cursor:
                run = await cursor.fetchone()
        members = await lobby_members(dungeon_id)
        count = len([m for m in members if safe_int(m["user_id"]) > 0])
        slots = safe_int(run["slots"] if run else 1, 1)
        status = str(run["status"] if run else "lobby")
    except DungeonNotFound:
        await answer_callback(callback, "\u0414\u0430\u043d\u0436 \u043d\u0435 \u043d\u0430\u0439\u0434\u0435\u043d", alert=True)
        return
    except LobbyClosed:
        await answer_callback(callback, "\u041b\u043e\u0431\u0431\u0438 \u0443\u0436\u0435 \u0437\u0430\u043a\u0440\u044b\u0442\u043e", alert=True)
        return
    except LobbyFull:
        await answer_callback(callback, "\u0412 \u043b\u043e\u0431\u0431\u0438 \u043d\u0435\u0442 \u0441\u0432\u043e\u0431\u043e\u0434\u043d\u044b\u0445 \u043c\u0435\u0441\u0442", alert=True)
        return

    async with connect() as db:
        async with db.execute(
            "SELECT difficulty FROM dungeon_runs WHERE dungeon_id = ?",
            (dungeon_id,),
        ) as cursor:
            row = await cursor.fetchone()

    difficulty = str(row["difficulty"] if row else "C")
    me = await callback.bot.get_me()
    bot_username = me.username or ""

    if not already_in:
        try:
            await callback.message.edit_text(
                dungeon_card_text(difficulty, members=count, slots=slots),
                reply_markup=dungeon_keyboard(
                    dungeon_id,
                    bot_username=bot_username,
                    status=status,
                ),
            )
        except Exception:
            logger.exception("Failed to edit dungeon card")

    launch_markup = private_launch_keyboard(dungeon_id)
    if launch_markup:
        if callback.message.chat.type == ChatType.PRIVATE:
            await callback.message.answer(
                "\u2694\ufe0f \u0417\u0430\u043f\u0443\u0441\u043a\u0430\u0439 \u043f\u043e\u0434\u0437\u0435\u043c\u0435\u043b\u044c\u0435:",
                reply_markup=launch_markup,
            )
            await answer_callback(callback)
            return

        try:
            await callback.bot.send_message(
                chat_id=user.id,
                text=(
                    f"\U0001f3f0\u2728 <b>\u0422\u044b \u0432\u043e\u0448\u0451\u043b \u0432 \u043f\u043e\u0434\u0437\u0435\u043c\u0435\u043b\u044c\u0435 [{difficulty}]!</b>\n"
                    "\u041d\u0430\u0436\u043c\u0438 \u043a\u043d\u043e\u043f\u043a\u0443 \u043d\u0438\u0436\u0435, \u0447\u0442\u043e\u0431\u044b \u043e\u0442\u043a\u0440\u044b\u0442\u044c \u0438\u0433\u0440\u0443:"
                ),
                reply_markup=launch_markup,
            )
            await answer_callback(
                callback,
                "\u0422\u044b \u0432 \u043b\u043e\u0431\u0431\u0438! \u041a\u043d\u043e\u043f\u043a\u0430 \u0437\u0430\u043f\u0443\u0441\u043a\u0430 \u043e\u0442\u043f\u0440\u0430\u0432\u043b\u0435\u043d\u0430 \u0432 \u041b\u0421 \U0001f48c",
                alert=True,
            )
        except Exception:
            await answer_callback(
                callback,
                "\u0422\u044b \u0432 \u043b\u043e\u0431\u0431\u0438! \u041d\u0430\u0436\u043c\u0438 \u00ab\u041e\u0442\u043a\u0440\u044b\u0442\u044c Mini App\u00bb \u043f\u043e\u0434 \u043a\u0430\u0440\u0442\u043e\u0447\u043a\u043e\u0439.",
                alert=True,
            )
    else:
        await answer_callback(
            callback,
            "\u0422\u044b \u0432\u043e\u0448\u0451\u043b \u0432 \u043b\u043e\u0431\u0431\u0438! WEBAPP_URL \u0435\u0449\u0451 \u043d\u0435 \u0437\u0430\u0434\u0430\u043d.",
            alert=True,
        )


MEMBERS_COOLDOWN_SECONDS = 10.0
_members_shown_at: dict[tuple[int, str], float] = {}


@router.callback_query(F.data.startswith("dungeon:members:"))
async def dungeon_members_callback(callback: CallbackQuery) -> None:
    dungeon_id = (callback.data or "").removeprefix("dungeon:members:")

    key = (callback.from_user.id, dungeon_id)
    shown_at = _members_shown_at.get(key, 0.0)
    if time.time() - shown_at < MEMBERS_COOLDOWN_SECONDS:
        await answer_callback(callback, "\u0421\u043e\u0441\u0442\u0430\u0432 \u0443\u0436\u0435 \u0432\u044b\u0448\u0435")
        return

    _members_shown_at[key] = time.time()
    rows = await lobby_members(dungeon_id)
    real_rows = [r for r in rows if safe_int(r["user_id"]) > 0]

    if not real_rows:
        await answer_callback(callback, "\u0412 \u043b\u043e\u0431\u0431\u0438 \u043f\u043e\u043a\u0430 \u043d\u0438\u043a\u043e\u0433\u043e \u043d\u0435\u0442", alert=True)
        return

    lines = ["\U0001f465\u2728 <b>\u0421\u041e\u0421\u0422\u0410\u0412 \u041b\u041e\u0411\u0411\u0418</b> \u2728\U0001f465", ""]
    for index, row in enumerate(real_rows, 1):
        username = str(row["username"] or f"\u0418\u0433\u0440\u043e\u043a {row['user_id']}").lstrip("@")
        lines.append(f"{index}. {esc(username)}")

    await answer_callback(callback)
    await callback.message.answer("\n".join(lines))


@router.callback_query(F.data.startswith("dungeon:gear:"))
async def dungeon_gear_callback(callback: CallbackQuery) -> None:
    user_id = callback.from_user.id
    async with connect() as db:
        async with db.execute(
            """
            SELECT artifact_type, COALESCE(SUM(amount), 0) AS total
            FROM artifacts
            WHERE user_id = ? AND amount > 0
            GROUP BY artifact_type
            """,
            (user_id,),
        ) as cursor:
            rows = await cursor.fetchall()

    counts = {str(r["artifact_type"]): safe_int(r["total"]) for r in rows}
    blades = counts.get("blade", 0)
    armor = counts.get("armor", 0)
    shields = counts.get("shield", 0)

    await answer_callback(
        callback,
        f"\U0001f392 \u0422\u0432\u043e\u0451 \u0441\u043d\u0430\u0440\u044f\u0436\u0435\u043d\u0438\u0435:\n"
        f"\U0001f5e1 \u041a\u043b\u0438\u043d\u043a\u0438: {blades} | \U0001f6e1 \u0411\u0440\u043e\u043d\u044f: {armor} | \U0001f530 \u0429\u0438\u0442\u044b: {shields}\n"
        "\u041a\u043b\u0430\u0441\u0441 \u0438 \u043e\u0440\u0443\u0436\u0438\u0435 \u0432\u044b\u0431\u0438\u0440\u0430\u044e\u0442\u0441\u044f \u0432 Mini App!",
        alert=True,
    )


@router.callback_query(F.data == "dungeon:check_permissions")
async def check_permissions_callback(callback: CallbackQuery) -> None:
    chat_id = callback.message.chat.id
    chat_type = str(getattr(callback.message.chat.type, "value", callback.message.chat.type)).lower()
    await ensure_chat_registered(chat_id, chat_type)

    admin = await bot_is_admin(callback.bot, chat_id)
    await update_chat_timestamps(chat_id, last_permission_check_at=now())

    if not admin:
        await answer_callback(
            callback,
            "\u26a0\ufe0f \u041f\u0440\u0430\u0432 \u0430\u0434\u043c\u0438\u043d\u0438\u0441\u0442\u0440\u0430\u0442\u043e\u0440\u0430 \u0432\u0441\u0451 \u0435\u0449\u0451 \u043d\u0435\u0442! \u0412\u044b\u0434\u0430\u0439\u0442\u0435 \u0438\u0445 \u0438 \u043d\u0430\u0436\u043c\u0438\u0442\u0435 \u00ab\u041f\u0440\u043e\u0432\u0435\u0440\u0438\u0442\u044c\u00bb.",
            alert=True,
        )
        return

    try:
        members = await callback.bot.get_chat_member_count(chat_id)
    except Exception:
        members = 0

    if members > 30:
        msg = (
            "\u2705\u2728 <b>\u041f\u0440\u0430\u0432\u0430 \u0430\u0434\u043c\u0438\u043d\u0438\u0441\u0442\u0440\u0430\u0442\u043e\u0440\u0430 \u043f\u043e\u0434\u0442\u0432\u0435\u0440\u0436\u0434\u0435\u043d\u044b!</b>\n"
            f"\U0001f465 \u0423\u0447\u0430\u0441\u0442\u043d\u0438\u043a\u043e\u0432: <b>{members}</b> \u2014 \u043f\u043e\u0434\u0437\u0435\u043c\u0435\u043b\u044c\u044f, \u0441\u0443\u043d\u0434\u0443\u043a\u0438 \u0438 \u0438\u0432\u0435\u043d\u0442\u044b \u0430\u043a\u0442\u0438\u0432\u043d\u044b!"
        )
    else:
        msg = (
            "\u2705 <b>\u041f\u0440\u0430\u0432\u0430 \u0430\u0434\u043c\u0438\u043d\u0438\u0441\u0442\u0440\u0430\u0442\u043e\u0440\u0430 \u043f\u043e\u043b\u0443\u0447\u0435\u043d\u044b!</b>\n"
            f"\u2139\ufe0f \u0423\u0447\u0430\u0441\u0442\u043d\u0438\u043a\u043e\u0432 \u0441\u0435\u0439\u0447\u0430\u0441 <b>{members}</b> (\u0434\u043b\u044f \u043f\u043e\u0434\u0437\u0435\u043c\u0435\u043b\u0438\u0439 \u043d\u0443\u0436\u043d\u043e \u0431\u043e\u043b\u0435\u0435 30)."
        )

    try:
        await callback.message.edit_text(msg)
    except Exception:
        await callback.message.answer(msg)
    await answer_callback(callback, "\u041f\u0440\u0430\u0432\u0430 \u043f\u043e\u0434\u0442\u0432\u0435\u0440\u0436\u0434\u0435\u043d\u044b!")


@router.message(
    lambda message: (
        message.from_user
        and message.from_user.id == SUPER_ADMIN_ID
        and message.text
        and re.fullmatch(r"/?\u0431\u043e\u0442\s+\+\u0434\u0430\u043d\u0436\s+[ABCDE]", message.text.strip(), re.IGNORECASE)
    )
)
async def admin_spawn_dungeon(message: Message) -> None:
    difficulty = message.text.strip().split()[-1].upper()
    dungeon_id = await post_dungeon(message, difficulty, slots=1)

    if dungeon_id is None:
        await message.answer("\u041d\u0435 \u0443\u0434\u0430\u043b\u043e\u0441\u044c \u0441\u043e\u0437\u0434\u0430\u0442\u044c \u0434\u0430\u043d\u0436.")
        return

    await message.answer(
        f"\u2705 \u0421\u043e\u0437\u0434\u0430\u043d \u0434\u0430\u043d\u0436 \u0441\u043b\u043e\u0436\u043d\u043e\u0441\u0442\u0438 <b>{difficulty}</b>."
    )


@router.message(
    lambda message: (
        message.from_user
        and message.from_user.id == SUPER_ADMIN_ID
        and message.text
        and re.fullmatch(
            r"/?\u0431\u043e\u0442\s+[+-]\u043c\u0430\u0441\u0441\s+\u043e\u0431\u0443\u0447\u0435\u043d\u0438\u0435(?:\s+\d+(?:\.\d+)?)?",
            message.text.strip(),
            re.IGNORECASE,
        )
    )
)
async def admin_training_mode(message: Message) -> None:
    parts = message.text.strip().split()
    operation = parts[1].lower()

    if operation == "-\u043c\u0430\u0441\u0441":
        async with transaction() as db:
            await db.execute(
                """
                INSERT INTO settings(key, value)
                VALUES ('dungeon_training_started', '0'),
                       ('dungeon_training_until', '0')
                ON CONFLICT(key)
                DO UPDATE SET value = '0'
                """
            )
        await message.answer("\u2705 \u041c\u0430\u0441\u0441\u043e\u0432\u043e\u0435 \u043e\u0431\u0443\u0447\u0435\u043d\u0438\u0435 \u0432\u044b\u043a\u043b\u044e\u0447\u0435\u043d\u043e.")
        return

    if len(parts) != 4:
        await message.answer(
            "\u0423\u043a\u0430\u0436\u0438 \u0434\u043b\u0438\u0442\u0435\u043b\u044c\u043d\u043e\u0441\u0442\u044c \u0432 \u0447\u0430\u0441\u0430\u0445: "
            "<code>/\u0431\u043e\u0442 +\u043c\u0430\u0441\u0441 \u043e\u0431\u0443\u0447\u0435\u043d\u0438\u0435 2</code>"
        )
        return

    try:
        hours = float(parts[3])
    except ValueError:
        await message.answer("\u041d\u0435\u043a\u043e\u0440\u0440\u0435\u043a\u0442\u043d\u043e\u0435 \u0432\u0440\u0435\u043c\u044f.")
        return

    if hours <= 0:
        await message.answer("\u0412\u0440\u0435\u043c\u044f \u0434\u043e\u043b\u0436\u043d\u043e \u0431\u044b\u0442\u044c \u0431\u043e\u043b\u044c\u0448\u0435 \u043d\u0443\u043b\u044f.")
        return

    started_at = now()
    training_until = started_at + hours * 3600
    async with transaction() as db:
        await db.execute(
            """
            INSERT INTO settings(key, value)
            VALUES ('dungeon_training_started', ?),
                   ('dungeon_training_until', ?)
            ON CONFLICT(key)
            DO UPDATE SET value = excluded.value
            """,
            (str(started_at), str(training_until)),
        )

    await message.answer(
        f"\U0001f393 \u041c\u0430\u0441\u0441\u043e\u0432\u043e\u0435 \u043e\u0431\u0443\u0447\u0435\u043d\u0438\u0435 \u0432\u043a\u043b\u044e\u0447\u0435\u043d\u043e \u043d\u0430 <b>{hours:g} \u0447.</b>"
    )


def choose_random_difficulty() -> str:
    difficulties = list(DUNGEON_WEIGHTS)
    weights = list(DUNGEON_WEIGHTS.values())
    return random.choices(difficulties, weights=weights, k=1)[0]
