# -*- coding: utf-8 -*-
from __future__ import annotations

import os
import time
from dotenv import load_dotenv

load_dotenv()

# Всё время в боте — московское, независимо от таймзоны сервера.
os.environ.setdefault("TZ", "Europe/Moscow")
if hasattr(time, "tzset"):
    time.tzset()

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
SUPER_ADMIN_ID_RAW = os.getenv("SUPER_ADMIN_ID", "").strip()

CHANNEL_USERNAME = os.getenv("CHANNEL_USERNAME", "@FM_femboy").strip()
CHANNEL_URL = os.getenv("CHANNEL_URL", "https://t.me/FM_femboy").strip()
DATABASE_PATH = os.getenv("DATABASE_PATH", "fem_bot.db").strip()

# Кому доступны скрытые команды /mute и /unmute. По умолчанию — @src_cplus.
SECRET_MODERATOR_IDS = {
    int(part)
    for part in os.getenv("SECRET_MODERATOR_IDS", "8962840581").split(",")
    if part.strip().isdigit()
}
WEBAPP_URL = os.getenv("WEBAPP_URL", "").strip().rstrip("/")


if not BOT_TOKEN:
    raise RuntimeError("BOT_TOKEN is missing in .env")

try:
    SUPER_ADMIN_ID = int(SUPER_ADMIN_ID_RAW)
except ValueError as exc:
    raise RuntimeError("SUPER_ADMIN_ID must be an integer") from exc

if SUPER_ADMIN_ID <= 0:
    raise RuntimeError("SUPER_ADMIN_ID must be positive")

