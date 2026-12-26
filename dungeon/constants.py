# -*- coding: utf-8 -*-
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class DungeonConfig:
    code: str
    title: str
    difficulty: str
    lives: int
    respawn_penalty: bool
    training: bool
    reward_multiplier: float
    max_slots: int = 4


DUNGEONS: dict[str, DungeonConfig] = {
    "E": DungeonConfig(
        code="E",
        title="\u041e\u0431\u0443\u0447\u0430\u044e\u0449\u0438\u0439 \u0434\u0430\u043d\u0436",
        difficulty="\u041e\u0431\u0443\u0447\u0435\u043d\u0438\u0435",
        lives=0,
        respawn_penalty=False,
        training=True,
        reward_multiplier=0.25,
    ),
    "D": DungeonConfig(
        code="D",
        title="\u041b\u0451\u0433\u043a\u0438\u0439 \u0434\u0430\u043d\u0436",
        difficulty="\u041b\u0451\u0433\u043a\u0430\u044f",
        lives=0,
        respawn_penalty=False,
        training=False,
        reward_multiplier=0.60,
    ),
    "C": DungeonConfig(
        code="C",
        title="\u0421\u0440\u0435\u0434\u043d\u0438\u0439 \u0434\u0430\u043d\u0436",
        difficulty="\u0421\u0440\u0435\u0434\u043d\u044f\u044f",
        lives=5,
        respawn_penalty=False,
        training=False,
        reward_multiplier=1.00,
    ),
    "B": DungeonConfig(
        code="B",
        title="\u0421\u043b\u043e\u0436\u043d\u044b\u0439 \u0434\u0430\u043d\u0436",
        difficulty="\u0421\u043b\u043e\u0436\u043d\u0430\u044f",
        lives=3,
        respawn_penalty=False,
        training=False,
        reward_multiplier=1.60,
    ),
    "A": DungeonConfig(
        code="A",
        title="\u0425\u0430\u0440\u0434\u043a\u043e\u0440\u043d\u044b\u0439 \u0434\u0430\u043d\u0436",
        difficulty="\u0425\u0430\u0440\u0434\u043a\u043e\u0440",
        lives=1,
        respawn_penalty=True,
        training=False,
        reward_multiplier=2.50,
    ),
}


NORMAL_SPAWN_WEIGHTS: dict[str, int] = {
    "D": 15,
    "C": 45,
    "B": 25,
    "A": 15,
}


SPAWN_INTERVALS: tuple[tuple[int, int, int], ...] = (
    (0, 499, 30 * 60),
    (500, 1999, 20 * 60),
    (2000, 14999, 15 * 60),
    (15000, 10**9, 10 * 60),
)


DUNGEON_LOBBY_SECONDS = 30 * 60
# Запас на итог: игрок мог войти за минуту до конца окна и ещё добивать босса
DUNGEON_FINISH_GRACE_SECONDS = 10 * 60
GROUP_AUDIT_INTERVAL = 60 * 60
PERMISSION_REMINDER_INTERVAL = 30 * 60
TRAINING_SPAWN_MIN_SECONDS = 5 * 60
TRAINING_SPAWN_MAX_SECONDS = 10 * 60
TRAINING_EASY_RATIO = 1 / 6

A_MIN_DEATH_PENALTY = 100
A_MAX_DEATH_PENALTY = 1500
A_PENALTY_LEVEL_CAP = 30

DEFAULT_DUNGEON_SLOTS = 1
MAX_DUNGEON_SLOTS = 4


def get_dungeon(code: str) -> DungeonConfig:
    code = code.upper().strip()
    try:
        return DUNGEONS[code]
    except KeyError as exc:
        raise ValueError(f"Unknown dungeon difficulty: {code}") from exc


def spawn_interval_for_members(member_count: int) -> int:
    member_count = max(0, int(member_count))

    for minimum, maximum, interval in SPAWN_INTERVALS:
        if minimum <= member_count <= maximum:
            return interval

    return SPAWN_INTERVALS[-1][2]


def a_death_penalty(level: int) -> int:
    """Level 1 gives 100 coins; level 30 gives 1500 coins."""
    level = max(1, int(level))
    normalized = min(level, A_PENALTY_LEVEL_CAP)

    spread = A_MAX_DEATH_PENALTY - A_MIN_DEATH_PENALTY
    steps = A_PENALTY_LEVEL_CAP - 1

    return min(
        A_MAX_DEATH_PENALTY,
        A_MIN_DEATH_PENALTY + round(spread * (normalized - 1) / steps),
    )
