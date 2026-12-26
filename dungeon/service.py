# -*- coding: utf-8 -*-
from __future__ import annotations

import secrets
from typing import Any

from database import connect, now, transaction
from dungeon.constants import DUNGEONS, MAX_DUNGEON_SLOTS
from utils import safe_int


class DungeonError(Exception):
    """Base error for dungeon operations."""


class DungeonNotFound(DungeonError):
    pass


class LobbyClosed(DungeonError):
    pass


class LobbyFull(DungeonError):
    pass


class AlreadyJoined(DungeonError):
    pass


class NotParticipant(DungeonError):
    pass


def make_dungeon_id() -> str:
    return secrets.token_hex(8)


async def create_lobby(
    chat_id: int,
    creator_id: int,
    difficulty: str,
    slots: int = 1,
    lifetime_seconds: int = 1800,
) -> str:
    """Create a lobby and add its creator as the first participant.

    Requires dungeon_runs and dungeon_participants tables created by the
    database migration. The caller sends the Telegram card and stores its
    message_id with set_lobby_message().
    """
    difficulty = difficulty.upper().strip()
    if difficulty not in DUNGEONS:
        raise ValueError("Unknown dungeon difficulty")

    slots = max(1, min(MAX_DUNGEON_SLOTS, int(slots)))
    current_time = now()
    dungeon_id = make_dungeon_id()

    async with transaction() as db:
        await db.execute(
            """
            INSERT INTO dungeon_runs(
                dungeon_id, chat_id, difficulty, status, slots,
                created_at, expires_at
            )
            VALUES (?, ?, ?, 'lobby', ?, ?, ?)
            """,
            (
                dungeon_id,
                chat_id,
                difficulty,
                slots,
                current_time,
                current_time + max(60, int(lifetime_seconds)),
            ),
        )
        # creator_id == 0 marks a system spawn (scheduler / admin card): the
        # lobby has no real participant yet, so it must not take a slot.
        if creator_id > 0:
            await db.execute(
                """
                INSERT INTO dungeon_participants(
                    dungeon_id, user_id, joined_at
                )
                VALUES (?, ?, ?)
                """,
                (dungeon_id, creator_id, current_time),
            )

    return dungeon_id


async def set_lobby_message(
    dungeon_id: str,
    message_id: int,
) -> bool:
    async with transaction() as db:
        result = await db.execute(
            """
            UPDATE dungeon_runs
            SET message_id = ?
            WHERE dungeon_id = ? AND status = 'lobby'
            """,
            (message_id, dungeon_id),
        )
    return result.rowcount == 1


async def get_lobby(dungeon_id: str):
    async with connect() as db:
        async with db.execute(
            """
            SELECT dungeon_id, chat_id, message_id, difficulty,
                   status, slots, created_at, expires_at
            FROM dungeon_runs
            WHERE dungeon_id = ?
            """,
            (dungeon_id,),
        ) as cursor:
            return await cursor.fetchone()


async def lobby_members(dungeon_id: str) -> list[Any]:
    async with connect() as db:
        async with db.execute(
            """
            SELECT p.user_id, p.joined_at, u.username
            FROM dungeon_participants AS p
            LEFT JOIN users AS u ON u.user_id = p.user_id
            WHERE p.dungeon_id = ? AND p.user_id > 0
            ORDER BY p.joined_at, p.user_id
            """,
            (dungeon_id,),
        ) as cursor:
            return await cursor.fetchall()


async def join_lobby(
    dungeon_id: str,
    user_id: int,
) -> tuple[int, int, str]:
    """Join an open lobby. Returns (member_count, slot_count, status)."""
    current_time = now()

    async with transaction() as db:
        async with db.execute(
            """
            SELECT status, slots, expires_at, difficulty
            FROM dungeon_runs
            WHERE dungeon_id = ?
            """,
            (dungeon_id,),
        ) as cursor:
            lobby = await cursor.fetchone()

        if not lobby:
            raise DungeonNotFound

        if lobby["status"] != "lobby" or float(lobby["expires_at"]) <= current_time:
            raise LobbyClosed

        async with db.execute(
            """
            SELECT 1
            FROM dungeon_participants
            WHERE dungeon_id = ? AND user_id = ?
            """,
            (dungeon_id, user_id),
        ) as cursor:
            existing = await cursor.fetchone()

        if existing:
            raise AlreadyJoined

        async with db.execute(
            """
            SELECT COUNT(*) AS total
            FROM dungeon_participants
            WHERE dungeon_id = ? AND user_id > 0
            """,
            (dungeon_id,),
        ) as cursor:
            count_row = await cursor.fetchone()

        count = safe_int(count_row["total"] if count_row else 0)
        slots = safe_int(lobby["slots"], 1)

        if count >= slots:
            raise LobbyFull

        await db.execute(
            """
            INSERT INTO dungeon_participants(
                dungeon_id, user_id, joined_at
            )
            VALUES (?, ?, ?)
            """,
            (dungeon_id, user_id, current_time),
        )

        count += 1
        status = "lobby"

        if count >= slots:
            status = "ready"
            await db.execute(
                """
                UPDATE dungeon_runs
                SET status = 'ready'
                WHERE dungeon_id = ? AND status = 'lobby'
                """,
                (dungeon_id,),
            )

    return count, slots, status


async def remove_expired_lobbies() -> list[dict[str, Any]]:
    """Close lobbies whose time is up, joined or not.

    Participant rows are kept on purpose: a player who already entered may
    still be inside the Mini App, and settlement needs the row. Only runs
    that are long dead are removed together with their participants.

    Returns the runs that were closed now, so the caller can update their
    chat cards: a dead card with a live-looking button is what players read
    as "dungeon is broken".
    """
    current_time = now()

    async with transaction() as db:
        async with db.execute(
            """
            UPDATE dungeon_runs
            SET status = 'expired'
            WHERE status IN ('lobby', 'ready') AND expires_at <= ?
            RETURNING dungeon_id, chat_id, message_id, difficulty
            """,
            (current_time,),
        ) as cursor:
            closed = [dict(row) for row in await cursor.fetchall()]

        stale_cutoff = current_time - 24 * 3600
        await db.execute(
            """
            DELETE FROM dungeon_participants
            WHERE dungeon_id IN (
                SELECT dungeon_id FROM dungeon_runs WHERE expires_at <= ?
            )
            """,
            (stale_cutoff,),
        )
        await db.execute(
            "DELETE FROM dungeon_runs WHERE expires_at <= ?",
            (stale_cutoff,),
        )

    return closed


async def get_training_until() -> float:
    async with connect() as db:
        async with db.execute(
            "SELECT value FROM settings WHERE key = 'dungeon_training_until'"
        ) as cursor:
            row = await cursor.fetchone()

    if not row:
        return 0.0

    try:
        return float(row["value"])
    except (TypeError, ValueError):
        return 0.0


async def training_mode_active() -> bool:
    return await get_training_until() > now()
