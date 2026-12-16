from __future__ import annotations

import asyncio
import json
import logging
import re
from typing import Optional

from aiogram import Bot, Router
from aiogram.types import CallbackQuery, ChatPermissions, Message

from config import SECRET_MODERATOR_IDS
from database import connect, now, transaction
from utils import command_is, esc, find_user_by_username, format_date

router = Router()
logger = logging.getLogger("femboy_bot.secret")

DURATION_RE = re.compile(r"^(\d+)([smhdw])?$", re.IGNORECASE)
UNIT_SECONDS = {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}
MAX_MUTE_SECONDS = 365 * 86400
ALL_WORDS = {"all", "\u0432\u0441\u0435", "\u0432\u0441\u0451"}
DEFAULT_ALL_MUTE_SECONDS = 300
RESTORE_POLL_SECONDS = 20

SILENT_PERMISSIONS = {
    "can_send_messages": False,
    "can_send_audios": False,
    "can_send_documents": False,
    "can_send_photos": False,
    "can_send_videos": False,
    "can_send_video_notes": False,
    "can_send_voice_notes": False,
    "can_send_polls": False,
    "can_send_other_messages": False,
    "can_add_web_page_previews": False,
}

CONFIRM_TTL = 20
NOT_MUTED_CACHE_TTL = 30
NOTICE_INTERVAL = 600

_not_muted_cache: dict[int, float] = {}
_notice_sent: dict[int, float] = {}


def is_secret_moderator(user_id: int) -> bool:
    return user_id in SECRET_MODERATOR_IDS


def parse_duration(raw: str) -> Optional[int]:
    match = DURATION_RE.match(raw.strip())
    if not match:
        return None

    amount = int(match.group(1))
    unit = (match.group(2) or "m").lower()
    seconds = amount * UNIT_SECONDS[unit]

    if seconds <= 0 or seconds > MAX_MUTE_SECONDS:
        return None

    return seconds


def format_duration(seconds: int) -> str:
    for unit, size in (("д", 86400), ("ч", 3600), ("м", 60)):
        if seconds >= size and seconds % size == 0:
            return f"{seconds // size} {unit}"
    return f"{seconds} с"


async def mute_until(user_id: int) -> float:
    if is_secret_moderator(user_id):
        return 0.0

    cached = _not_muted_cache.get(user_id)
    if cached is not None and cached > now():
        return 0.0

    async with connect() as db:
        async with db.execute(
            "SELECT muted_until FROM mutes WHERE user_id = ?",
            (user_id,),
        ) as cursor:
            row = await cursor.fetchone()

    until = float(row["muted_until"] or 0) if row else 0.0

    if until > now():
        _not_muted_cache.pop(user_id, None)
        return until

    _not_muted_cache[user_id] = now() + NOT_MUTED_CACHE_TTL
    return 0.0


async def set_mute(
    user_id: int,
    seconds: int,
    reason: str,
    by: int,
) -> float:
    until = now() + seconds

    async with transaction() as db:
        await db.execute(
            """
            INSERT INTO mutes (user_id, muted_until, reason, muted_by, created_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                muted_until = excluded.muted_until,
                reason = excluded.reason,
                muted_by = excluded.muted_by,
                created_at = excluded.created_at
            """,
            (user_id, until, reason, by, now()),
        )

    _not_muted_cache.pop(user_id, None)
    return until


async def clear_mute(user_id: int) -> bool:
    async with transaction() as db:
        result = await db.execute(
            "DELETE FROM mutes WHERE user_id = ?",
            (user_id,),
        )

    _not_muted_cache.pop(user_id, None)
    return result.rowcount > 0


async def notify_muted(event: Message | CallbackQuery, until: float) -> None:
    user = event.from_user
    if user is None:
        return

    last = _notice_sent.get(user.id, 0.0)
    if now() - last < NOTICE_INTERVAL:
        return

    _notice_sent[user.id] = now()

    text = (
        "\U0001f6ab \u0414\u043e\u0441\u0442\u0443\u043f \u043a \u0431\u043e\u0442\u0443 "
        f"\u043e\u0433\u0440\u0430\u043d\u0438\u0447\u0435\u043d \u0434\u043e "
        f"<b>{format_date(until)}</b>."
    )

    try:
        if isinstance(event, CallbackQuery):
            await event.answer(
                "\U0001f6ab \u0414\u043e\u0441\u0442\u0443\u043f \u043e\u0433\u0440\u0430\u043d\u0438\u0447\u0435\u043d",
                show_alert=True,
            )
        else:
            await event.answer(text)
    except Exception:
        logger.debug("Не удалось предупредить замьюченного", exc_info=True)


async def _answer_and_forget(message: Message, text: str) -> None:
    try:
        sent = await message.answer(text)
    except Exception:
        logger.warning("Не удалось ответить на скрытую команду", exc_info=True)
        return

    async def _delete() -> None:
        await asyncio.sleep(CONFIRM_TTL)
        try:
            await sent.delete()
        except Exception:
            pass

    asyncio.create_task(_delete())


async def _drop_command(message: Message) -> None:
    if message.chat.type not in {"group", "supergroup"}:
        return

    try:
        await message.delete()
    except Exception:
        logger.debug("Не удалось удалить сообщение с командой", exc_info=True)


async def _lock_chat_permissions(bot: Bot, chat_id: int, seconds: int) -> bool:
    previous = ""

    try:
        chat = await bot.get_chat(chat_id)
        permissions = getattr(chat, "permissions", None)
        if permissions is not None:
            previous = json.dumps(permissions.model_dump(exclude_none=True))
    except Exception:
        logger.info("Не удалось прочитать права чата %s", chat_id, exc_info=True)

    try:
        await bot.set_chat_permissions(
            chat_id=chat_id,
            permissions=ChatPermissions(**SILENT_PERMISSIONS),
        )
    except Exception as error:
        logger.info("Чат %s: тишина не включилась (%s)", chat_id, error)
        return False

    async with transaction() as db:
        await db.execute(
            """
            INSERT INTO chat_permission_locks (chat_id, previous, restore_at, created_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(chat_id) DO UPDATE SET
                restore_at = excluded.restore_at
            """,
            (chat_id, previous, now() + seconds, now()),
        )

    return True


async def _unlock_chat_permissions(bot: Bot, chat_id: int, previous: str = "") -> bool:
    payload: dict = {}

    if previous:
        try:
            payload = json.loads(previous)
        except ValueError:
            payload = {}

    if not payload:
        payload = {
            key: True
            for key in SILENT_PERMISSIONS
        }

    try:
        await bot.set_chat_permissions(
            chat_id=chat_id,
            permissions=ChatPermissions(**payload),
        )
    except Exception as error:
        logger.info("Чат %s: права не вернулись (%s)", chat_id, error)
        return False

    async with transaction() as db:
        await db.execute(
            "DELETE FROM chat_permission_locks WHERE chat_id = ?",
            (chat_id,),
        )

    return True


async def permission_restore_worker(bot: Bot) -> None:
    while True:
        try:
            async with connect() as db:
                async with db.execute(
                    "SELECT chat_id, previous FROM chat_permission_locks WHERE restore_at <= ?",
                    (now(),),
                ) as cursor:
                    rows = await cursor.fetchall()

            for row in rows:
                await _unlock_chat_permissions(bot, int(row["chat_id"]), row["previous"])
        except Exception:
            logger.exception("Ошибка возврата прав в чатах")

        await asyncio.sleep(RESTORE_POLL_SECONDS)


async def _all_target_chats(message: Message) -> list[int]:
    if message.chat.type in {"group", "supergroup"}:
        return [message.chat.id]
    return await _known_group_ids()


async def _handle_all(
    message: Message,
    command: str,
    tokens: list[str],
) -> None:
    _, duration, reason = _extract_target(tokens)
    chat_ids = await _all_target_chats(message)

    if not chat_ids:
        await _answer_and_forget(message, "\u26a0\ufe0f \u041d\u0435 \u043d\u0430\u0448\u0451\u043b \u0433\u0440\u0443\u043f\u043f\u044b.")
        return

    if command == "unmute":
        done = 0
        for chat_id in chat_ids:
            async with connect() as db:
                async with db.execute(
                    "SELECT previous FROM chat_permission_locks WHERE chat_id = ?",
                    (chat_id,),
                ) as cursor:
                    row = await cursor.fetchone()
            if await _unlock_chat_permissions(message.bot, chat_id, row["previous"] if row else ""):
                done += 1
        await _answer_and_forget(
            message,
            f"\U0001f513 \u0413\u043e\u043b\u043e\u0441 \u0432\u0435\u0440\u043d\u0443\u043b\u0438: {done} \u0438\u0437 {len(chat_ids)}.",
        )
        return

    seconds = parse_duration(duration) if duration else DEFAULT_ALL_MUTE_SECONDS
    if seconds is None:
        seconds = DEFAULT_ALL_MUTE_SECONDS

    done = 0
    for chat_id in chat_ids:
        if await _lock_chat_permissions(message.bot, chat_id, seconds):
            done += 1

    details = f" \u00b7 {esc(reason)}" if reason else ""
    await _answer_and_forget(
        message,
        f"\U0001f910 \u0422\u0438\u0448\u0438\u043d\u0430 \u0432\u044b\u043a\u043b\u044e\u0447\u0435\u043d\u0430 \u043d\u0430 {format_duration(seconds)} "
        f"\u0432 {done} \u0438\u0437 {len(chat_ids)} \u0447\u0430\u0442\u0430\u0445{details}. \u0410\u0434\u043c\u0438\u043d\u043e\u0432 \u043d\u0435 \u0437\u0430\u0442\u0440\u043e\u043d\u0443\u043b\u043e.",
    )


async def _known_group_ids() -> list[int]:
    async with connect() as db:
        async with db.execute(
            "SELECT chat_id FROM chats WHERE chat_type IN ('group', 'supergroup')"
        ) as cursor:
            rows = await cursor.fetchall()

    return [int(row["chat_id"]) for row in rows]


async def _apply_chat_restrictions(
    bot: Bot,
    message: Message,
    user_id: int,
    *,
    seconds: int = 0,
    allowed: bool = False,
) -> str:
    chat_ids = await _known_group_ids()

    if message.chat.type in {"group", "supergroup"} and message.chat.id not in chat_ids:
        chat_ids.append(message.chat.id)

    if not chat_ids:
        return ""

    permissions = ChatPermissions(
        can_send_messages=allowed,
        can_send_audios=allowed,
        can_send_documents=allowed,
        can_send_photos=allowed,
        can_send_videos=allowed,
        can_send_video_notes=allowed,
        can_send_voice_notes=allowed,
        can_send_polls=allowed,
        can_send_other_messages=allowed,
        can_add_web_page_previews=allowed,
    )

    applied = 0
    for chat_id in chat_ids:
        try:
            await bot.restrict_chat_member(
                chat_id=chat_id,
                user_id=user_id,
                permissions=permissions,
                until_date=int(now() + seconds) if seconds else None,
            )
            applied += 1
        except Exception as error:
            logger.info("Чат %s: ограничение не применено (%s)", chat_id, error)

    if not applied:
        return "\n<i>В группах не применилось \u2014 \u0431\u043e\u0442 \u043d\u0435 \u0430\u0434\u043c\u0438\u043d?</i>"

    return f"\n<i>\u0412 \u0433\u0440\u0443\u043f\u043f\u0430\u0445: {applied} \u0438\u0437 {len(chat_ids)}.</i>"


def _extract_target(tokens: list[str]) -> tuple[Optional[str], Optional[str], str]:
    target: Optional[str] = None
    duration: Optional[str] = None
    reason: list[str] = []

    for token in tokens:
        if target is None and (token.startswith("@") or token.isdigit()):
            target = token
            continue
        if duration is None and DURATION_RE.match(token):
            duration = token
            continue
        reason.append(token)

    return target, duration, " ".join(reason).strip()


async def _resolve_target(message: Message, target: Optional[str]) -> Optional[int]:
    if message.reply_to_message and message.reply_to_message.from_user:
        return message.reply_to_message.from_user.id

    if not target:
        return None

    if target.isdigit():
        return int(target)

    return await find_user_by_username(target)


@router.message(lambda message: command_is(message, "mute", "unmute", "umute"))
async def secret_mute_command(message: Message) -> None:
    user = message.from_user
    if user is None or not is_secret_moderator(user.id):
        return

    command = "mute" if command_is(message, "mute") else "unmute"
    tokens = (message.text or "").split()[1:]

    if any(token.lower() in ALL_WORDS for token in tokens):
        await _drop_command(message)
        rest = [token for token in tokens if token.lower() not in ALL_WORDS]
        await _handle_all(message, command, rest)
        return
    target, duration, reason = _extract_target(tokens)
    target_id = await _resolve_target(message, target)

    if target_id is None:
        await _drop_command(message)
        await _answer_and_forget(
            message,
            "\u26a0\ufe0f \u041d\u0435 \u043d\u0430\u0448\u0451\u043b \u043f\u043e\u043b\u044c\u0437\u043e\u0432\u0430\u0442\u0435\u043b\u044f. "
            "\u041d\u0443\u0436\u0435\u043d @username, ID \u0438\u043b\u0438 reply.",
        )
        return

    await _drop_command(message)

    if command == "unmute":
        removed = await clear_mute(target_id)
        note = await _apply_chat_restrictions(
            message.bot,
            message,
            target_id,
            allowed=True,
        )
        status = (
            "\u0421\u043d\u044f\u0442"
            if removed
            else "\u0415\u0433\u043e \u0438 \u0442\u0430\u043a \u043d\u0435 \u0431\u044b\u043b\u043e"
        )
        await _answer_and_forget(
            message,
            f"\u2705 \u041c\u0443\u0442 \u0441\u043d\u044f\u0442: <code>{target_id}</code> ({status}).{note}",
        )
        return

    if is_secret_moderator(target_id):
        await _answer_and_forget(
            message,
            "\u26a0\ufe0f \u0421\u0435\u0431\u044f \u043c\u0443\u0442\u0438\u0442\u044c \u043d\u0435\u043b\u044c\u0437\u044f.",
        )
        return

    if duration is None:
        await _answer_and_forget(
            message,
            "\u26a0\ufe0f \u0424\u043e\u0440\u043c\u0430\u0442: <code>/mute @user 2h \u043f\u0440\u0438\u0447\u0438\u043d\u0430</code>",
        )
        return

    seconds = parse_duration(duration)
    if seconds is None:
        await _answer_and_forget(
            message,
            "\u26a0\ufe0f \u041d\u0435\u043a\u043e\u0440\u0440\u0435\u043a\u0442\u043d\u043e\u0435 \u0432\u0440\u0435\u043c\u044f. "
            "\u041f\u0440\u0438\u043c\u0435\u0440\u044b: <code>30m</code>, <code>2h</code>, <code>3d</code>.",
        )
        return

    until = await set_mute(target_id, seconds, reason, user.id)
    note = await _apply_chat_restrictions(
        message.bot,
        message,
        target_id,
        seconds=seconds,
    )

    details = f" \u00b7 {esc(reason)}" if reason else ""
    await _answer_and_forget(
        message,
        "\U0001f507 \u0417\u0430\u043c\u0443\u0447\u0435\u043d "
        f"<code>{target_id}</code> \u043d\u0430 {format_duration(seconds)} "
        f"\u0434\u043e <b>{format_date(until)}</b>{details}.{note}",
    )
