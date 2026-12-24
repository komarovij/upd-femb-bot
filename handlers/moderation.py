"""Инструменты безопасности: жалобы, карточки аккаунтов, фото-кластеры.

Работает только с тем, что произошло в наших чатах: жалобы участников,
действия админов и картинки, которые люди сами прислали. Никаких номеров,
профилей и чужих групп — поэтому и ложных обвинений тут не бывает.
"""

from __future__ import annotations

import io
import logging
import time

import aiosqlite
from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.types import (
    BufferedInputFile,
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)
from PIL import Image, UnidentifiedImageError

from config import (
    MOD_CHANNEL_ID,
    SECRET_MODERATOR_IDS,
    SECURITY_USERNAMES,
    SUPER_ADMIN_ID,
)
from database import connect, now, transaction
from handlers.secret_moderation import set_mute
from utils import command_is, esc, format_date

router = Router()
logger = logging.getLogger("femboy_bot.moderation")

REASONS = {
    "photo": "просит фото",
    "groom": "уводит в личку",
    "insult": "оскорбления",
    "spam": "спам или реклама",
    "other": "другое",
}

HASH_MAX_BYTES = 6 * 1024 * 1024
HASH_DISTANCE = 10
CLUSTER_ALERT_COOLDOWN = 600

_alerted: dict[str, float] = {}


def is_security(user) -> bool:
    if user is None:
        return False

    if user.id == SUPER_ADMIN_ID or user.id in SECRET_MODERATOR_IDS:
        return True

    username = (user.username or "").lstrip("@").lower()
    return bool(username) and username in SECURITY_USERNAMES


def _message_link(message: Message) -> str:
    chat = message.chat
    if chat.username:
        return f"https://t.me/{chat.username}/{message.message_id}"

    internal = str(chat.id).removeprefix("-100")
    return f"https://t.me/c/{internal}/{message.message_id}"


def dhash(data: bytes) -> str:
    """Перцептивный хеш 8x8: одинаковые картинки дают близкие значения."""
    with Image.open(io.BytesIO(data)) as image:
        small = image.convert("L").resize((9, 8), Image.Resampling.LANCZOS)

    pixels = list(small.getdata())
    bits = 0
    for row in range(8):
        for column in range(8):
            left = pixels[row * 9 + column]
            right = pixels[row * 9 + column + 1]
            bits = (bits << 1) | int(left > right)
    return f"{bits:016x}"


def hamming(first: str, second: str) -> int:
    return (int(first, 16) ^ int(second, 16)).bit_count()


async def save_report(
    message: Message,
    reporter_id: int,
    reason_key: str,
) -> bool:
    target = message.reply_to_message
    if target is None or target.from_user is None:
        return False

    target_user = target.from_user
    reason = REASONS.get(reason_key, REASONS["other"])
    text = (target.text or target.caption or "").strip()[:600]
    link = _message_link(target)

    async with transaction() as db:
        try:
            await db.execute(
                """
                INSERT INTO reports(
                    chat_id, message_id, reporter_id, target_id,
                    target_name, reason, text, link, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    message.chat.id,
                    target.message_id,
                    reporter_id,
                    target_user.id,
                    target_user.full_name,
                    reason,
                    text,
                    link,
                    now(),
                ),
            )
        except aiosqlite.IntegrityError:
            # UNIQUE(chat, message, reporter) — повторная жалоба того же человека.
            return False

    return True


async def report_card_text(message: Message, reason_key: str) -> str:
    target = message.reply_to_message
    author = message.from_user
    target_user = target.from_user if target else None

    lines = [
        "\U0001f6e1 <b>Жалоба</b>",
        f"Причина: {esc(REASONS.get(reason_key, REASONS['other']))}",
        (
            f"На кого: {esc(target_user.full_name if target_user else 'неизвестно')}"
            f" (id <code>{target_user.id if target_user else 0}</code>)"
        ),
        (
            f"От кого: {esc(author.full_name if author else 'аноним')}"
            f" (id <code>{author.id if author else 0}</code>)"
        ),
        f"Чат: <code>{message.chat.id}</code>",
    ]

    if target is not None:
        lines.append(f"Ссылка: {_message_link(target)}")
        snippet = (target.text or target.caption or "").strip()[:400]
        if snippet:
            lines.append(f"Текст: {esc(snippet)}")

    return "\n".join(lines)


async def send_to_moderation(bot: Bot, text: str) -> None:
    targets: list[int] = []
    if MOD_CHANNEL_ID:
        targets.append(MOD_CHANNEL_ID)
    else:
        targets.append(SUPER_ADMIN_ID)

    for chat_id in targets:
        try:
            await bot.send_message(chat_id, text)
        except TelegramAPIError:
            logger.warning("Не смог отправить карточку в %s", chat_id)


@router.message(lambda message: command_is(message, "report", "жалоба", "репорт"))
async def report_command(message: Message) -> None:
    if message.from_user is None:
        return

    if message.reply_to_message is None:
        await message.reply(
            "Ответь на сообщение, на которое жалуешься, и напиши <code>/report</code>."
        )
        return

    target_user = message.reply_to_message.from_user
    if target_user is None or target_user.id == message.from_user.id:
        await message.reply("Тут не на кого жаловаться.")
        return

    buttons = [
        [InlineKeyboardButton(text=title, callback_data=f"mod:rep:{key}")]
        for key, title in REASONS.items()
    ]
    await message.reply(
        "За что жалуемся?",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons),
        reply_to_message_id=message.reply_to_message.message_id,
    )


@router.callback_query(F.data.startswith("mod:rep:"))
async def report_callback(callback: CallbackQuery) -> None:
    message = callback.message
    if not isinstance(message, Message) or message.reply_to_message is None:
        await callback.answer("Жалоба устарела, отправь /report заново", show_alert=True)
        return

    reason_key = callback.data.rsplit(":", 1)[-1]
    if reason_key not in REASONS:
        await callback.answer("Неизвестная причина")
        return

    reporter = callback.from_user
    created = await save_report(message, reporter.id, reason_key)

    if not created:
        await callback.answer("Ты уже жаловался на это сообщение")
        return

    card = await report_card_text(message, reason_key)
    await send_to_moderation(callback.bot, card)

    await callback.message.edit_text(
        f"Жалоба принята: {esc(REASONS[reason_key])}. Админы посмотрят."
    )
    await callback.answer("Отправлено")


async def _reports_for(target_id: int, days: float = 30.0) -> list:
    since = now() - days * 86400
    async with connect() as db, db.execute(
        """
        SELECT reporter_id, reason, link, created_at, status
        FROM reports
        WHERE target_id = ? AND created_at >= ?
        ORDER BY created_at DESC
        """,
        (target_id, since),
    ) as cursor:
        return await cursor.fetchall()


async def _actions_for(target_id: int, days: float = 90.0) -> list:
    since = now() - days * 86400
    async with connect() as db, db.execute(
        """
        SELECT action, reason, created_at
        FROM mod_actions
        WHERE target_id = ? AND created_at >= ?
        ORDER BY created_at DESC
        """,
        (target_id, since),
    ) as cursor:
        return await cursor.fetchall()


async def _photo_twins(target_id: int, limit: int = 5) -> list[tuple[int, str]]:
    """Аккаунты, присылавшие те же картинки, что и этот."""
    async with connect() as db:
        async with db.execute(
            "SELECT hash, message_id FROM photo_hashes WHERE user_id = ?",
            (target_id,),
        ) as cursor:
            own = await cursor.fetchall()

        if not own:
            return []

        async with db.execute(
            "SELECT hash, user_id FROM photo_hashes WHERE user_id != ?",
            (target_id,),
        ) as cursor:
            others = await cursor.fetchall()

    twins: dict[int, int] = {}
    for row in own:
        for other in others:
            if hamming(row["hash"], other["hash"]) <= HASH_DISTANCE:
                twins[other["user_id"]] = twins.get(other["user_id"], 0) + 1

    ranked = sorted(twins.items(), key=lambda item: item[1], reverse=True)
    return [(user_id, f"{count} фото") for user_id, count in ranked[:limit]]


def _account_keyboard(target_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="Мут 1 час",
                    callback_data=f"mod:mute:{target_id}",
                ),
                InlineKeyboardButton(
                    text="Выгрузить для заявления",
                    callback_data=f"mod:ev:{target_id}",
                ),
            ],
        ]
    )


async def account_card(target_id: int, name: str = "") -> str:
    reports = await _reports_for(target_id)
    actions = await _actions_for(target_id)
    twins = await _photo_twins(target_id)

    reporters = {int(row["reporter_id"]) for row in reports}
    lines = [f"\U0001f6e1 <b>Карточка</b> {esc(name or 'аккаунт')}"]
    lines.append(f"id <code>{target_id}</code>")

    if reports:
        lines.append(
            f"Жалоб за 30 дней: {len(reports)}, от разных людей: {len(reporters)}"
        )
        for row in reports[:5]:
            lines.append(
                f"• {esc(row['reason'])} — {format_date(row['created_at'])} "
                f"({row['link']})"
            )
    else:
        lines.append("Жалоб за 30 дней нет.")

    if actions:
        lines.append(f"Действия админов: {len(actions)}")
        for row in actions[:5]:
            lines.append(
                f"• {esc(row['action'])} — {format_date(row['created_at'])}"
            )

    if twins:
        lines.append("Те же картинки присылали:")
        for user_id, count in twins:
            lines.append(f"• <code>{user_id}</code> ({count})")

    return "\n".join(lines)


async def security_summary() -> str:
    day_ago = now() - 86400
    week_ago = now() - 7 * 86400

    async with connect() as db:
        async with db.execute(
            "SELECT COUNT(*) AS total FROM reports WHERE created_at >= ?",
            (day_ago,),
        ) as cursor:
            day_row = await cursor.fetchone()

        async with db.execute(
            "SELECT COUNT(*) AS total FROM reports WHERE created_at >= ?",
            (week_ago,),
        ) as cursor:
            week_row = await cursor.fetchone()

        async with db.execute(
            """
            SELECT target_id, COUNT(DISTINCT reporter_id) AS people, COUNT(*) AS total
            FROM reports
            WHERE created_at >= ?
            GROUP BY target_id
            HAVING people >= 2
            ORDER BY people DESC, total DESC
            LIMIT 5
            """,
            (week_ago,),
        ) as cursor:
            repeat = await cursor.fetchall()

        async with db.execute(
            "SELECT COUNT(*) AS total FROM mod_actions WHERE created_at >= ?",
            (week_ago,),
        ) as cursor:
            actions_row = await cursor.fetchone()

    lines = ["\U0001f6e1 <b>Безопасность</b>"]
    lines.append(f"Жалоб: за сутки {day_row['total']}, за неделю {week_row['total']}")
    lines.append(f"Действий админов за неделю: {actions_row['total']}")

    if repeat:
        lines.append("Повторные жалобы от разных людей:")
        for row in repeat:
            lines.append(
                f"• <code>{row['target_id']}</code> — {row['people']} чел., "
                f"{row['total']} жалоб"
            )
    else:
        lines.append("Повторных жалоб нет.")

    return "\n".join(lines)


@router.message(lambda message: command_is(message, "secure", "секьюр", "секьюрити"))
async def secure_command(message: Message) -> None:
    if not is_security(message.from_user):
        return

    if message.reply_to_message and message.reply_to_message.from_user:
        target = message.reply_to_message.from_user
        card = await account_card(target.id, target.full_name)
        await message.reply(card, reply_markup=_account_keyboard(target.id))
        return

    await message.reply(await security_summary())


@router.callback_query(F.data.startswith("mod:mute:"))
async def mute_callback(callback: CallbackQuery) -> None:
    if not is_security(callback.from_user):
        await callback.answer("Не для тебя", show_alert=True)
        return

    target_id = int(callback.data.rsplit(":", 1)[-1])
    await set_mute(target_id, 3600, "мут из карточки /secure", callback.from_user.id)

    async with transaction() as db:
        await db.execute(
            """
            INSERT INTO mod_actions(chat_id, admin_id, target_id, action, reason, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (0, callback.from_user.id, target_id, "мут 1 ч", "карточка /secure", now()),
        )

    await callback.answer("Замучен на час")
    await callback.message.answer(
        f"Мут 1 ч для <code>{target_id}</code> записан."
    )


async def evidence_text(target_id: int, name: str = "") -> str:
    reports = await _reports_for(target_id, days=3650)
    actions = await _actions_for(target_id, days=3650)
    twins = await _photo_twins(target_id)

    lines = [
        "Выгрузка для заявления",
        f"Аккаунт: {name or 'без имени'} (id {target_id})",
        f"Сформировано: {format_date(now())}",
        "",
        f"Жалобы участников: {len(reports)}",
    ]
    for row in reports:
        lines.append(
            f"- {format_date(row['created_at'])} | {row['reason']} | "
            f"жалоба от id {row['reporter_id']} | {row['link']}"
        )

    lines.append("")
    lines.append(f"Действия админов: {len(actions)}")
    for row in actions:
        lines.append(f"- {format_date(row['created_at'])} | {row['action']} | {row['reason']}")

    if twins:
        lines.append("")
        lines.append("Совпадения картинок с другими аккаунтами:")
        for user_id, count in twins:
            lines.append(f"- id {user_id}: {count}")

    lines.append("")
    lines.append(
        "Ссылки ведут на сообщения в чате. Скриншоты и сами сообщения "
        "прилагаются отдельно при подаче заявления."
    )
    return "\n".join(lines)


@router.message(lambda message: command_is(message, "evidence", "доказательства"))
async def evidence_command(message: Message) -> None:
    if not is_security(message.from_user):
        return

    target = message.reply_to_message.from_user if message.reply_to_message else None
    if target is None:
        await message.reply("Ответь на сообщение аккаунта, по которому нужна выгрузка.")
        return

    body = await evidence_text(target.id, target.full_name)
    document = BufferedInputFile(
        body.encode("utf-8"),
        filename=f"evidence_{target.id}.txt",
    )
    await message.reply_document(document)


@router.callback_query(F.data.startswith("mod:ev:"))
async def evidence_callback(callback: CallbackQuery) -> None:
    if not is_security(callback.from_user):
        await callback.answer("Не для тебя", show_alert=True)
        return

    target_id = int(callback.data.rsplit(":", 1)[-1])
    body = await evidence_text(target_id)
    document = BufferedInputFile(
        body.encode("utf-8"),
        filename=f"evidence_{target_id}.txt",
    )
    await callback.message.answer_document(document)
    await callback.answer("Готово")


@router.message(F.photo)
async def photo_fingerprint(message: Message) -> None:
    """Считает перцептивный хеш картинки, чтобы ловить одни и те же фото."""
    if message.from_user is None or message.photo is None:
        return

    photo = message.photo[-1]
    if photo.file_size and photo.file_size > HASH_MAX_BYTES:
        return

    buffer = io.BytesIO()
    try:
        await message.bot.download(photo, destination=buffer)
        fingerprint = dhash(buffer.getvalue())
    except (UnidentifiedImageError, OSError, TelegramAPIError) as error:
        logger.debug("Не смог посчитать хеш: %s", error)
        return

    async with transaction() as db:
        await db.execute(
            """
            INSERT OR IGNORE INTO photo_hashes(hash, user_id, chat_id, message_id, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (fingerprint, message.from_user.id, message.chat.id, message.message_id, now()),
        )

        async with db.execute(
            """
            SELECT DISTINCT user_id FROM photo_hashes
            WHERE hash = ? AND user_id != ?
            """,
            (fingerprint, message.from_user.id),
        ) as cursor:
            same = await cursor.fetchall()

        if not same:
            async with db.execute(
                "SELECT hash, user_id FROM photo_hashes WHERE user_id != ? LIMIT 5000",
                (message.from_user.id,),
            ) as cursor:
                candidates = await cursor.fetchall()
            same = [
                row for row in candidates
                if hamming(row["hash"], fingerprint) <= HASH_DISTANCE
            ]

    if not same:
        return

    key = f"{message.chat.id}:{fingerprint}"
    moment = time.time()
    if moment - _alerted.get(key, 0.0) < CLUSTER_ALERT_COOLDOWN:
        return
    _alerted[key] = moment

    others = sorted({int(row["user_id"]) for row in same})
    if len(_alerted) > 5000:
        _alerted.clear()

    text = (
        "\U0001f6e1 <b>Одно и то же фото под разными аккаунтами</b>\n"
        f"Чат: <code>{message.chat.id}</code>\n"
        f"Прислал: <code>{message.from_user.id}</code>\n"
        f"Совпадения: {', '.join(f'<code>{uid}</code>' for uid in others[:10])}\n"
        f"{_message_link(message)}"
    )
    await send_to_moderation(message.bot, text)
