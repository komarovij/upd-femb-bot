# -*- coding: utf-8 -*-
from __future__ import annotations

import asyncio
import logging
import os
from pathlib import Path

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramForbiddenError, TelegramUnauthorizedError
from aiogram.types import Message

import backup
import config
from config import BOT_TOKEN
from database import ensure_user, init_db, now, transaction
from dungeon.scheduler import start_scheduler, stop_scheduler
from handlers.admin import router as admin_router
from handlers.ai_chat import (
    model_health_worker,
    router as ai_chat_router,
    warmup_models,
)
from handlers.antispam import antispam_middleware
from handlers.artifacts import router as artifacts_router
from handlers.cards import router as cards_router
from handlers.casino import router as casino_router
from handlers.chests import router as chests_router, spawn_tumbleweed
from handlers.clans import router as clans_router
from handlers.clan_shop import router as clan_shop_router
from handlers.common import router as common_router
from handlers.dungeons import ensure_chat_registered, router as dungeons_router
from handlers.economy import router as economy_router
from handlers.moderation import router as moderation_router
from handlers.quests import router as quests_router
from handlers.secret_moderation import (
    enforce_local_mute,
    mute_until,
    notify_muted,
    permission_restore_worker,
    router as secret_moderation_router,
)
from handlers.trading import router as trading_router
from handlers.transfers import router as transfers_router
from utils import esc, remember_activity

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger("femboy_bot")

bot = Bot(
    token=BOT_TOKEN,
    default=DefaultBotProperties(
        parse_mode=ParseMode.HTML,
    ),
)
dp = Dispatcher()


@dp.message.outer_middleware()
@dp.callback_query.outer_middleware()
async def antispam_gate_middleware(handler, event, data):
    return await antispam_middleware(handler, event, data)


@dp.message.outer_middleware()
@dp.callback_query.outer_middleware()
async def mute_gate_middleware(handler, event, data):
    user = getattr(event, "from_user", None)
    if user is not None:
        until = await mute_until(user.id)
        if until:
            await enforce_local_mute(bot, event)
            await notify_muted(event, until)
            return None
    return await handler(event, data)


@dp.message.outer_middleware()
async def registration_middleware(handler, event, data):
    if isinstance(event, Message):
        try:
            if event.from_user:
                await ensure_user(
                    event.from_user.id,
                    event.from_user.username or event.from_user.full_name,
                )
                await remember_activity(event)
            if event.chat:
                chat_type = str(
                    getattr(event.chat.type, "value", event.chat.type)
                ).lower()
                if chat_type in {"group", "supergroup"}:
                    await ensure_chat_registered(event.chat.id, chat_type)
        except Exception:
            logger.exception("Activity registration error")
    return await handler(event, data)


# dungeons_router is included before common_router so /start dungeon_... is handled first.
dp.include_router(dungeons_router)
dp.include_router(common_router)
dp.include_router(economy_router)
# artifacts_router идёт раньше cards_router: «крафт щитов» — отдельная
# команда, а фильтр крафта карт ловит первый токен «крафт».
dp.include_router(artifacts_router)
dp.include_router(cards_router)
dp.include_router(quests_router)
dp.include_router(clans_router)
dp.include_router(clan_shop_router)
dp.include_router(trading_router)
dp.include_router(transfers_router)
dp.include_router(casino_router)
dp.include_router(chests_router)
dp.include_router(admin_router)
dp.include_router(secret_moderation_router)
dp.include_router(moderation_router)
# Последним: ИИ отвечает только на пинги и не должен перехватывать команды.
dp.include_router(ai_chat_router)


@dp.errors()
async def global_error_handler(event):
    cause = getattr(event, "exception", None)
    # Заблокировавший бота пользователь не баг: полный лог апдейта тут только шумит.
    if isinstance(cause, TelegramForbiddenError):
        chat = getattr(getattr(event, "update", None), "chat", None)
        logger.info("Telegram запретил отправку в чат %s: %s", getattr(chat, "id", "?"), cause.message)
        return True
    logger.exception("Event handling error: %r", event)
    return True


@dp.channel_post()
async def channel_id_hint(message: Message) -> None:
    """Подсказывает id канала: он нужен для BACKUP_CHAT_ID, из интерфейса не виден."""
    if message.chat.type != "channel" or not config.SUPER_ADMIN_ID:
        return
    try:
        await bot.send_message(
            config.SUPER_ADMIN_ID,
            f"📦 Канал <b>{esc(message.chat.title or '')}</b>\n"
            f"BACKUP_CHAT_ID=<code>{message.chat.id}</code>",
        )
    except Exception:
        logger.exception("Не смог отправить id канала админу")


async def cleanup_worker() -> None:
    while True:
        try:
            current_time = now()
            async with transaction() as db:
                await db.execute(
                    "DELETE FROM chests WHERE expires_at <= ?",
                    (current_time,),
                )
                await db.execute(
                    "DELETE FROM trades WHERE status IN ('completed', 'cancelled') OR updated_at <= ?",
                    (current_time - 86400,),
                )
                await db.execute(
                    "DELETE FROM admin_codes WHERE used = 1 OR expires_at <= ?",
                    (current_time,),
                )
                await db.execute(
                    "DELETE FROM pending_actions WHERE expires_at <= ?",
                    (current_time,),
                )
                await db.execute(
                    "DELETE FROM mutes WHERE muted_until <= ?",
                    (current_time,),
                )
        except Exception:
            logger.exception("Cleanup worker error")

        await asyncio.sleep(300)


async def inactivity_worker() -> None:
    while True:
        try:
            async with transaction() as db:
                async with db.execute(
                    """
                    SELECT chat_id, inactivity_interval, last_activity
                    FROM chats
                    WHERE chat_type IN ('group', 'supergroup')
                    """
                ) as cursor:
                    chats = await cursor.fetchall()

            for chat in chats:
                chat_id = int(chat["chat_id"])
                interval = max(
                    60,
                    min(86400, int(chat["inactivity_interval"] or 3600)),
                )
                last_activity = float(chat["last_activity"] or 0)

                if last_activity <= 0 or (now() - last_activity) < interval:
                    continue

                spawned = await spawn_tumbleweed(bot, chat_id)
                if spawned:
                    async with transaction() as db:
                        await db.execute(
                            "UPDATE chats SET last_activity = ?, last_chest_at = ? WHERE chat_id = ?",
                            (now(), now(), chat_id),
                        )
        except Exception:
            logger.exception("Inactivity worker error")

        await asyncio.sleep(60)


HEARTBEAT_PATH = Path("/tmp/femboy-bot.heartbeat")
LAST_ALERT: dict[str, float] = {}


async def notify_owner(bot: Bot, text: str, key: str, cooldown: int = 3600) -> None:
    """Пишет владельцу не чаще раза в cooldown секунд на каждую тему."""
    if not config.SUPER_ADMIN_ID:
        return
    if now() - LAST_ALERT.get(key, 0.0) < cooldown:
        return
    try:
        await bot.send_message(config.SUPER_ADMIN_ID, text)
        LAST_ALERT[key] = now()
    except Exception:
        logger.warning("не смог отправить уведомление владельцу", exc_info=True)


async def host_watch_worker(bot: Bot) -> None:
    """Ловит поломки, которые видно только снаружи: сломанный вебхук и
    засохшие резервные копии. Падение всего контейнера ловит внешний монитор."""
    while True:
        try:
            if config.BOT_MODE == "webhook":
                info = await bot.get_webhook_info()
                error_at = info.last_error_date
                if error_at and (now() - error_at.timestamp()) < 900:
                    await notify_owner(
                        bot,
                        "Helix: Телеграм не может доставить апдейты на вебхук.\n"
                        f"<code>{info.last_error_message or 'без текста ошибки'}</code>\n"
                        "Открой пульт и нажми «Перезапустить бота».",
                        key="webhook",
                    )
            if config.BACKUP_CHAT_ID:
                age = backup.last_upload_age()
                limit = max(1800, config.BACKUP_EVERY_MIN * 60 * 3)
                if age is not None and age > limit:
                    await notify_owner(
                        bot,
                        "Helix: резервная копия базы не уходит в канал "
                        f"{age // 60} мин. Проверь BACKUP_CHAT_ID и права бота в чате.",
                        key="backup",
                    )
        except Exception:
            logger.exception("host_watch_worker")
        await asyncio.sleep(300)


async def heartbeat_worker() -> None:
    while True:
        try:
            HEARTBEAT_PATH.write_text(str(int(now())))
        except OSError:
            logger.warning("не смог записать пульс", exc_info=True)
        await asyncio.sleep(30)


async def prepare() -> list[asyncio.Task]:
    """Поднимает базу и фоновые задачи. Возвращает их, чтобы потом погасить."""
    # Каталог базы может не существовать на свежем диске контейнера.
    Path(config.DATABASE_PATH).parent.mkdir(parents=True, exist_ok=True)
    # На эфемерном диске база пропадает при деплое: поднимаем её из канала.
    if config.BACKUP_CHAT_ID and not Path(config.DATABASE_PATH).exists():
        restored = await backup.restore_snapshot(
            bot, config.BACKUP_CHAT_ID, Path(config.DATABASE_PATH)
        )
        if not restored:
            logger.error(
                "База не восстановилась из канала %s: стартую с пустой, "
                "слепок закреплён в чате",
                config.BACKUP_CHAT_ID,
            )
            await notify_owner(
                bot,
                "Helix: база не восстановилась из канала, бот стартовал с пустой. "
                "Закреплённый слепок на месте — открой пульт и нажми "
                "«Восстановить из слепка».",
                key="restore_failed",
                cooldown=600,
            )
    await init_db()
    start_scheduler(bot)
    tasks = [
        asyncio.create_task(cleanup_worker(), name="cleanup_worker"),
        asyncio.create_task(inactivity_worker(), name="inactivity_worker"),
        asyncio.create_task(
            permission_restore_worker(bot),
            name="permission_restore_worker",
        ),
        asyncio.create_task(warmup_models(), name="ai_warmup"),
        asyncio.create_task(model_health_worker(), name="ai_health"),
        asyncio.create_task(heartbeat_worker(), name="heartbeat"),
        asyncio.create_task(host_watch_worker(bot), name="host_watch"),
    ]
    if config.BACKUP_CHAT_ID:
        tasks.append(
            asyncio.create_task(
                backup.backup_loop(
                    bot,
                    config.BACKUP_CHAT_ID,
                    Path(config.DATABASE_PATH),
                    config.BACKUP_EVERY_MIN,
                ),
                name="db_backup",
            )
        )
    return tasks


async def shutdown(tasks: list[asyncio.Task]) -> None:
    await stop_scheduler()
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)


async def start_webhook() -> None:
    await bot.set_webhook(
        config.WEBHOOK_URL,
        secret_token=config.WEBHOOK_SECRET or None,
        allowed_updates=dp.resolve_used_update_types(),
        drop_pending_updates=False,
    )
    logger.info("Bot started successfully! вебхук: %s", config.WEBHOOK_URL)


async def main() -> None:
    if config.BOT_MODE == "webhook":
        raise RuntimeError(
            "BOT_MODE=webhook: бота держит API-процесс, отдельный поллер запускать нельзя"
        )
    tasks = await prepare()
    try:
        await bot.delete_webhook(drop_pending_updates=True)
        logger.info("Bot started successfully!")
        await dp.start_polling(
            bot,
            allowed_updates=dp.resolve_used_update_types(),
        )
    finally:
        await shutdown(tasks)
        await bot.session.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("Bot stopped")
    except TelegramUnauthorizedError:
        # Отпечаток нужен, чтобы сверить токен с оригиналом: глазом опечатку
        # вида o/Q или l/1 в 46-символьной строке не поймать.
        logger.error(
            "Telegram отклонил BOT_TOKEN (длина %d, вид %s…%s): сверь с токеном "
            "из @BotFather и вставляй копипастом, без набора руками",
            len(BOT_TOKEN),
            BOT_TOKEN[:10],
            BOT_TOKEN[-4:],
        )
