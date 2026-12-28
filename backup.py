# -*- coding: utf-8 -*-
"""Резервная копия базы в приватном канале Телеграма.

На бесплатном PaaS диск эфемерный, поэтому при каждом деплое база начинается
с нуля. Копия лежит закреплённым документом в канале: при старте без файла
базы бот скачивает последнюю, дальше раз в BACKUP_EVERY_MIN минут заливает
свежую и перезакрепляет её.
"""
from __future__ import annotations

import asyncio
import logging
import sqlite3
import time
from pathlib import Path

from aiogram import Bot
from aiogram.types import FSInputFile

import config

logger = logging.getLogger("femboy_bot.backup")

SNAPSHOT_PATH = Path("/tmp/fem_bot-snapshot.db")
# Отметка для пульта: когда последний раз копия реально ушла в канал.
LAST_UPLOAD_PATH = Path("/tmp/fem_bot-last-backup")
LAST_COUNT_PATH = Path("/tmp/fem_bot-last-count")
# Номер прошлой копии: свежую закрепляем, старую удаляем, иначе канал
# превращается в свалку одинаковых файлов.
LAST_MESSAGE_PATH = Path("/tmp/fem_bot-last-message")


def make_snapshot(source: Path, target: Path = SNAPSHOT_PATH) -> Path:
    """Согласованная копия через VACUUM INTO: файл можно забирать на живой базе."""
    target.unlink(missing_ok=True)
    with sqlite3.connect(source) as conn:
        conn.execute("VACUUM INTO ?", (str(target),))
    return target


def user_count(path: Path) -> int | None:
    try:
        with sqlite3.connect(path) as conn:
            row = conn.execute("SELECT COUNT(*) FROM users").fetchone()
    except sqlite3.Error:
        return None
    return row[0] if row else None


def is_valid_db(path: Path) -> bool:
    try:
        with sqlite3.connect(path) as conn:
            tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    except sqlite3.Error:
        return False
    return "users" in tables


async def upload_snapshot(bot: Bot, chat_id: int, source: Path, target: Path = SNAPSHOT_PATH) -> bool:
    try:
        snapshot = await asyncio.to_thread(make_snapshot, source, target)
    except (sqlite3.Error, OSError):
        logger.exception("Не смог сделать слепок базы")
        return False

    # Пустую базу заливать нельзя: она закрепится поверх рабочего слепка,
    # и следующее восстановление поднимет пустоту вместо данных.
    count = await asyncio.to_thread(user_count, snapshot)
    if not count:
        logger.error("Слепок пустой (юзеров: %s) — не заливаю его в канал", count)
        return False

    # Резкое усыхание базы — почти всегда авария, а не жизнь: такой слепок
    # закрепится поверх рабочего и следующее восстановление поднимет обрубок.
    try:
        previous = int(LAST_COUNT_PATH.read_text().strip())
    except (OSError, ValueError):
        previous = 0
    if previous >= 20 and count < previous * 0.5:
        logger.error(
            "Слепок усох с %s до %s юзеров — не заливаю, оставляю прежний",
            previous,
            count,
        )
        return False

    try:
        previous_message = int(LAST_MESSAGE_PATH.read_text().strip())
    except (OSError, ValueError):
        previous_message = 0

    try:
        message = await bot.send_document(
            chat_id,
            FSInputFile(snapshot, filename="fem_bot.db"),
            disable_notification=True,
        )
        await bot.pin_chat_message(
            chat_id,
            message.message_id,
            disable_notification=True,
        )
    except Exception:
        logger.exception("Не смог залить резервную копию в канал %s", chat_id)
        return False

    if previous_message and previous_message != message.message_id:
        try:
            await bot.delete_message(chat_id, previous_message)
        except Exception:
            logger.warning("не смог удалить прошлую копию %s", previous_message, exc_info=True)

    for marker, value in (
        (LAST_COUNT_PATH, count),
        (LAST_UPLOAD_PATH, int(time.time())),
        (LAST_MESSAGE_PATH, message.message_id),
    ):
        try:
            marker.write_text(str(value))
        except OSError:
            logger.warning("не смог записать отметку %s", marker.name, exc_info=True)
    logger.info(
        "Резервная копия базы в канале %s (msg %s, юзеров: %s)",
        chat_id,
        message.message_id,
        count,
    )
    return True


def _drop_wal(path: Path) -> None:
    """Дорезервный -wal от прошлой базы вернёт старые страницы поверх новой."""
    for suffix in ("-wal", "-shm"):
        Path(str(path) + suffix).unlink(missing_ok=True)


def last_upload_age() -> int | None:
    try:
        return max(0, int(time.time() - float(LAST_UPLOAD_PATH.read_text().strip())))
    except (OSError, ValueError):
        return None


async def restore_snapshot(bot: Bot, chat_id: int, destination: Path) -> bool:
    try:
        chat = await bot.get_chat(chat_id)
    except Exception:
        logger.exception("Не смог прочитать канал резервных копий %s", chat_id)
        return False

    pinned = chat.pinned_message
    if pinned is None or pinned.document is None:
        logger.warning("В канале %s нет закреплённой копии базы", chat_id)
        return False

    temp = destination.with_suffix(".restore")
    try:
        file = await bot.get_file(pinned.document.file_id)
        if file.file_path is None:
            logger.warning("Телеграм не отдал путь к файлу копии")
            return False
        await bot.download_file(file.file_path, destination=temp)
    except Exception:
        logger.exception("Не смог скачать резервную копию")
        temp.unlink(missing_ok=True)
        return False

    if not is_valid_db(temp):
        logger.error("Скачанная копия не похожа на базу — оставляю пустую")
        temp.unlink(missing_ok=True)
        return False

    # Остатки WAL прошлой базы SQLite применит поверх новой и вернёт старые
    # страницы: подменяем файл только вместе с журналами.
    await asyncio.to_thread(_drop_wal, destination)
    temp.replace(destination)
    await asyncio.to_thread(_drop_wal, destination)
    logger.info("База восстановлена из канала %s (%s байт)", chat_id, destination.stat().st_size)
    return True


async def backup_loop(bot: Bot, chat_id: int, source: Path, every_min: int) -> None:
    interval = max(5, every_min) * 60
    last_stamp = -1.0
    while True:
        try:
            stamp = source.stat().st_mtime if source.exists() else 0.0
            if stamp and stamp != last_stamp:
                if await upload_snapshot(bot, chat_id, source):
                    last_stamp = stamp
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Фоновая резервная копия упала")
        await asyncio.sleep(interval)
