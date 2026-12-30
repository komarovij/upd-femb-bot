# -*- coding: utf-8 -*-
from __future__ import annotations

import hashlib
import hmac
import os
import time
from dotenv import load_dotenv

load_dotenv()

# Всё время в боте — московское, независимо от таймзоны сервера.
os.environ.setdefault("TZ", "Europe/Moscow")
if hasattr(time, "tzset"):
    time.tzset()

def _secret(value: str) -> str:
    """Токен из панели PaaS приезжает с невидимым мусором: NBSP, zero-width,
    перевод строки. Оставляем только ASCII без пробелов."""
    return "".join(ch for ch in value if ch.isascii() and not ch.isspace())


BOT_TOKEN = _secret(os.getenv("BOT_TOKEN", ""))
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

# Как бот получает апдейты. webhook нужен на бесплатном PaaS: спящий инстанс
# будит сам Телеграм своим POST, а не внешний пингер.
BOT_MODE = os.getenv("BOT_MODE", "polling").strip().lower()
def _webhook_secret() -> str:
    """Без секрета эндпоинт вебхука принимает чужие апдейты: любой может
    прислать сообщение от имени владельца и выполнить админские команды.
    Поэтому по умолчанию секрет выводится из токена бота — его знают только
    Телеграм и наш процесс, отдельная переменная не нужна."""
    explicit = _secret(os.getenv("WEBHOOK_SECRET", ""))
    if explicit:
        return explicit
    if not BOT_TOKEN:
        return ""
    return hmac.new(
        BOT_TOKEN.encode("utf-8"), b"helix-webhook", hashlib.sha256
    ).hexdigest()[:40]


WEBHOOK_SECRET = _webhook_secret()
WEBHOOK_URL = os.getenv("WEBHOOK_URL", "").strip() or (
    f"{WEBAPP_URL}/telegram/webhook" if WEBAPP_URL else ""
)

# Бесплатный инстанс Render засыпает через 15 минут без запросов. Цикл самопинга
# бьёт по своему же публичному /health и не даёт ему уснуть, пока процесс жив.
SELF_PING = os.getenv("SELF_PING", "1").strip().lower() not in {"0", "false", "no", "off"}
SELF_PING_EVERY = int(os.getenv("SELF_PING_EVERY", "300") or 300)

# Нейросеть для /ai on: ключ живёт только в .env, в репозиторий не попадает.
AI_API_KEY = os.getenv("AI_API_KEY", "").strip()
AI_API_URL = os.getenv(
    "AI_API_URL",
    "https://integrate.api.nvidia.com/v1/chat/completions",
).strip()
AI_MODEL = os.getenv("AI_MODEL", "z-ai/glm-latest:free").strip()
AI_MODEL_EXECUTOR = os.getenv(
    "AI_MODEL_EXECUTOR",
    "z-ai/glm-latest:free",
).strip()
AI_MAX_TOKENS = int(os.getenv("AI_MAX_TOKENS", "900") or 900)
AI_MAX_TOKENS_DEEP = int(os.getenv("AI_MAX_TOKENS_DEEP", "1600") or 1600)
AI_MODEL_FAST = os.getenv("AI_MODEL_FAST", "z-ai/glm-5.3-flash").strip()
AI_MODEL_FALLBACK = os.getenv("AI_MODEL_FALLBACK", "z-ai/glm-5.3").strip()
# Зрячая модель для фото и стикеров: текстовая картинку не разберёт.
AI_MODEL_VISION = os.getenv("AI_MODEL_VISION", "").strip()
# Резервный провайдер: свой адрес и ключ, включается, когда основной молчит.
# Нужен, чтобы смена основного ключа не оставляла бота без ответов.
AI_BACKUP_API_KEY = os.getenv("AI_BACKUP_API_KEY", "").strip()
AI_BACKUP_API_URL = os.getenv("AI_BACKUP_API_URL", "").strip()
AI_BACKUP_MODEL = os.getenv("AI_BACKUP_MODEL", "").strip()
AI_BACKUP_API_KIND = os.getenv("AI_BACKUP_API_KIND", "auto").strip().lower()

# Сколько запросов к ИИ в день даёт один человек и что добавляет ВИП.
AI_LIMIT_FREE = int(os.getenv("AI_LIMIT_FREE", "20") or 20)
AI_LIMIT_VIP = int(os.getenv("AI_LIMIT_VIP", "100") or 100)
AI_REASONING_BUDGET = int(os.getenv("AI_REASONING_BUDGET", "2048") or 2048)
# auto — понять по URL: googleapis идёт нативным протоколом, остальное OpenAI-совместимым.
AI_API_KIND = os.getenv("AI_API_KIND", "auto").strip().lower()
# off — не думать перед ответом: в чате важна секунда, а не рассуждение.
AI_THINKING = os.getenv("AI_THINKING", "off").strip().lower()
# repetition_penalty и chat_template_kwargs понимают не все провайдеры: шлём их
# всем, кроме Google, иначе каждый запрос начинается с лишнего круга на 400.
AI_EXTRAS = os.getenv("AI_EXTRAS", "auto").strip().lower()
# Для моделей с размышлениями: low отдаёт ответ быстро, high — точнее и дороже.
AI_REASONING_EFFORT = os.getenv("AI_REASONING_EFFORT", "").strip().lower()
AI_WEB_ENABLED = os.getenv("AI_WEB_ENABLED", "1").strip().lower() not in {
    "0", "false", "no", "off",
}

# Приватный канал для резервных копий базы: на бесплатном хостинге диск
# стирается при деплое, и без этого юзеры, кланы и промокоды обнуляются.
BACKUP_CHAT_ID = int(os.getenv("BACKUP_CHAT_ID", "0") or 0)
BACKUP_EVERY_MIN = int(os.getenv("BACKUP_EVERY_MIN", "60") or 60)

# Куда уходят карточки жалоб: приватный канал модерации, иначе — в личку админам.
MOD_CHANNEL_ID = int(os.getenv("MOD_CHANNEL_ID", "0") or 0)
# Кому открыт /secure — юзернеймы без @, через запятую.
SECURITY_USERNAMES = {
    part.strip().lstrip("@").lower()
    for part in os.getenv("SECURITY_USERNAMES", "src_cplus").split(",")
    if part.strip()
}


if not BOT_TOKEN:
    raise RuntimeError("BOT_TOKEN is missing in .env")

try:
    SUPER_ADMIN_ID = int(SUPER_ADMIN_ID_RAW)
except ValueError as exc:
    raise RuntimeError("SUPER_ADMIN_ID must be an integer") from exc

if SUPER_ADMIN_ID <= 0:
    raise RuntimeError("SUPER_ADMIN_ID must be positive")

