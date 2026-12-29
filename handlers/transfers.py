# -*- coding: utf-8 -*-
from __future__ import annotations

import logging
import time

from aiogram import Router
from aiogram.types import Message

from database import ensure_user, find_user_by_username, now, transaction
from handlers.quests import update_quest_progress
from utils import command_is, esc, safe_float, safe_int

logger = logging.getLogger(__name__)
router = Router()

TRANSFER_MIN = 10
TRANSFER_FEE = 0.10
TRANSFER_FEE_VIP = 0.0
TRANSFER_COOLDOWN = 10.0

_last_transfer: dict[int, float] = {}


def fee_for(amount: int, vip: bool) -> int:
    rate = TRANSFER_FEE_VIP if vip else TRANSFER_FEE
    if rate <= 0:
        return 0
    return max(1, int(round(amount * rate)))


def parse_args(text: str) -> tuple[int, str]:
    """Достаёт сумму и ник из хвоста команды в любом порядке."""
    amount = 0
    target = ""
    for part in (text or "").split()[1:]:
        token = part.strip()
        if token.startswith("@"):
            target = token
        elif token.isdigit() and amount == 0:
            amount = int(token)
    return amount, target


async def do_transfer(
    sender_id: int,
    recipient_id: int,
    amount: int,
) -> tuple[str, int, int, int]:
    """Переводит фемкоины. Возвращает (итог, комиссия, дошло, баланс отправителя).

    Итог: ok, no_money, no_sender, no_recipient, self.
    """
    if sender_id == recipient_id:
        return "self", 0, 0, 0

    async with transaction() as db:
        async with db.execute(
            "SELECT femcoins, vip_until FROM users WHERE user_id = ?",
            (sender_id,),
        ) as cursor:
            sender = await cursor.fetchone()
        if sender is None:
            return "no_sender", 0, 0, 0

        async with db.execute(
            "SELECT user_id FROM users WHERE user_id = ?",
            (recipient_id,),
        ) as cursor:
            if await cursor.fetchone() is None:
                return "no_recipient", 0, 0, 0

        balance = safe_int(sender["femcoins"])
        if balance < amount:
            return "no_money", 0, 0, balance

        fee = fee_for(amount, safe_float(sender["vip_until"]) > now())

        # Списываем с условием: два перевода подряд не уведут баланс в минус.
        cursor = await db.execute(
            "UPDATE users SET femcoins = femcoins - ? WHERE user_id = ? AND femcoins >= ?",
            (amount, sender_id, amount),
        )
        if cursor.rowcount != 1:
            await cursor.close()
            return "no_money", 0, 0, balance
        await cursor.close()

        await db.execute(
            "UPDATE users SET femcoins = femcoins + ? WHERE user_id = ?",
            (amount - fee, recipient_id),
        )
        return "ok", fee, amount - fee, balance - amount


@router.message(lambda message: command_is(message, "перевод", "перевести", "pay", "transfer"))
async def transfer_command(message: Message) -> None:
    sender = message.from_user
    if sender is None or sender.is_bot:
        return

    await ensure_user(sender.id, sender.username or sender.first_name)

    amount, target = parse_args(message.text or "")
    reply_user = message.reply_to_message.from_user if message.reply_to_message else None

    recipient_id = 0
    recipient_name = ""
    if reply_user is not None and not reply_user.is_bot and reply_user.id != sender.id:
        recipient_id = reply_user.id
        recipient_name = esc(reply_user.first_name or "игрок")
    elif target:
        found = await find_user_by_username(target)
        if found:
            recipient_id = found
            recipient_name = esc(target)
        else:
            await message.reply(
                f"❌ Игрок {esc(target)} не найден: он ещё не заходил в бота."
            )
            return
    elif reply_user is not None and reply_user.id == sender.id:
        await message.reply("❌ Себе переводить смысла нет.")
        return

    if not amount or not recipient_id:
        await message.reply(
            "💸 <b>Перевод фемкоинов</b>\n\n"
            "Ответь на сообщение игрока и напиши:\n"
            "<code>/перевод 100</code>\n\n"
            "Или укажи ник:\n"
            "<code>/перевод 100 @nick</code>\n\n"
            f"Минимум {TRANSFER_MIN} 🪙, комиссия {int(TRANSFER_FEE * 100)}%, "
            "с ВИПом — без комиссии."
        )
        return

    if amount < TRANSFER_MIN:
        await message.reply(f"❌ Минимум для перевода — {TRANSFER_MIN} 🪙.")
        return

    if recipient_id == sender.id:
        await message.reply("❌ Себе переводить смысла нет.")
        return

    moment = time.time()
    if moment - _last_transfer.get(sender.id, 0.0) < TRANSFER_COOLDOWN:
        await message.reply("⏳ Не так быстро: следующий перевод через пару секунд.")
        return

    result, fee, received, balance = await do_transfer(sender.id, recipient_id, amount)

    if result == "self":
        await message.reply("❌ Себе переводить смысла нет.")
        return
    if result == "no_recipient":
        await message.reply("❌ Этот игрок ещё не заходил в бота — переводить некому.")
        return
    if result == "no_money":
        await message.reply(f"❌ Не хватает фемкоинов: на балансе <b>{balance}</b> 🪙.")
        return
    if result != "ok":
        await message.reply("❌ Перевод не прошёл, попробуй ещё раз.")
        return

    _last_transfer[sender.id] = moment
    try:
        await update_quest_progress(sender.id, "transfer", amount)
    except Exception:
        # Деньги уже переведены: сбой квеста не должен съесть подтверждение.
        logger.warning("квест перевода не обновился", exc_info=True)

    fee_line = (
        "Комиссия: <b>0</b> 🪙 — ВИП, переводишь без потерь ✨"
        if fee == 0
        else f"Комиссия: <b>{fee}</b> 🪙 ({int(TRANSFER_FEE * 100)}%)"
    )
    await message.reply(
        "💸✨ <b>ПЕРЕВОД</b> ✨💸\n\n"
        f"Ты отправил <b>{amount}</b> 🪙 игроку <b>{recipient_name}</b>\n"
        f"{fee_line}\n"
        f"Дошло: <b>{received}</b> 🪙\n"
        f"Твой баланс: <b>{balance}</b> 🪙"
    )

    try:
        await message.bot.send_message(
            recipient_id,
            "💸✨ <b>ТЕБЕ ПЕРЕВОД</b> ✨💸\n\n"
            f"От <b>{esc(sender.first_name or 'игрока')}</b>: <b>{received}</b> 🪙",
        )
    except Exception:
        logger.info("не смог написать получателю %s о переводе", recipient_id)
