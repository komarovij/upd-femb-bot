# -*- coding: utf-8 -*-
"""Живые данные бота для ИИ: профиль автора, топ, магазин, открытые лобби.

Модели нужны настоящие цифры, иначе на «сколько у меня монет» она выдумывает.
Здесь только чтение из своей базы: никаких запросов из текста, никакой записи.
"""
import logging

import config
from database import connect, now
from utils import safe_float, safe_int

logger = logging.getLogger("femboy_bot.ai_context")

VIP_COIN_PRICES = {1: 1500, 7: 4500, 30: 10000}
TRIGGERS = {
    "profile": ("сколько у меня", "мой баланс", "мой профиль", "профиль", "мои монеты",
                "баланс", "у меня монет", "у меня фемк", "мой уровень", "какой у меня"),
    "daily": ("дейлик", "ежедневн", "бонус за вход", "серия"),
    "top": ("топ", "рейтинг", "богат", "лидер"),
    "shop": ("магазин", "купить", "цена", "стоит", "вип", "vip"),
    "dungeon": ("лобби", "подземель", "данж"),
}
DUNGEON_TITLES = {
    "E": "обучающий",
    "D": "лёгкий",
    "C": "средний",
    "B": "сложный",
    "A": "хардкор",
}


def _wants(text: str, key: str) -> bool:
    lowered = (text or "").lower()
    return any(word in lowered for word in TRIGGERS[key])


def is_about_data(text: str) -> bool:
    """Вопрос про цифры бота: за таким в интернет не ходим."""
    return any(_wants(text, key) for key in ("profile", "daily", "top", "shop", "dungeon"))


def _duration(seconds: int) -> str:
    hours, minutes = divmod(max(0, int(seconds)), 3600)
    minutes //= 60
    if hours:
        return f"{hours} ч {minutes} мин"
    return f"{minutes} мин"


async def _author_block(user_id: int) -> str:
    async with connect() as db:
        async with db.execute(
            "SELECT femcoins, level, experience, daily_streak, last_daily_time, "
            "vip_until FROM users WHERE user_id = ?",
            (user_id,),
        ) as cursor:
            user = await cursor.fetchone()
        if user is None:
            return ""
        async with db.execute(
            "SELECT c.name, c.level FROM clan_members m "
            "JOIN clans c ON c.clan_id = m.clan_id WHERE m.user_id = ?",
            (user_id,),
        ) as cursor:
            clan = await cursor.fetchone()

    moment = now()
    vip = safe_float(user["vip_until"]) > moment
    interval = 22 * 3600 if vip else 24 * 3600
    last_daily = safe_float(user["last_daily_time"])
    left = interval - (moment - last_daily) if last_daily else 0

    parts = [
        f"фемкоины: {safe_int(user['femcoins'])}",
        f"уровень: {safe_int(user['level'])} (опыт {safe_int(user['experience'])})",
        f"серия дейлика: {safe_int(user['daily_streak'])} дн.",
        "VIP активен" if vip else "VIP нет",
        f"дейлик доступен через {_duration(left)}" if left > 0 else "дейлик можно брать",
    ]
    if clan is not None:
        parts.append(f"клан «{clan['name']}» {safe_int(clan['level'])} ур.")
    return ", ".join(parts)


async def _top_block() -> str:
    async with connect() as db:
        async with db.execute(
            "SELECT username, femcoins FROM users ORDER BY femcoins DESC LIMIT 5"
        ) as cursor:
            rows = await cursor.fetchall()
    if not rows:
        return ""
    line = ", ".join(
        f"{index + 1}. {row['username'] or 'без ника'} — {safe_int(row['femcoins'])}"
        for index, row in enumerate(rows)
    )
    return f"топ по фемкоинам: {line}"


def _shop_block() -> str:
    prices = ", ".join(
        f"{days} дн. — {price} 🪙" for days, price in VIP_COIN_PRICES.items()
    )
    return (
        f"магазин: VIP за фемкоины ({prices}), VIP и фемкоины за звёзды, "
        "разделы с картами, клинками, щитами и бронёй; покупки открываются в личке"
    )


async def _dungeon_block() -> str:
    async with connect() as db:
        async with db.execute(
            "SELECT difficulty, COUNT(*) AS total FROM dungeon_runs "
            "WHERE status = 'lobby' AND expires_at > ? GROUP BY difficulty",
            (now(),),
        ) as cursor:
            rows = await cursor.fetchall()
    if not rows:
        return "открытых лобби данжей сейчас нет"
    line = ", ".join(
        f"{DUNGEON_TITLES.get(row['difficulty'], row['difficulty'])} — {row['total']}"
        for row in rows
    )
    return f"открытые лобби: {line}"


async def build(text: str, user_id: int) -> str:
    """Справка для промпта: профиль автора всегда, остальное — по теме вопроса."""
    blocks: list[str] = []
    try:
        author = await _author_block(user_id)
        if author:
            blocks.append(f"профиль автора: {author}")
        if _wants(text, "top"):
            top = await _top_block()
            if top:
                blocks.append(top)
        if _wants(text, "shop") or _wants(text, "daily"):
            blocks.append(_shop_block())
        if _wants(text, "dungeon"):
            blocks.append(await _dungeon_block())
    except Exception:
        logger.warning("справка не собралась", exc_info=True)
        return ""
    if not blocks:
        return ""
    return (
        "\n\nЖивые данные бота (только что из базы, опирайся на них и не выдумывай цифры):\n- "
        + "\n- ".join(blocks)
    )
