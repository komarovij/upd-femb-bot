# -*- coding: utf-8 -*-
"""След разговора в базе: ИИ помнит беседу и после перезапуска."""
from __future__ import annotations

import asyncio
import logging

from database import connect, now, transaction

logger = logging.getLogger(__name__)

KEEP_TURNS = 12
KEEP_ROWS = 400
KEEP_DAYS = 30
MAX_CHARS = 1200
PRUNE_EVERY = 100

_writes = 0


async def remember(chat_id: int, user_id: int, role: str, content: str) -> None:
    global _writes
    text = (content or "").strip()[:MAX_CHARS]
    if not text:
        return
    _writes += 1
    if _writes % PRUNE_EVERY == 0:
        asyncio.ensure_future(prune(chat_id))
    try:
        async with transaction() as db:
            await db.execute(
                """
                INSERT INTO ai_dialog(chat_id, user_id, role, content, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (chat_id, user_id, role, text, now()),
            )
    except Exception:
        logger.warning("реплика не сохранилась", exc_info=True)


async def recent(chat_id: int, limit: int = KEEP_TURNS) -> list[dict]:
    try:
        async with connect() as db:
            async with db.execute(
                """
                SELECT role, content FROM ai_dialog
                WHERE chat_id = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (chat_id, limit),
            ) as cursor:
                rows = await cursor.fetchall()
    except Exception:
        logger.warning("историю не прочитал", exc_info=True)
        return []

    return [{"role": str(row["role"]), "content": str(row["content"])} for row in reversed(rows)]


async def forget(user_id: int) -> None:
    async with transaction() as db:
        await db.execute("DELETE FROM ai_dialog WHERE user_id = ?", (user_id,))


async def prune(chat_id: int) -> None:
    """Оставляем хвост разговора и не копим старьё годами."""
    try:
        async with transaction() as db:
            await db.execute(
                """
                DELETE FROM ai_dialog
                WHERE chat_id = ? AND id NOT IN (
                    SELECT id FROM ai_dialog WHERE chat_id = ? ORDER BY id DESC LIMIT ?
                )
                """,
                (chat_id, chat_id, KEEP_ROWS),
            )
            await db.execute(
                "DELETE FROM ai_dialog WHERE created_at < ?",
                (now() - KEEP_DAYS * 86400,),
            )
    except Exception:
        logger.warning("след разговора не подчистился", exc_info=True)
