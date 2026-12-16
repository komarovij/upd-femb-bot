from __future__ import annotations

import asyncio
import html
import json
import logging
import re
import time
from collections import deque
from pathlib import Path
from typing import Optional

import aiohttp
from aiogram import Bot, Router
from aiogram.types import Message

import config
from config import SECRET_MODERATOR_IDS
from database import connect, now, transaction
from utils import command_is, esc

router = Router()
logger = logging.getLogger("femboy_bot.ai")

REQUEST_TIMEOUT = 120
WEB_TIMEOUT = 8
HISTORY_SIZE = 6
MESSAGE_LIMIT = 3800
CHAT_COOLDOWN = 2.0
TRIGGER_WORDS = ("helix", "хеликс", "хеликс1", "хеликс 1")
NAME_PROMPT = (
    "Тебя зовут Helix 1.6. Если спрашивают имя — отвечай «Helix 1.6». "
    "Никогда не задавай вопросов."
)

HISTORY: dict[int, deque[dict]] = {}
CHAT_LOG: dict[int, deque[str]] = {}
CHAT_LOG_SIZE = 12
RECENT_IN_PROMPT = 6
_last_answer_at: dict[int, float] = {}
_ping_times: dict[tuple[int, int], deque[float]] = {}
_spam: dict[tuple[int, str], deque[tuple[float, str]]] = {}
_last_hint_at: dict[int, float] = {}
_cached_username: Optional[str] = None

WEATHER_CODES = {
    0: "ясно", 1: "почти ясно", 2: "переменная облачность", 3: "пасмурно",
    45: "туман", 48: "изморозь", 51: "слабая морось", 53: "морось",
    55: "сильная морось", 61: "небольшой дождь", 63: "дождь", 65: "сильный дождь",
    66: "ледяной дождь", 67: "сильный ледяной дождь", 71: "небольшой снег",
    73: "снег", 75: "сильный снег", 77: "снежная крупа", 80: "ливни",
    81: "сильные ливни", 82: "очень сильные ливни", 85: "снегопад",
    86: "сильный снегопад", 95: "гроза", 96: "гроза с градом", 99: "сильная гроза с градом",
}

CURRENCY_WORDS = ("курс", "доллар", "евро", "юань", "валют", "бакс")
WEATHER_WORDS = ("погода", "погоду", "погоде", "температура", "градус")
WEATHER_STOP = {
    "погода", "погоду", "погоде", "какая", "какой", "какое", "сейчас", "сегодня",
    "завтра", "в", "во", "на", "что", "ли", "и", "а", "у", "по", "с",
}


def is_secret_moderator(user_id: int) -> bool:
    return user_id in SECRET_MODERATOR_IDS


async def ai_enabled(chat_id: int) -> bool:
    async with connect() as db:
        async with db.execute(
            "SELECT enabled FROM ai_chats WHERE chat_id = ?",
            (chat_id,),
        ) as cursor:
            row = await cursor.fetchone()

    return bool(row and int(row["enabled"]))


async def set_ai_enabled(chat_id: int, enabled: bool, by: int) -> None:
    async with transaction() as db:
        await db.execute(
            """
            INSERT INTO ai_chats (chat_id, enabled, updated_by, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(chat_id) DO UPDATE SET
                enabled = excluded.enabled,
                updated_by = excluded.updated_by,
                updated_at = excluded.updated_at
            """,
            (chat_id, int(enabled), by, now()),
        )


async def _fetch(url: str, *, params: Optional[dict] = None) -> str:
    timeout = aiohttp.ClientTimeout(total=WEB_TIMEOUT)

    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with session.get(
            url,
            params=params,
            headers={"User-Agent": "Mozilla/5.0 (compatible; HelixBot/1.0)"},
        ) as response:
            if response.status != 200:
                return ""
            return await response.text(errors="ignore")


def _strip_tags(raw: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", raw)).strip()


FENCE = re.compile(r"```.*?```", re.S)


def _outside_fences(text: str, fn) -> str:
    fences = FENCE.findall(text)
    parts = FENCE.split(text)
    out = []
    for index, part in enumerate(parts):
        out.append(fn(part))
        if index < len(fences):
            out.append(fences[index])
    return "".join(out)


def to_plain(text: str) -> str:
    return _outside_fences(text, _plain_text)


def _plain_text(text: str) -> str:
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    text = re.sub(r"`([^`]+)`", r"\1", text)
    text = re.sub(r"^#{1,6}\s*", "", text, flags=re.M)

    lines = []
    for line in text.splitlines():
        stripped = line.strip()
        if re.fullmatch(r"[-*_\s]{3,}", stripped):
            continue
        if re.match(r"^\*?\s*(Примечание|P\.?S\.?|Источник)", stripped, re.IGNORECASE):
            continue
        if stripped.startswith("|"):
            if re.fullmatch(r"\|?[\s:|-]+\|?", stripped) and "-" in stripped:
                continue
            cells = [cell.strip() for cell in stripped.strip("|").split("|")]
            cells = [cell for cell in cells if cell]
            if cells:
                lines.append("• " + " — ".join(cells))
            continue
        lines.append(line)

    text = "\n".join(lines)
    text = re.sub(r"\n{3,}", "\n\n", text)
    # «Удачи tomorrow? Нет, удачи завтра» — модель поправила сама себя.
    text = re.sub(r"[^.!?\n]*\?\s*Нет,\s*", "", text, count=1)
    if text[:1].islower():
        text = text[:1].upper() + text[1:]

    seen: set[str] = set()
    kept = []
    for sentence in re.split(r"(?<=[.!?…])\s+", text):
        key = re.sub(r"\W+", "", sentence.lower())
        if len(key) >= 12 and key in seen:
            continue
        seen.add(key)
        kept.append(sentence)

    return " ".join(kept).strip()


def split_message(text: str, limit: int = MESSAGE_LIMIT) -> list[str]:
    if len(text) <= limit:
        return [text]

    parts: list[str] = []
    current: list[str] = []
    open_fence: str | None = None
    size = 0

    for line in text.splitlines():
        closing = 4 if open_fence else 0
        if size + len(line) + 1 + closing > limit and current:
            parts.append("\n".join(current) + ("\n```" if open_fence else ""))
            current = [open_fence] if open_fence else []
            size = len(open_fence) + 1 if open_fence else 0

        current.append(line)
        size += len(line) + 1

        markers = line.count("```")
        if markers % 2:
            if open_fence:
                open_fence = None
            else:
                language = line.split("```", 1)[1].strip()
                open_fence = "```" + (language if language.isalpha() else "")

    if current:
        parts.append("\n".join(current))

    return [part for part in parts if part.strip()]


def _trim(text: str, limit: int) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) <= limit:
        return text
    return text[:limit].rsplit(" ", 1)[0] + "…"


async def _wiki_search(query: str) -> list[str]:
    try:
        payload = await _fetch(
            "https://ru.wikipedia.org/w/api.php",
            params={
                "action": "query",
                "list": "search",
                "srsearch": query,
                "format": "json",
                "srlimit": "2",
            },
        )
        data = json.loads(payload) if payload else {}
    except Exception:
        return []

    return [str(item.get("title", "")) for item in data.get("query", {}).get("search", [])[:2]]


async def _wiki_extract(title: str) -> str:
    try:
        payload = await _fetch(
            "https://ru.wikipedia.org/w/api.php",
            params={
                "action": "query",
                "prop": "extracts",
                "exintro": "1",
                "explaintext": "1",
                "redirects": "1",
                "format": "json",
                "titles": title,
            },
        )
        data = json.loads(payload) if payload else {}
    except Exception:
        return ""

    for page in data.get("query", {}).get("pages", {}).values():
        extract = str(page.get("extract", "")).strip()
        if extract:
            return _trim(extract, 600)

    return ""


async def _wikipedia(query: str) -> list[str]:
    titles = await _wiki_search(query)
    if not titles:
        return []

    extracts = await asyncio.gather(*(_wiki_extract(title) for title in titles))
    return [
        f"{title}: {extract}"
        for title, extract in zip(titles, extracts)
        if extract
    ]


NEWS_FEEDS = (
    "https://lenta.ru/rss/news",
    "https://rssexport.rbc.ru/rbcnews/news/30/full.rss",
)
TECH_FEEDS = (
    "https://habr.com/ru/rss/news/",
    "https://dtf.ru/rss",
)


async def _feed_headlines(url: str, limit: int = 4) -> list[str]:
    try:
        payload = await _fetch(url)
    except Exception:
        return []

    if not payload:
        return []

    headlines = []
    for item in re.findall(r"<item>(.*?)</item>", payload, re.S)[:limit]:
        title = re.search(r"<title>(.*?)</title>", item, re.S)
        if not title:
            continue
        headline = re.sub(r"\s+-\s+[^-]{2,40}$", "", _strip_tags(title.group(1)))
        if headline:
            headlines.append(_trim(headline, 110))

    return headlines


async def _top_news(limit: int = 4) -> list[str]:
    results = await asyncio.gather(*(_feed_headlines(url, limit) for url in NEWS_FEEDS))
    headlines: list[str] = []
    for chunk in results:
        for headline in chunk:
            if headline not in headlines:
                headlines.append(headline)

    return headlines[:limit]


GAME_WORDS = ("игр", "гейм", "steam", "playstation", "xbox", "релиз", "патч")


async def _news(query: str) -> list[str]:
    if any(word in query.lower() for word in GAME_WORDS):
        results = await asyncio.gather(*(_feed_headlines(url, 3) for url in TECH_FEEDS))
        headlines: list[str] = []
        for chunk in results:
            for headline in chunk:
                if headline not in headlines:
                    headlines.append(headline)
        if headlines:
            return headlines[:3]

    if len(query) >= 4:
        try:
            payload = await _fetch(
                "https://news.google.com/rss/search",
                params={"q": query, "hl": "ru", "gl": "RU", "ceid": "RU:ru"},
            )
        except Exception:
            payload = ""

        if payload:
            headlines = []
            for item in re.findall(r"<item>(.*?)</item>", payload, re.S)[:3]:
                title = re.search(r"<title>(.*?)</title>", item, re.S)
                if not title:
                    continue
                headline = re.sub(r"\s+-\s+[^-]{2,40}$", "", _strip_tags(title.group(1)))
                if headline:
                    headlines.append(_trim(headline, 110))

            if headlines:
                return headlines

    return await _top_news()


async def _currency() -> str:
    try:
        payload = await _fetch("https://www.cbr-xml-daily.ru/daily_json.js")
        data = json.loads(payload) if payload else {}
    except Exception:
        return ""

    valutes = data.get("Valute") or {}
    parts = []
    for code, name in (("USD", "доллар"), ("EUR", "евро"), ("CNY", "юань")):
        item = valutes.get(code)
        if not item:
            continue
        value = item.get("Value")
        if value is None:
            continue
        parts.append(f"{name} {value:.2f} ₽")

    if not parts:
        return ""

    return f"Курс ЦБ РФ на {str(data.get('Date', ''))[:10]}: " + ", ".join(parts)


CITY_ALIASES = {
    "москв": (55.7558, 37.6173, "Москва"),
    "питер": (59.9343, 30.3351, "Санкт-Петербург"),
    "спб": (59.9343, 30.3351, "Санкт-Петербург"),
    "петербург": (59.9343, 30.3351, "Санкт-Петербург"),
    "новосибирск": (55.0084, 82.9357, "Новосибирск"),
    "екатеринбург": (56.8389, 60.6057, "Екатеринбург"),
    "казан": (55.7963, 49.1088, "Казань"),
    "киев": (50.4501, 30.5234, "Киев"),
    "минск": (53.9006, 27.5590, "Минск"),
    "алматы": (43.2220, 76.8512, "Алматы"),
}


def _city_hint(query: str) -> tuple[float, float, str] | None:
    for alias, place in CITY_ALIASES.items():
        if alias in query.lower():
            return place

    return None


async def _weather(query: str) -> str:
    words = [
        word for word in re.findall(r"[\w\-]+", query.lower())
        if word not in WEATHER_STOP and not word.isdigit()
    ]
    city = " ".join(words).strip()
    if not city:
        return ""

    hint = _city_hint(query)
    if hint:
        return await _weather_at(hint[0], hint[1], hint[2])

    try:
        payload = await _fetch(
            "https://geocoding-api.open-meteo.com/v1/search",
            params={"name": city, "count": "1", "language": "ru", "format": "json"},
        )
        data = json.loads(payload) if payload else {}
    except Exception:
        return ""

    results = data.get("results") or []
    if not results:
        return ""

    place = results[0]
    return await _weather_at(place["latitude"], place["longitude"], place.get("name") or city)


async def _weather_at(latitude: float, longitude: float, name: str) -> str:
    try:
        payload = await _fetch(
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude": latitude,
                "longitude": longitude,
                "current": "temperature_2m,apparent_temperature,weather_code,wind_speed_10m",
                "timezone": "auto",
            },
        )
        forecast = json.loads(payload) if payload else {}
    except Exception:
        return ""

    current = forecast.get("current") or {}
    if not current:
        return ""

    code = int(current.get("weather_code", -1))
    description = WEATHER_CODES.get(code, "без описания")

    return (
        f"Погода в {name} сейчас: {description}, {current.get('temperature_2m')}°C "
        f"(ощущается {current.get('apparent_temperature')}°C), "
        f"ветер {current.get('wind_speed_10m')} км/ч."
    )


SMALL_TALK = (
    "привет", "прив", "здарова", "здорово", "хай", "ку", "как дела", "как сам",
    "как ты", "чё как", "что как", "доброе утро", "спокойной ночи", "как жизнь",
    "кто ты", "ты кто", "как тебя зовут", "тебя зовут", "что ты умеешь",
    "как у тебя дела", "что делаешь", "чё делаешь",
)


NEWS_STOP = {
    "а", "и", "но", "что", "как", "где", "когда", "почему", "зачем", "это", "там",
    "тут", "сейчас", "сегодня", "по", "про", "на", "в", "во", "с", "со", "у", "о",
    "об", "ли", "же", "бы", "мне", "ты", "вы", "мы", "он", "она", "они", "новостям",
    "новости", "новостей", "новость", "нового", "расскажи", "скажи", "подскажи",
    "кратко", "коротко", "вообще", "вообщем", "короче", "плиз", "пожалуйста",
}


def _search_query(text: str) -> str:
    words = [
        word for word in re.findall(r"[\w\-]+", text.lower())
        if word not in NEWS_STOP and len(word) > 2
    ]
    return " ".join(words).strip()


async def _no_items() -> list[str]:
    return []


def _needs_web(text: str) -> bool:
    lowered = text.lower().strip()

    if any(word in lowered for word in SMALL_TALK):
        return False

    if re.search(r"\d\s*[-+*/]\s*\d", text):
        return False

    keys = (
        "новост", "курс", "доллар", "евро", "погода", "пробк", "что случилось",
        "кто такой", "кто такая", "кто такие", "сколько стоит", "что такое",
        "последн", "свежие данные", "2026",
    )
    if any(key in lowered for key in keys):
        return True

    question_words = ("что", "кто", "где", "когда", "почему", "зачем", "сколько", "какой", "какая")
    return "?" in text and any(word in lowered.split() for word in question_words)


async def web_context(query: str) -> str:
    if not config.AI_WEB_ENABLED or len(query) < 4:
        return ""

    lowered = query.lower()
    search = _search_query(query)
    tasks = [_wikipedia(search) if search else _no_items(), _news(search)]

    if any(word in lowered for word in CURRENCY_WORDS):
        tasks.append(_currency())
    if any(word in lowered for word in WEATHER_WORDS):
        tasks.append(_weather(query))

    results = await asyncio.gather(*tasks, return_exceptions=True)
    wiki = results[0] if isinstance(results[0], list) else []
    news = results[1] if isinstance(results[1], list) else []

    if not news:
        news = await _top_news()
    extra = [item for item in results[2:] if isinstance(item, str) and item]

    parts = []
    if extra:
        parts.append("\n".join(f"- {line}" for line in extra))
    if news:
        parts.append("Новости:\n" + "\n".join(f"- {line}" for line in news))
    if wiki:
        parts.append("Справка:\n" + "\n".join(f"- {line}" for line in wiki))

    if not parts:
        return ""

    stamp = time.strftime("%d.%m.%Y %H:%M", time.localtime())
    return f"Свежие данные из интернета на {stamp}:\n" + "\n".join(parts)


CLICHE_QUESTIONS = (
    "чем займёмся", "чем займемся", "что делаем", "что будем делать", "чем заняться",
    "о чём поговорим", "о чем поговорим", "чем могу помочь", "что хочешь обсудить",
    "что нового", "как сам", "как дела", "а ты как", "что скажешь", "чем помочь",
    "как настроение", "что происходит",
)


def strip_questions(text: str) -> str:
    return _outside_fences(text, _strip_questions)


def _strip_questions(text: str) -> str:
    sentences = [part.strip() for part in re.split(r"(?<=[.!?…])\s+", text) if part.strip()]

    kept = []
    for sentence in sentences:
        lowered = sentence.lower().strip(" .!?…")
        if any(lowered.startswith(cliche) for cliche in CLICHE_QUESTIONS):
            continue
        kept.append(sentence)

    while kept and kept[-1].rstrip().endswith(("?", "…?")):
        kept.pop()

    result = " ".join(kept).strip()
    if result and not result.endswith((".", "!", "…", ":", ")", "`")):
        result += "."
    return result


async def _stream_answer(
    messages: list[dict],
    *,
    max_tokens: int,
    temperature: float = 0.7,
    model: str = "",
) -> str:
    payload = {
        "model": model or config.AI_MODEL,
        "messages": messages,
        "max_tokens": max_tokens,
        "stream": True,
        "temperature": temperature,
        "top_p": 0.95,
        # Без этого модель уходит в размышления и возвращает пустой ответ.
        "chat_template_kwargs": {"enable_thinking": False},
    }
    headers = {
        "Authorization": f"Bearer {config.AI_API_KEY}",
        "Accept": "text/event-stream",
        "Content-Type": "application/json",
    }

    pieces: list[str] = []
    timeout = aiohttp.ClientTimeout(total=REQUEST_TIMEOUT)

    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with session.post(config.AI_API_URL, headers=headers, json=payload) as response:
            if response.status != 200:
                body = await response.text(errors="ignore")
                logger.warning("ИИ ответил %s: %s", response.status, body[:300])
                return ""

            async for raw in response.content:
                line = raw.decode("utf-8", "ignore").strip()
                if not line.startswith("data:"):
                    continue

                chunk = line[5:].strip()
                if chunk == "[DONE]":
                    break

                try:
                    data = json.loads(chunk)
                except ValueError:
                    continue

                for choice in data.get("choices", []):
                    piece = (choice.get("delta") or {}).get("content")
                    if piece:
                        pieces.append(piece)

    return "".join(pieces).strip()


async def ask_model(chat_id: int, user_text: str, author: str) -> str | None:
    history = HISTORY.setdefault(chat_id, deque(maxlen=HISTORY_SIZE))

    if repeated_spam(chat_id, author, user_text):
        logger.info("Молчу: одно и то же третий раз")
        return None

    own_line = f"{author}: {user_text[:160]}" if user_text else ""
    recent = [
        line for line in CHAT_LOG.get(chat_id, ())
        if not (own_line and line.startswith(own_line))
    ]
    chat_tail = "\n".join(recent[-RECENT_IN_PROMPT:])

    messages = [{"role": "system", "content": NAME_PROMPT}]
    messages.extend(history)

    query = user_text
    if not query and chat_tail:
        query = re.sub(r"^[^:]{1,40}:\s*", "", chat_tail.splitlines()[-1])

    context = await web_context(query) if _needs_web(query) else ""

    if user_text:
        content = f"{author}: {user_text}"
    else:
        content = f"{author} пинганул тебя без вопроса. Ответь на последнее сообщение чата."

    if chat_tail:
        content = f"{content}\n\nПоследние сообщения в чате:\n{chat_tail}"
    if context:
        content = f"{content}\n\n{context}"

    messages.append({"role": "user", "content": content})

    text = await _stream_answer(messages, max_tokens=config.AI_MAX_TOKENS)

    if not text and config.AI_MODEL_FALLBACK:
        logger.warning("Основная модель не ответила, пробую резервную")
        text = await _stream_answer(
            messages,
            max_tokens=config.AI_MAX_TOKENS,
            model=config.AI_MODEL_FALLBACK,
        )

    if text:
        history.append({"role": "user", "content": content})
        history.append({"role": "assistant", "content": text})

    return text


def repeated_spam(chat_id: int, author: str, text: str) -> bool:
    key = (chat_id, author)
    stamp = re.sub(r"\W+", "", (text or "").lower())
    if not stamp:
        return False

    now = time.time()
    seen = _spam.setdefault(key, deque(maxlen=6))
    seen.append((now, stamp))
    return len([t for t, s in seen if now - t < 300 and s == stamp]) >= 3


def pestered(chat_id: int, user_id: int) -> bool:
    now = time.time()
    times = _ping_times.setdefault((chat_id, user_id), deque(maxlen=8))
    times.append(now)
    recent = [t for t in times if now - t < 120]
    return len(recent) >= 4


async def _typing_until(bot: Bot, chat_id: int, task: asyncio.Task) -> None:
    while not task.done():
        try:
            await bot.send_chat_action(chat_id, "typing")
        except Exception:
            pass
        await asyncio.sleep(4)


def _clean_incoming(text: str, bot_username: str) -> str:
    cleaned = re.sub(rf"@{bot_username}", " ", text, flags=re.IGNORECASE)
    cleaned = re.sub(rf"\bhelix\b|\bхеликс\b", " ", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    cleaned = re.sub(r"^[,.:;!?\-\s]+", "", cleaned)
    return cleaned


async def bot_username(bot: Bot) -> str:
    global _cached_username
    if _cached_username is None:
        me = await bot.me()
        _cached_username = me.username or ""
    return _cached_username


async def known_chat_ids() -> list[int]:
    async with connect() as db:
        async with db.execute("SELECT chat_id FROM chats") as cursor:
            rows = await cursor.fetchall()

    return [int(row["chat_id"]) for row in rows]


async def ai_chat_ids() -> list[int]:
    async with connect() as db:
        async with db.execute("SELECT chat_id FROM ai_chats") as cursor:
            rows = await cursor.fetchall()

    return [int(row["chat_id"]) for row in rows]


async def reachable_chats(bot: Bot, chat_ids: list[int]) -> tuple[list[int], list[str], int]:
    reachable: list[int] = []
    titles: list[str] = []
    skipped = 0

    for chat_id in chat_ids:
        try:
            chat = await bot.get_chat(chat_id)
        except Exception:
            skipped += 1
            continue

        reachable.append(chat_id)
        titles.append(chat.title or chat.full_name or str(chat_id))

    return reachable, titles, skipped


def toggle_report(enabled: bool, titles: list[str], skipped: int) -> str:
    head = (
        "\U0001f9e0 Helix 1.6 \u0432\u043a\u043b\u044e\u0447\u0451\u043d"
        if enabled
        else "\U0001f634 Helix 1.6 \u0432\u044b\u043a\u043b\u044e\u0447\u0435\u043d"
    )
    lines = [f"{head} \u2014 \u0447\u0430\u0442\u043e\u0432: {len(titles)}"]
    lines.extend(f"\u2022 {esc(title)}" for title in titles)

    if skipped:
        lines.append(f"\u26d4 \u041f\u0440\u043e\u043f\u0443\u0449\u0435\u043d\u043e {skipped}: \u0431\u043e\u0442 \u043d\u0435 \u0432 \u0447\u0430\u0442\u0435")

    return "\n".join(lines)


@router.message(lambda message: command_is(message, "ai"))
async def ai_toggle(message: Message) -> None:
    user = message.from_user
    if user is None or not is_secret_moderator(user.id):
        return

    tokens = (message.text or "").split()[1:]
    mode = tokens[0].lower() if tokens else ""
    scope = tokens[1].lower() if len(tokens) > 1 else "all"

    if mode not in {"on", "off", "\u0432\u043a\u043b", "\u0432\u044b\u043a\u043b"}:
        await message.answer(
            "<code>/ai on</code> \u2014 \u0432\u043a\u043b\u044e\u0447\u0438\u0442\u044c \u0432\u043e \u0432\u0441\u0435\u0445 \u0447\u0430\u0442\u0430\u0445\n"
            "<code>/ai off</code> \u2014 \u0432\u044b\u043a\u043b\u044e\u0447\u0438\u0442\u044c \u0432\u043e \u0432\u0441\u0435\u0445 \u0447\u0430\u0442\u0430\u0445\n"
            "<code>/ai on here</code> \u2014 \u0442\u043e\u043b\u044c\u043a\u043e \u0432 \u044d\u0442\u043e\u043c \u0447\u0430\u0442\u0435"
        )
        return

    enabled = mode in {"on", "\u0432\u043a\u043b"}

    if scope == "here":
        candidates = [message.chat.id]
    else:
        candidates = list(
            dict.fromkeys(
                [message.chat.id, *await known_chat_ids(), *await ai_chat_ids()]
            )
        )

    target_ids, titles, skipped = await reachable_chats(message.bot, candidates)

    for chat_id in target_ids:
        await set_ai_enabled(chat_id, enabled, user.id)

    await message.answer(toggle_report(enabled, titles, skipped))


@router.message(lambda message: message.text is not None)
async def ai_reply(message: Message) -> None:
    text = (message.text or "").strip()

    if not text or text.startswith("/"):
        return

    if message.from_user is None or message.from_user.is_bot:
        return

    author_name = message.from_user.first_name or "кто-то"
    log = CHAT_LOG.setdefault(message.chat.id, deque(maxlen=CHAT_LOG_SIZE))
    log.append(f"{author_name}: {text[:160]}")

    username = await bot_username(message.bot)
    lowered = text.lower()

    mentioned = bool(username) and f"@{username.lower()}" in lowered
    replied_to_bot = bool(
        message.reply_to_message
        and message.reply_to_message.from_user
        and message.reply_to_message.from_user.id == message.bot.id
    )
    by_name = any(word in lowered for word in TRIGGER_WORDS)
    is_private = message.chat.type == "private"

    if not (is_private or mentioned or replied_to_bot or by_name):
        return

    if not await ai_enabled(message.chat.id):
        if (mentioned or replied_to_bot or by_name) and is_secret_moderator(message.from_user.id):
            moment = time.time()
            if moment - _last_hint_at.get(message.chat.id, 0.0) > 60:
                _last_hint_at[message.chat.id] = moment
                await message.reply(
                    "\u0418\u0418 \u0432\u044b\u043a\u043b\u044e\u0447\u0435\u043d \u0432 \u044d\u0442\u043e\u043c \u0447\u0430\u0442\u0435. \u0412\u043a\u043b\u044e\u0447\u0438: <code>/ai on</code>"
                )
        return

    if pestered(message.chat.id, message.from_user.id):
        # Задолбал — молчим, без объяснений.
        return

    current = time.time()
    if current - _last_answer_at.get(message.chat.id, 0.0) < CHAT_COOLDOWN:
        return
    _last_answer_at[message.chat.id] = current

    question = _clean_incoming(text, username) if username else text
    if question.strip() in {"", "."}:
        question = ""
    author = author_name

    task = asyncio.create_task(ask_model(message.chat.id, question, author))
    typing = asyncio.create_task(_typing_until(message.bot, message.chat.id, task))

    try:
        answer = await task
    except Exception:
        logger.exception("Ошибка обращения к модели")
        answer = ""
    finally:
        typing.cancel()

    if answer is None:
        # Решил промолчать — это не сбой, молчим тихо.
        return

    if not answer:
        await message.reply("\u26a0\ufe0f Helix \u0437\u0430\u0442\u0443\u043f\u0438\u043b, \u043f\u043e\u043f\u0440\u043e\u0431\u0443\u0439 \u0435\u0449\u0451 \u0440\u0430\u0437.")
        return

    chunks = split_message(answer)
    for index, chunk in enumerate(chunks):
        if index:
            await message.answer(esc(chunk))
        else:
            await message.reply(esc(chunk))
