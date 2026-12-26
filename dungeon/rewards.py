# -*- coding: utf-8 -*-
from __future__ import annotations

import json
import random
from dataclasses import dataclass

from database import now, transaction
from dungeon.constants import DUNGEONS, a_death_penalty
from utils import safe_int


@dataclass(frozen=True)
class RunResult:
    success: bool
    coins_awarded: int
    coins_lost: int
    penalty: int
    experience_awarded: int
    loot: tuple[str, ...]


BASE_COIN_REWARDS = {
    "E": (5, 15),
    "D": (20, 60),
    "C": (75, 160),
    "B": (180, 350),
    "A": (400, 750),
}

BASE_XP_REWARDS = {
    "E": (2, 5),
    "D": (5, 12),
    "C": (15, 30),
    "B": (30, 55),
    "A": (55, 90),
}

@dataclass(frozen=True)
class LootItem:
    """Предмет лута: подпись в отчёте и реальная запись в артефактах."""

    label: str
    artifact_type: str
    subtype: str
    amount: int


# Лут выдаётся в инвентарь, поэтому подписи совпадают с названиями артефактов
# в «Снаряжении». Слабые щиты кормят крафт, усиленные и фембойские — награда
# за сложность; броня и клинки остаются за магазином и кейсами.
LOOT_TABLE: dict[str, tuple[LootItem, ...]] = {
    "E": (LootItem("\U0001f6e1 \u0421\u043b\u0430\u0431\u044b\u0439 \u0449\u0438\u0442", "shield", "weak", 1),),
    "D": (LootItem("\U0001f6e1 \u0421\u043b\u0430\u0431\u044b\u0439 \u0449\u0438\u0442", "shield", "weak", 1),),
    "C": (
        LootItem("\U0001f6e1 \u0421\u043b\u0430\u0431\u044b\u0439 \u0449\u0438\u0442 \u00d72", "shield", "weak", 2),
        LootItem("\U0001f6e1 \u0423\u0441\u0438\u043b\u0435\u043d\u043d\u044b\u0439 \u0449\u0438\u0442", "shield", "reinforced", 1),
    ),
    "B": (
        LootItem("\U0001f6e1 \u0423\u0441\u0438\u043b\u0435\u043d\u043d\u044b\u0439 \u0449\u0438\u0442", "shield", "reinforced", 1),
        LootItem("\U0001f6e1 \u0421\u043b\u0430\u0431\u044b\u0439 \u0449\u0438\u0442 \u00d72", "shield", "weak", 2),
    ),
    "A": (
        LootItem("\U0001f6e1 \u0423\u0441\u0438\u043b\u0435\u043d\u043d\u044b\u0439 \u0449\u0438\u0442", "shield", "reinforced", 1),
        LootItem("\U0001f6e1 \u0424\u0435\u043c\u0431\u043e\u0439\u0441\u043a\u0438\u0439 \u0449\u0438\u0442", "shield", "femboy", 1),
    ),
}


def roll_dungeon_loot(difficulty: str) -> tuple[LootItem, ...]:
    difficulty = difficulty.upper()
    options = LOOT_TABLE.get(difficulty)
    if not options:
        raise ValueError("Unknown dungeon difficulty")

    count = 1 if difficulty in {"E", "D"} else random.choices([1, 2], weights=[75, 25], k=1)[0]
    return tuple(random.sample(options, k=min(count, len(options))))


def calculate_success_rewards(
    difficulty: str,
    *,
    level: int,
    contribution: int = 100,
) -> tuple[int, int, tuple[LootItem, ...]]:
    difficulty = difficulty.upper()
    if difficulty not in DUNGEONS:
        raise ValueError("Unknown dungeon difficulty")

    coin_min, coin_max = BASE_COIN_REWARDS[difficulty]
    xp_min, xp_max = BASE_XP_REWARDS[difficulty]

    contribution = max(0, min(100, int(contribution)))
    factor = 0.5 + contribution / 200

    coins = round(random.randint(coin_min, coin_max) * factor)
    experience = round(random.randint(xp_min, xp_max) * factor)

    level_factor = 1 + min(max(0, int(level) - 1), 29) * 0.01
    coins = round(coins * level_factor)
    experience = round(experience * level_factor)

    return coins, experience, roll_dungeon_loot(difficulty)


async def settle_run(
    dungeon_id: str,
    user_id: int,
    *,
    success: bool,
    contribution: int = 100,
) -> RunResult:
    current_time = now()

    async with transaction() as db:
        async with db.execute(
            """
            SELECT difficulty, status
            FROM dungeon_runs
            WHERE dungeon_id = ?
            """,
            (dungeon_id,),
        ) as cursor:
            run = await cursor.fetchone()

        if not run:
            raise ValueError("Dungeon run not found")

        difficulty = str(run["difficulty"]).upper()

        async with db.execute(
            """
            SELECT settled, contribution
            FROM dungeon_participants
            WHERE dungeon_id = ? AND user_id = ?
            """,
            (dungeon_id, user_id),
        ) as cursor:
            participant = await cursor.fetchone()

        if not participant:
            raise ValueError("User is not a participant")

        if safe_int(participant["settled"]):
            raise ValueError("Run was already settled")

        async with db.execute(
            "SELECT level FROM users WHERE user_id = ?",
            (user_id,),
        ) as cursor:
            user = await cursor.fetchone()

        if not user:
            raise ValueError("User not found")

        level = max(1, safe_int(user["level"], 1))
        raw_contribution = safe_int(participant["contribution"])
        server_contribution = max(
            0,
            min(100, raw_contribution if raw_contribution > 0 else contribution),
        )

        coins_awarded = 0
        coins_lost = 0
        penalty = 0
        experience_awarded = 0
        loot: tuple[str, ...] = ()

        if success:
            coins_awarded, experience_awarded, loot_items = calculate_success_rewards(
                difficulty,
                level=level,
                contribution=server_contribution,
            )
            loot = tuple(item.label for item in loot_items)
            for item in loot_items:
                await db.execute(
                    """
                    INSERT INTO artifacts(user_id, artifact_type, subtype, amount, created_at)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(user_id, artifact_type, subtype)
                    DO UPDATE SET amount = amount + excluded.amount
                    """,
                    (user_id, item.artifact_type, item.subtype, item.amount, current_time),
                )
            await db.execute(
                """
                UPDATE users
                SET femcoins = femcoins + ?
                WHERE user_id = ?
                """,
                (coins_awarded, user_id),
            )

            from handlers.levels import award_experience

            await award_experience(db, user_id, experience_awarded)
        elif difficulty == "A":
            penalty = a_death_penalty(level)
            async with db.execute(
                "SELECT femcoins FROM users WHERE user_id = ?",
                (user_id,),
            ) as cursor:
                wallet = await cursor.fetchone()
            coins_lost = min(penalty, safe_int(wallet["femcoins"] if wallet else 0))
            await db.execute(
                """
                UPDATE users
                SET femcoins = MAX(0, femcoins - ?)
                WHERE user_id = ?
                """,
                (coins_lost, user_id),
            )

        await db.execute(
            """
            UPDATE dungeon_participants
            SET settled = 1,
                contribution = ?
            WHERE dungeon_id = ? AND user_id = ? AND settled = 0
            """,
            (server_contribution, dungeon_id, user_id),
        )

        await db.execute(
            """
            INSERT INTO dungeon_run_results(
                dungeon_id, user_id, success, coins_awarded, coins_lost,
                experience_awarded, loot_json, settled_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                dungeon_id,
                user_id,
                1 if success else 0,
                coins_awarded,
                coins_lost,
                experience_awarded,
                json.dumps(list(loot), ensure_ascii=False),
                current_time,
            ),
        )

        async with db.execute(
            """
            SELECT COUNT(*) AS pending
            FROM dungeon_participants
            WHERE dungeon_id = ? AND user_id > 0 AND settled = 0
            """,
            (dungeon_id,),
        ) as cursor:
            pending_row = await cursor.fetchone()

        if safe_int(pending_row["pending"] if pending_row else 0) == 0:
            await db.execute(
                "UPDATE dungeon_runs SET status = 'finished' WHERE dungeon_id = ?",
                (dungeon_id,),
            )

    return RunResult(
        success=success,
        coins_awarded=coins_awarded,
        coins_lost=coins_lost,
        penalty=penalty,
        experience_awarded=experience_awarded,
        loot=loot,
    )
