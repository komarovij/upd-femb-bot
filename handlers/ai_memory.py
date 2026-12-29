# -*- coding: utf-8 -*-
"""Что бот помнит о собеседнике: короткие факты из прошлых разговоров."""
import logging

from database import connect, now, transaction

logger = logging.getLogger("femboy_bot.ai_memory")

FACTS_LIMIT = 500
EXTRACT_EVERY = 6

EXTRACT_PROMPT = (
    "Ты ведёшь короткую память о собеседнике в чате. По фрагменту диалога "
    "выпиши до трёх фактов о собеседнике: чем занимается, что любит или не любит, "
    "важные детали, которые он сказал о себе. Каждый факт — одна короткая строка, "
    "без домыслов и без того, что видно из одного сообщения. Если нового про "
    "человека нет, ответь одним словом UNCHANGED."
)


async def facts(user_id: int) -> str:
    async with connect() as db:
        async with db.execute(
            "SELECT facts FROM ai_memory WHERE user_id = ?", (user_id,)
        ) as cursor:
            row = await cursor.fetchone()
    return (row["facts"] or "").strip() if row else ""


async def remember(user_id: int, chat_id: int, found: str) -> None:
    found = " ".join((found or "").split())[:FACTS_LIMIT]
    if not found:
        return
    async with transaction() as db:
        await db.execute(
            "INSERT INTO ai_memory (user_id, chat_id, facts, updated_at) "
            "VALUES (?, ?, ?, ?) ON CONFLICT(user_id) DO UPDATE SET "
            "facts = excluded.facts, chat_id = excluded.chat_id, "
            "updated_at = excluded.updated_at",
            (user_id, chat_id, found, now()),
        )


async def forget(user_id: int) -> None:
    async with transaction() as db:
        await db.execute("DELETE FROM ai_memory WHERE user_id = ?", (user_id,))


def block(found: str) -> str:
    if not found:
        return ""
    return (
        "\n\nЧто ты уже знаешь об этом собеседнике из прошлых разговоров "
        f"(используй естественно, не перечисляй списком):\n{found}"
    )
