# -*- coding: utf-8 -*-
"""Дневной лимит запросов к ИИ: обычный человек и ВИП."""
from __future__ import annotations

from datetime import datetime

from config import AI_LIMIT_FREE, AI_LIMIT_VIP
from database import connect, now, transaction
from utils import safe_float, safe_int


def today() -> str:
    return datetime.now().strftime("%Y-%m-%d")


async def limit_for(user_id: int) -> tuple[int, bool]:
    """(сколько даёт день, есть ли ВИП)."""
    async with connect() as db:
        async with db.execute(
            "SELECT vip_until FROM users WHERE user_id = ?",
            (user_id,),
        ) as cursor:
            row = await cursor.fetchone()

    vip = bool(row) and safe_float(row["vip_until"]) > now()
    return (AI_LIMIT_VIP if vip else AI_LIMIT_FREE), vip


async def used_today(user_id: int) -> int:
    async with connect() as db:
        async with db.execute(
            "SELECT used FROM ai_usage WHERE user_id = ? AND day = ?",
            (user_id, today()),
        ) as cursor:
            row = await cursor.fetchone()

    return safe_int(row["used"]) if row else 0


async def take(user_id: int) -> tuple[bool, int, int]:
    """Списывает один запрос. Возвращает (можно ли, сколько уже использовано, лимит)."""
    limit, _ = await limit_for(user_id)
    day = today()

    async with transaction() as db:
        cursor = await db.execute(
            """
            INSERT INTO ai_usage(user_id, day, used) VALUES (?, ?, 1)
            ON CONFLICT(user_id, day) DO UPDATE SET used = used + 1
            WHERE used < ?
            """,
            (user_id, day, limit),
        )
        allowed = cursor.rowcount == 1
        await cursor.close()

        async with db.execute(
            "SELECT used FROM ai_usage WHERE user_id = ? AND day = ?",
            (user_id, day),
        ) as cursor:
            row = await cursor.fetchone()
        used = safe_int(row["used"]) if row else 0

    return allowed, used, limit


async def refund(user_id: int) -> None:
    """Ответ не пришёл — запрос не должен считаться израсходованным."""
    async with transaction() as db:
        await db.execute(
            "UPDATE ai_usage SET used = MAX(0, used - 1) WHERE user_id = ? AND day = ?",
            (user_id, today()),
        )
