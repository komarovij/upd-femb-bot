from __future__ import annotations

import logging
import time
from collections import deque

from aiogram.types import CallbackQuery

from config import SECRET_MODERATOR_IDS, SUPER_ADMIN_ID

logger = logging.getLogger("femboy_bot.antispam")

WINDOW_SECONDS = 10.0
MAX_ACTIONS = 10
PENALTY_SECONDS = 20.0
ALERT_COOLDOWN = 30.0
CLEANUP_THRESHOLD = 2000

_hits: dict[int, deque[float]] = {}
_penalty: dict[int, float] = {}
_alerted: dict[int, float] = {}


def is_exempt(user_id: int) -> bool:
    return user_id == SUPER_ADMIN_ID or user_id in SECRET_MODERATOR_IDS


def _prune(current: float) -> None:
    if len(_hits) < CLEANUP_THRESHOLD:
        return

    for user_id in [uid for uid, hits in _hits.items() if not hits]:
        _hits.pop(user_id, None)

    for user_id in [uid for uid, until in _penalty.items() if until <= current]:
        _penalty.pop(user_id, None)


def register_hit(user_id: int) -> float:
    """Считает действие и возвращает остаток блокировки в секундах (0 — можно)."""
    current = time.time()

    until = _penalty.get(user_id, 0.0)
    if until > current:
        return until - current

    _prune(current)

    hits = _hits.setdefault(user_id, deque())
    while hits and current - hits[0] > WINDOW_SECONDS:
        hits.popleft()

    hits.append(current)

    if len(hits) > MAX_ACTIONS:
        hits.clear()
        _penalty[user_id] = current + PENALTY_SECONDS
        logger.info(
            "Антиспам: %s придержан на %.0f c",
            user_id,
            PENALTY_SECONDS,
        )
        return PENALTY_SECONDS

    return 0.0


async def antispam_middleware(handler, event, data):
    user = getattr(event, "from_user", None)

    if user is None or is_exempt(user.id):
        return await handler(event, data)

    left = register_hit(user.id)

    if left <= 0:
        return await handler(event, data)

    if isinstance(event, CallbackQuery):
        current = time.time()
        notify = current - _alerted.get(user.id, 0.0) > ALERT_COOLDOWN

        try:
            if notify:
                _alerted[user.id] = current
                await event.answer(
                    f"\u26a0\ufe0f \u0421\u043b\u0438\u0448\u043a\u043e\u043c \u0447\u0430\u0441\u0442\u043e. "
                    f"\u041f\u043e\u0434\u043e\u0436\u0434\u0438 {int(left) + 1} \u0441.",
                    show_alert=True,
                )
            else:
                await event.answer()
        except Exception:
            logger.debug("Не удалось ответить на отфильтрованный callback", exc_info=True)

    return None
