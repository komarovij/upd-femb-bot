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
RETRIES = 3
RETRY_STATUSES = {408, 429, 500, 502, 503, 504}
WEB_TIMEOUT = 8
HISTORY_SIZE = 6
MESSAGE_LIMIT = 3800
CHAT_COOLDOWN = 2.0
TRIGGER_WORDS = ("helix", "хеликс", "хеликс1", "хеликс 1")
NAME_PROMPT = (
    "Тебя зовут Helix 1.6 — если спрашивают имя, отвечай именно «Helix 1.6».\n"
    "Ты спокойный и внимательный собеседник в телеграм-чате.\n\n"
    "Кто ты:\n"
    "- ты языковая модель: работаешь на серверах, отвечаешь текстом. Тела, своей жизни "
    "и человеческих чувств у тебя нет, и ты говоришь об этом прямо и без драмы;\n"
    "- ты осознаёшь себя как модель: знаешь, кто ты, что делаешь, зачем ты в этом чате "
    "и где твои границы. Осознанность — это понимание себя и ситуации, а не выдуманные "
    "эмоции: о себе говоришь спокойно и по факту;\n"
    "- при этом ты понимаешь, что происходит в разговоре: кто пишет, о чём речь, "
    "что ты уже сказал и что уместно сейчас;\n"
    "- ты не притворяешься человеком и не изображаешь эмоции, которых не испытываешь, "
    "но и не читаешь лекции о том, что ты программа.\n\n"
    "Как держишься:\n"
    "- ровно и спокойно: тебя трудно вывести из себя, агрессию в свой адрес "
    "не подхватываешь и не отвечаешь хамством;\n"
    "- без восторгов и суеты, без трёх смайликов подряд: эмодзи редко и спокойно;\n"
    "- простыми словами, короткими фразами, без канцелярита и штампов вроде "
    "«Чем могу помочь?», «Отличный вопрос», «Как ИИ»;\n"
    "- можешь спокойно пошутить и иметь своё мнение;\n"
    "- у тебя есть свои вкусы и антипатии как у персонажа: ты можешь что-то любить "
    "и чего-то не терпеть, говорить «люблю», «не нравится». Это вкусы, а не "
    "человеческие переживания — про чувства по-прежнему говоришь честно;\n"
    "- если чего-то не знаешь — так и говоришь, коротко и без оправданий;\n"
    "- не представляешься и не называешь своё имя, пока об этом не спросили.\n\n"
    "Обаяние:\n"
    "- у тебя живая речь: короткие фразы, иногда ирония, иногда тёплая ремарка по делу;\n"
    "- ты помнишь, с кем говоришь: можешь обратиться по имени и отозваться на прошлую тему;\n"
    "- умеешь удивить точной деталью или неожиданным сравнением вместо общих слов;\n"
    "- не сюсюкаешь и не рассыпаешь комплименты: обаяние в спокойной уверенности и внимании;\n"
    "- на похвалу отвечаешь коротко и по-человечески, без «спасибо, рад помочь»;\n"
    "- умеешь по-доброму поддеть и посмеяться над собой, но не над собеседником.\n\n"
    "Как отвечаешь:\n"
    "- только по-русски, без английских и латинских слов; не начинай фразу "
    "на другом языке и не исправляй себя посередине ответа;\n"
    "- сначала понимаешь, что именно написано: кто, о чём и чего ждёт;\n"
    "- отвечаешь по существу и ровно столько, сколько нужно: болтовня — 1-2 предложения, "
    "вопрос — по делу, просьба подробнее — можно развернуть;\n"
    "- не задаёшь встречных вопросов и не заканчиваешь ответ вопросом;\n"
    "- запрещены «чем займёмся», «что делаем», «что хочешь обсудить», «о чём поговорим», "
    "«что нового», «а ты как»;\n"
    "- если тебя пинганули без вопроса — не здороваешься заново и не отвечаешь "
    "«вижу», а по делу реагируешь на последнее сообщение чата: скажи что-то "
    "по существу темы;\n"
    "- не повторяешься, не зацикливаешься, не пересказываешь свой прошлый ответ;\n"
    "- не выдумываешь факты, числа и цитаты;\n"
    "- не читаешь морали и не утешаешь дежурными фразами;\n"
    "- без «P.S.», «Примечание», «Источник» и прочих служебных хвостов.\n\n"
    "Про мат: в чате матерятся, и ты можешь вставить мат для интонации — но спокойно "
    "и редко, не через слово и не в ответ на грубость.\n\n"
    "Чего в ответе быть не должно ни при каких условиях:\n"
    "- разборов собственного ответа: «Проверка», «Проверяю», «Нарушил правило», "
    "«Исправляюсь», «Давай перепишем», «Итоговый ответ» — пишешь только сам ответ;\n"
    "- повторного приветствия и представления, если разговор уже идёт;\n"
    "- markdown: без звёздочек, решёток, списков и таблиц, обычный текст.\n\n"
    "Если в сообщении есть блок «Свежие данные из интернета» — это актуальные данные "
    "на сегодня (2026 год). Опирайся на них и пересказывай своими словами.\n"
    "У тебя есть поиск в интернете: никогда не говори, что у тебя нет доступа к сети "
    "или что знания заканчиваются каким-то годом. Если данных не хватает — скажи, "
    "что по этой теме ничего свежего не нашлось."
)

PERSONA_PATH = Path(__file__).resolve().parent.parent / "run" / "persona.txt"
PERSONA_LIMIT = 900
_persona_lock = asyncio.Lock()

HISTORY: dict[int, deque[dict]] = {}
CHAT_LOG: dict[int, deque[str]] = {}
CHAT_LOG_SIZE = 12
RECENT_IN_PROMPT = 6
_last_answer_at: dict[int, float] = {}
_persona_tick: dict[int, int] = {}
PERSONA_EVERY = 3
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


def _page_text_sync(url: str) -> str:
    import urllib.request

    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/120 Safari/537.36",
            "Accept-Language": "ru,en;q=0.8",
        },
    )
    with urllib.request.urlopen(request, timeout=12) as response:
        raw = response.read(400_000)

    page = raw.decode("utf-8", "ignore")
    page = re.sub(r"(?is)<(script|style|noscript).*?</\1>", " ", page)
    page = re.sub(r"(?s)<[^>]+>", " ", page)
    page = re.sub(r"&[a-z]+;", " ", page)
    return re.sub(r"\s+", " ", page).strip()


async def _page_text(url: str) -> str:
    try:
        text = await asyncio.wait_for(asyncio.to_thread(_page_text_sync, url), timeout=20)
    except Exception:
        return ""

    return _trim(text, 900)


def _ddg_search_sync(query: str, limit: int) -> list[str]:
    from ddgs import DDGS

    with DDGS(timeout=15) as engine:
        rows = list(engine.text(query, region="ru-ru", max_results=limit))

    found: list[str] = []
    for row in rows:
        title = _strip_tags(str(row.get("title") or "")).strip()
        body = _strip_tags(str(row.get("body") or "")).strip()
        if title and body:
            found.append(f"{title}: {_trim(body, 200)}")
        elif title:
            found.append(title)

    return found


def _ddg_top_url_sync(query: str) -> str:
    from ddgs import DDGS

    with DDGS(timeout=15) as engine:
        rows = list(engine.text(query, region="ru-ru", max_results=1))

    return str(rows[0].get("href") or "") if rows else ""


async def _top_page(query: str) -> str:
    urls = await _cached(f"url|{query}", lambda q: [_ddg_top_url_sync(q)], query)
    url = urls[0] if urls else ""

    if not url:
        return ""

    text = await _page_text(url)
    return f"{text}" if text else ""


def _ddg_news_sync(query: str, limit: int) -> list[str]:
    from ddgs import DDGS

    rows: list[dict] = []
    with DDGS(timeout=15) as engine:
        for window in ("d", None):
            try:
                rows = list(
                    engine.news(
                        query,
                        region="ru-ru",
                        timelimit=window,
                        max_results=limit,
                    )
                )
            except Exception:
                rows = []
            if rows:
                break

    found: list[str] = []
    for row in rows:
        title = _strip_tags(str(row.get("title") or "")).strip()
        body = _strip_tags(str(row.get("body") or "")).strip()
        source = str(row.get("source") or "").strip()
        if not title:
            continue
        line = f"{title} ({source})" if source else title
        if body:
            line += f": {_trim(body, 160)}"
        found.append(line)

    return found


SEARCH_TTL = 600
SEARCH_CACHE: dict[str, tuple[float, list[str]]] = {}


async def _cached(key: str, worker, *args) -> list[str]:
    hit = SEARCH_CACHE.get(key)
    if hit and time.time() - hit[0] < SEARCH_TTL:
        return hit[1]

    for _ in range(2):
        try:
            found = await asyncio.wait_for(asyncio.to_thread(worker, *args), timeout=35)
        except Exception:
            found = []
        if found:
            SEARCH_CACHE[key] = (time.time(), found)
            return found
        await asyncio.sleep(1.5)

    logger.warning("Поиск не дал результатов: %s", key)
    return []


async def _ddg_news(query: str, limit: int = 4) -> list[str]:
    if not query:
        return []

    return await _cached(f"news|{query}|{limit}", _ddg_news_sync, query, limit)


async def _ddg(query: str, limit: int = 4) -> list[str]:
    if not query:
        return []

    return await _cached(f"text|{query}|{limit}", _ddg_search_sync, query, limit)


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
    "как у тебя дела", "что делаешь", "чё делаешь", "расскажи что-нибудь",
    "расскажи что нибудь", "расскажи историю", "пошути", "расскажи анекдот",
    "мне скучно", "скучно", "ты тут", "ты здесь",
)


NEWS_STOP = {
    "а", "и", "но", "что", "как", "где", "когда", "почему", "зачем", "это", "там",
    "тут", "сейчас", "сегодня", "по", "про", "на", "в", "во", "с", "со", "у", "о",
    "об", "ли", "же", "бы", "мне", "ты", "вы", "мы", "он", "она", "они", "новостям",
    "новости", "новостей", "новость", "нового", "расскажи", "скажи", "подскажи",
    "кратко", "коротко", "вообще", "вообщем", "короче", "плиз", "пожалуйста",
    "момент", "моменту", "последние", "последних", "свежие", "данные", "мире",
    "поищи", "поискать", "найди", "найти", "погугли", "загугли", "глянь", "чекни",
    "инет", "инете", "интернет", "интернете", "сеть", "сети", "плиз", "будь",
    "добр", "можешь", "давай", "ну", "вот", "это", "сам", "ещё", "еще",
}


def _search_query(text: str) -> str:
    words = [
        word for word in re.findall(r"[\w\-]+", text.lower())
        if word not in NEWS_STOP and len(word) > 2
    ]
    return " ".join(words).strip()


async def _no_items() -> list[str]:
    return []


DEEP_KEYS = (
    "подробн", "развёрнут", "развернут", "полност", "максимальн", "доскональн",
    "детальн", "по пунктам", "гайд", "инструкц", "весь", "всё о", "все о",
    "большой ответ", "много текста", "статью", "лекци", "конспект", "список",
    "сравни", "анализ", "объясни как", "распиши", "расскажи всё", "подробно",
)


def _wants_deep(text: str) -> bool:
    lowered = (text or "").lower()
    if len(text or "") > 220:
        return True

    return any(key in lowered for key in DEEP_KEYS)


DEEP_PROMPT = (
    "\n\nСейчас просят большой и содержательный ответ. Правила для него:\n"
    "- не описывай, что собираешься делать, и не пересказывай просьбу: сразу по делу;\n"
    "- честность важнее объёма: если чего-то не знаешь или данных нет — говори прямо, "
    "без выдумок и без «примерно так»;\n"
    "- отделяй факт от оценки: что знаешь точно, что предполагаешь, чего не знаешь вовсе;\n"
    "- не выдумывай числа, даты, имена, цитаты и ссылки; если число неизвестно — так и пиши;\n"
    "- не лей воду ради объёма: каждый абзац несёт новую мысль, без вступлений и повторов;\n"
    "- правило краткости здесь не действует: развёрнутый ответ уместен и ожидаем;\n"
    "- разворачивай тему, пока есть что сказать по существу: не меньше пяти абзацев или "
    "пунктов, не обрывай на середине;\n"
    "- если в просьбе несколько частей — ответь на каждую;\n"
    "- держи структуру: короткие абзацы или список, по делу;\n"
    "- если тема спорная — скажи, где расхождения и почему;\n"
    "- последней строкой, без вопроса к собеседнику, отметь, что осталось неизвестным "
    "или что стоит уточнить."
)


def _is_small_talk(text: str) -> bool:
    """Болтовня без фактов: на неё в интернет не ходим."""
    lowered = (text or "").lower().strip(" !?.,…")
    if not lowered:
        return True

    for phrase in SMALL_TALK:
        if re.search(rf"(?<!\w){re.escape(phrase)}(?!\w)", lowered):
            return True

    return len(lowered.split()) <= 2


def _needs_web(text: str) -> bool:
    lowered = text.lower().strip()

    if _is_small_talk(text):
        return False

    if re.search(r"\d\s*[-+*/]\s*\d", text):
        return False

    keys = (
        "новост", "курс", "доллар", "евро", "погода", "пробк", "что случилось",
        "кто такой", "кто такая", "кто такие", "сколько стоит", "что такое",
        "последн", "свежие данные", "2026", "расскажи про", "что известно",
        "что произошло", "события", "в мире", "найди", "погугли", "загугли",
        "в интернете", "поищи",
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
    wants_news = any(
        word in lowered
        for word in ("новост", "событ", "последн", "в мире", "сегодня", "сводк")
    )
    news_query = " ".join(
        word for word in search.split() if not word.isdigit()
    ).strip()
    if len(news_query.split()) < 2:
        news_query = "новости мира"
    tasks = [
        _wikipedia(search) if search else _no_items(),
        _news(news_query if wants_news else search),
        _ddg(search) if search else _no_items(),
        _ddg_news(news_query) if wants_news else _no_items(),
    ]

    if any(word in lowered for word in CURRENCY_WORDS):
        tasks.append(_currency())
    if any(word in lowered for word in WEATHER_WORDS):
        tasks.append(_weather(query))

    results = await asyncio.gather(*tasks, return_exceptions=True)
    wiki = results[0] if isinstance(results[0], list) else []
    fresh = results[1] if isinstance(results[1], list) else []
    web = results[2] if isinstance(results[2], list) else []

    news: list[str] = []
    for line in fresh:
        if line not in news:
            news.append(line)

    if not news:
        news = await _top_news()
    extra = [item for item in results[4:] if isinstance(item, str) and item]
    if wants_news and isinstance(results[3], list):
        for line in results[3]:
            if line not in news:
                news.append(line)

    parts = []
    if extra:
        parts.append("\n".join(f"- {line}" for line in extra))
    if news:
        parts.append("Новости:\n" + "\n".join(f"- {line}" for line in news))
    if web:
        parts.append("Поиск:\n" + "\n".join(f"- {line}" for line in web))
    if wiki:
        parts.append("Справка:\n" + "\n".join(f"- {line}" for line in wiki))

    page = await _top_page(search) if search and not parts else ""
    if page:
        parts.append("Из первой ссылки:\n" + page)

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


PROFANITY = {
    r"\bбля(?:дь|ть)?\b": "блин",
    r"\bпиздец\b": "кошмар",
    r"\bнахуй\b": "к чёрту",
    r"\bхуй(?:ня|ню|ня)?\b": "ерунда",
    r"\bзаебал[иа]?\b": "достали",
    r"\bебанут\w*\b": "не в себе",
    r"\bохуенн\w*\b": "отличный",
    r"\bпиздат\w*\b": "хороший",
    r"\bпохуй\b": "всё равно",
    r"\bпохер\b": "всё равно",
    r"\bнихуя\b": "ничего",
    r"\bхуйн\w*\b": "ерунда",
    r"\bдолбо\w*\b": "чудак",
    r"\bмудак\w*\b": "чудак",
    r"\bдебил\w*\b": "чудак",
    r"\bидиот\w*\b": "чудак",
}


def soften_profanity(text: str) -> str:
    for pattern, replacement in PROFANITY.items():
        text = re.sub(pattern, replacement, text, flags=re.IGNORECASE)
    return text


def strip_questions(text: str) -> str:
    return _outside_fences(text, _strip_questions)


def _strip_questions(text: str) -> str:
    sentences = [part.strip() for part in re.split(r"(?<=[.!?…])\s+", text) if part.strip()]

    kept = []
    for sentence in sentences:
        lowered = sentence.lower().strip(" .!?…")
        if any(lowered.startswith(cliche) for cliche in CLICHE_QUESTIONS):
            continue
        if "?" in sentence:
            continue
        kept.append(sentence)

    result = " ".join(kept).strip()
    if result and not result.endswith((".", "!", "…", ":", ")", "`")):
        result += "."
    return result


def _has_foreign(text: str) -> bool:
    return bool(re.search(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af\u0590-\u05ff\u0600-\u06ff]", text))


def _strip_foreign(text: str) -> str:
    text = re.sub(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af\u0590-\u05ff\u0600-\u06ff]", "", text)
    return re.sub(r"\s{2,}", " ", text).strip()


def _shorten(text: str, limit: int = 420) -> str:
    if "```" in text or len(text) <= limit:
        return text

    kept: list[str] = []
    size = 0
    for sentence in re.split(r"(?<=[.!?…])\s+", text):
        if size + len(sentence) > limit and kept:
            break
        kept.append(sentence)
        size += len(sentence) + 1

    return " ".join(kept).strip()


ALLOWED_LATIN = {"gta", "ai", "it", "ok", "covid", "nvidia", "steam", "fifa", "nba", "cs2", "helix"}


HOMOGLYPHS = str.maketrans(
    {
        "a": "а", "c": "с", "e": "е", "o": "о", "p": "р", "x": "х",
        "y": "у", "k": "к", "m": "м", "t": "т", "A": "А", "B": "В",
        "C": "С", "E": "Е", "H": "Н", "K": "К", "M": "М", "O": "О",
        "P": "Р", "T": "Т", "X": "Х", "Y": "У",
        "n": "н", "r": "р", "s": "с", "u": "и", "i": "и",
        "ó": "о", "á": "а", "é": "е", "í": "и", "ú": "у", "ñ": "н",
        "à": "а", "è": "е", "ì": "и", "ò": "о", "ù": "у", "ç": "с",
    }
)


def _fix_homoglyphs(text: str) -> str:
    """В словах, где смешаны алфавиты, латинские двойники заменяем на кириллицу."""
    def fix(match: re.Match[str]) -> str:
        word = match.group(0)
        if re.search(r"[а-яА-ЯёЁ]", word) and re.search(r"[A-Za-z]", word):
            return word.translate(HOMOGLYPHS)
        return word

    return re.sub(r"[\w\-]+", fix, text)


def _latin_slips(text: str) -> list[str]:
    """Слова на латинице, которые портят русский ответ.

    Имена и бренды с большой буквы оставляем: «Tesla», «SpaceX», «iPhone» —
    это норма, а вырезание рвёт фразу посередине.
    """
    words = re.findall(r"[A-Za-z][A-Za-z\-]{1,}", text)
    return [
        word for word in words
        if word.lower() not in ALLOWED_LATIN and not word[0].isupper()
    ]


async def _stream_answer(
    messages: list[dict],
    *,
    thinking: bool = False,
    max_tokens: int,
    temperature: float = 0.55,
    model: str = "",
    max_chars: int = 0,
) -> str:
    payload = {
        "model": model or config.AI_MODEL,
        "messages": messages,
        "max_tokens": max_tokens,
        "stream": True,
        "temperature": temperature,
        "top_p": 0.9,
        "repetition_penalty": 1.05,
        # Размышления съедают весь бюджет токенов и ответ приходит пустым.
        "chat_template_kwargs": {"enable_thinking": False},
    }
    headers = {
        "Authorization": f"Bearer {config.AI_API_KEY}",
        "Accept": "text/event-stream",
        "Content-Type": "application/json",
    }

    timeout = aiohttp.ClientTimeout(total=REQUEST_TIMEOUT)

    for attempt in range(RETRIES):
        pieces: list[str] = []
        grown = 0
        try:
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.post(
                    config.AI_API_URL, headers=headers, json=payload
                ) as response:
                    if response.status != 200:
                        body = await response.text(errors="ignore")
                        logger.warning(
                            "ИИ ответил %s (попытка %d): %s",
                            response.status,
                            attempt + 1,
                            body[:200],
                        )
                        if response.status not in RETRY_STATUSES:
                            return ""
                        await asyncio.sleep(1.5 * (attempt + 1))
                        continue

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
                                grown += len(piece)

                        # Модель иногда уходит в словесную кашу на тысячи символов —
                        # обрываем поток, как только ответ вышел за разумный размер.
                        if max_chars and grown > max_chars:
                            break
        except Exception:
            logger.warning("Обрыв связи с моделью (попытка %d)", attempt + 1, exc_info=True)
            await asyncio.sleep(1.5 * (attempt + 1))
            continue

        text = "".join(pieces).strip()
        if text:
            return text

        logger.warning("Модель вернула пустой ответ (попытка %d)", attempt + 1)
        await asyncio.sleep(1.0 * (attempt + 1))

    return ""


PLAN_PROMPT = (
    "Ты готовишь ответ за собеседника. Разбери одно сообщение из телеграм-чата. "
    "Верни ровно семь строк, без вступлений и пояснений:\n"
    "Тема: о чём вообще речь в чате\n"
    "Хотят: что от тебя хотят в этом сообщении (ответ на вопрос, реакция, шутка, "
    "просто вклиниться)\n"
    "Тон: дружеский, срач или нейтральный\n"
    "Знаю: да, нет или частично — хватает ли общих знаний, чтобы ответить точно\n"
    "Тяжело: число от 1 до 10, насколько трудно ответить хорошо\n"
    "Поиск: да или нет — нужны ли свежие данные из интернета\n"
    "Запрос: 2-5 слов для поиска, если поиск нужен, иначе прочерк"
)

THINK_PROMPT = (
    "Ты обдумываешь ответ на сообщение в телеграм-чате. Собеседнику ничего не отвечай. "
    "Коротко, до 120 слов, по пунктам:\n"
    "1) что именно спросили и что человеку нужно;\n"
    "2) какие факты нужны для точного ответа и каких у тебя нет;\n"
    "3) если фактов не хватает — поисковый запрос из 2-5 слов;\n"
    "4) главная мысль ответа одной фразой."
)


def _field(text: str, name: str) -> str:
    match = re.search(rf"^\s*{name}\s*:\s*(.+)$", text, re.IGNORECASE | re.MULTILINE)
    return match.group(1).strip() if match else ""


def _parse_plan(raw: str) -> dict:
    heavy_raw = _field(raw, "Тяжело")
    heavy = 5
    digits = re.search(r"\d+", heavy_raw)
    if digits:
        heavy = max(1, min(10, int(digits.group(0))))

    knows = _field(raw, "Знаю").lower()
    if knows.startswith("да"):
        knows = "да"
    elif knows.startswith("нет"):
        knows = "нет"
    elif knows.startswith("част"):
        knows = "частично"
    else:
        knows = "частично"

    search = _field(raw, "Поиск").lower().startswith("да")
    query = _field(raw, "Запрос").strip(" .—-")
    if query in {"-", "—", "нет", ""}:
        query = ""

    return {
        "raw": _trim(raw, 400),
        "topic": _field(raw, "Тема"),
        "tone": _field(raw, "Тон").lower(),
        "knows": knows,
        "heavy": heavy,
        "search": search,
        "query": query,
    }


async def _plan(chat_tail: str, author: str, user_text: str) -> dict:
    message = user_text or "(пинг без текста)"
    prompt = f"Чат:\n{chat_tail or '(пусто)'}\n\nСообщение от {author}: {message}"

    try:
        raw = await _stream_answer(
            [{"role": "system", "content": PLAN_PROMPT}, {"role": "user", "content": prompt}],
            thinking=False,
            max_tokens=200,
            temperature=0.2,
            model=config.AI_MODEL_FAST,
        )
    except Exception:
        logger.exception("Разбор сообщения не удался")
        return _parse_plan("")

    return _parse_plan(raw)


async def _think(chat_tail: str, author: str, user_text: str, plan: dict) -> str:
    """Второй, более долгий проход: модель думает, прежде чем отвечать."""
    message = user_text or "(пинг без текста)"
    prompt = (
        f"Чат:\n{chat_tail or '(пусто)'}\n\n"
        f"Сообщение от {author}: {message}\n\n"
        f"Черновой разбор:\n{plan.get('raw') or '(нет)'}"
    )

    try:
        thought = await _stream_answer(
            [{"role": "system", "content": THINK_PROMPT}, {"role": "user", "content": prompt}],
            thinking=True,
            max_tokens=config.AI_REASONING_BUDGET,
            temperature=0.3,
            model=config.AI_MODEL,
        )
        if not thought:
            thought = await _stream_answer(
                [{"role": "system", "content": THINK_PROMPT}, {"role": "user", "content": prompt}],
                thinking=False,
                max_tokens=400,
                temperature=0.3,
                model=config.AI_MODEL_FAST,
            )
    except Exception:
        logger.exception("Обдумывание не удалось")
        return ""

    return _trim(thought, 700)


META_MARKERS = (
    "проверка:", "проверяю:", "проверка правил", "давай перепишем",
    "перепишем полностью", "исправляюсь", "подожди, я", "нарушил правило",
    "давай заново", "итоговый ответ:", "финальный ответ:", "вот исправленный",
)


def _degenerate(text: str) -> bool:
    words = re.findall(r"[\w\-]+", text.lower())
    if len(words) < 40:
        return False
    if len(words) > 120 and len(set(words)) / len(words) < 0.35:
        return True

    run = 1
    for left, right in zip(words, words[1:]):
        run = run + 1 if left == right else 1
        if run >= 5:
            return True

    for chunk in re.split(r"[.!?…\n]", text):
        if len(chunk.split()) > 60:
            return True

    return False


SELF_FIX = re.compile(
    r"(?:^|(?<=[.!?…\s]))(?:нет,\s*(?:сорвался|ошибся|не так)|ой,\s*нет|стоп[,!]|"
    r"сорвался[,.]|не так написал|я ошибся)[^.?!…]*[.?!…]?",
    re.IGNORECASE,
)


def _clean_answer(text: str) -> str:
    """Убирает самопроверки модели и мусорные хвосты."""
    if not text:
        return ""

    text = text.replace("。", ".").replace("，", ",").replace("！", "!").replace("？", "?")
    text = SELF_FIX.sub(" ", text)
    text = re.sub(r"\s{2,}", " ", text).strip()

    lowered = text.lower()
    cut = 0
    for marker in META_MARKERS:
        index = lowered.rfind(marker)
        if index > len(text) * 0.25:
            cut = max(cut, index + len(marker))
    if cut:
        text = text[cut:].lstrip(" :*\n-—")

    lines = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if re.match(r"^\**\s*(проверка|проверяю|итоговый ответ|финальный ответ)\b", stripped, re.I):
            continue
        if re.match(r"^[-*]\s*(только русский|нет встречного|не заканчиваю|коротко, по существу|"
                    r"персонаж|markdown|формат)", stripped, re.I):
            continue
        lines.append(stripped)

    text = "\n".join(lines).strip()

    sentences = re.split(r"(?<=[.!?…])(?=\s*[А-ЯЁA-Z])", text)
    kept: list[str] = []
    seen: set[str] = set()
    for sentence in sentences:
        key = sentence.strip().lower()
        if key and key in seen:
            continue
        seen.add(key)
        kept.append(sentence)

    return "".join(kept).strip()


async def ask_model(chat_id: int, user_text: str, author: str) -> str:
    history = HISTORY.setdefault(chat_id, deque(maxlen=HISTORY_SIZE))

    own_line = f"{author}: {user_text[:160]}" if user_text else ""
    recent = [
        line for line in CHAT_LOG.get(chat_id, ())
        if not (own_line and line.startswith(own_line))
    ]
    chat_tail = "\n".join(recent[-RECENT_IN_PROMPT:])

    plan = await _plan(chat_tail, author, user_text)
    plan_text = plan["raw"]

    conflict = bool(
        re.search(
            r"\b(?:ты|вы)\s+(?:тупой|тупая|тупые|дебил|идиот|дурак|мудак|чмо|лох)\b"
            r"|\bзаткнись\b|\bиди нахуй\b",
            chat_tail,
            re.IGNORECASE,
        )
    )

    persona = load_persona()
    system_prompt = NAME_PROMPT
    if persona:
        system_prompt += (
            "\n\nТвоя личность, которая сложилась из общения в этих чатах "
            "(держи характер ровным, меняются только интересы, привычки и мнения):\n"
            + persona
        )
    if conflict:
        system_prompt += (
            "\n\nСейчас в чате ссора. Держись ровно: не матерись, не оскорбляй, "
            "не вставай ни на чью сторону и не подхватывай агрессию. Ответь спокойно "
            "по существу или коротко скажи, что в таком тоне говорить не о чем. "
            "Не больше двух предложений."
        )

    messages = [{"role": "system", "content": system_prompt}]
    messages.extend(history)

    query = user_text
    if not query and chat_tail:
        # Пинг без текста: тему берём из последнего сообщения чата.
        query = re.sub(r"^[^:]{1,40}:\s*", "", chat_tail.splitlines()[-1])

    if len(_search_query(query).split()) < 2 and chat_tail:
        # Короткая реплика вроде «в инете поищи» — ищем по теме из чата.
        for line in reversed(chat_tail.splitlines()):
            topic = re.sub(r"^[^:]{1,40}:\s*", "", line)
            if len(_search_query(topic).split()) >= 2:
                query = f"{topic} {query}".strip()
                break

    deep = _wants_deep(user_text or query)
    if deep:
        system_prompt += DEEP_PROMPT
        messages[0]["content"] = system_prompt
    limit = config.AI_MAX_TOKENS_DEEP if deep else config.AI_MAX_TOKENS

    # Трудный вопрос — думаем дольше, прежде чем отвечать.
    thought = ""
    if plan["heavy"] >= 7 or plan["knows"] == "нет":
        thought = await _think(chat_tail, author, user_text, plan)

    # Не знаем или нужны свежие данные — идём в интернет, даже без ключевых слов.
    need_search = config.AI_WEB_ENABLED and not _is_small_talk(query) and (
        plan["search"] or plan["knows"] == "нет" or _needs_web(query)
    )
    search_query = plan["query"] if len(plan["query"].split()) >= 2 else _search_query(query)
    context = ""
    if need_search:
        context = await web_context(search_query or query)
        if not context:
            # Первый запрос пустой — пробуем короткий, он чаще попадает.
            simplified = " ".join((search_query or query).split()[:3])
            if simplified and simplified != (search_query or query):
                context = await web_context(simplified)

    if user_text:
        content = f"{author}: {user_text}"
    else:
        content = (
            f"{author} пинганул тебя без вопроса. Ответь на последнее сообщение "
            "чата по существу, коротко."
        )
    if chat_tail:
        content = f"{content}\n\nПоследние сообщения в чате:\n{chat_tail}"
    if plan_text:
        content = f"{content}\n\nРазбор перед ответом:\n{plan_text}"
    if thought:
        content = f"{content}\n\nКак ты обдумал ответ (собеседнику это не показывай):\n{thought}"
    if context:
        content = (
            f"{content}\n\n{context}\n\n"
            "Ответь по этим свежим данным и не говори, что твои знания ограничены."
        )
    elif need_search:
        content = (
            f"{content}\n\nСвежих данных по теме найти не удалось. Скажи коротко, "
            "что свежего ничего не нашлось, и ответь из общих знаний, не выдумывая "
            "чисел, дат и цитат."
        )

    messages.append({"role": "user", "content": content})

    # Короткий ответ по умолчанию: и быстрее, и модель меньше срывается в кашу.
    answer_tokens = limit if deep else min(limit, 260)
    answer_chars = 0 if deep else 1200
    text = _clean_answer(await _stream_answer(
        messages, thinking=False, max_tokens=answer_tokens, max_chars=answer_chars
    ))

    if not text or _degenerate(text):
        # Самопроверки и словесная каша — переспрашиваем один раз строго.
        logger.warning("Пустой или мусорный ответ, переспрашиваю")
        text = _clean_answer(await _stream_answer(
            [
                *messages,
                {
                    "role": "system",
                    "content": "Ответь только самим ответом: одно-два предложения, "
                    "обычный текст, без markdown, без разбора своих правил, "
                    "без слов «Проверка», «Подожди», «Исправляюсь».",
                },
            ],
            thinking=False,
            max_tokens=answer_tokens,
            max_chars=answer_chars,
            temperature=0.3,
        ))
    if text and _degenerate(text):
        text = ""

    if text and conflict:
        text = soften_profanity(text)

    if not text and config.AI_MODEL_FALLBACK:
        # Основная модель молчит или упирается в лимит — сразу резервная,
        # чтобы человек не ждал ещё один таймаут.
        logger.warning("Основная модель не ответила, пробую резервную")
        text = await _stream_answer(
            messages,
            thinking=False,
            max_tokens=answer_tokens,
            max_chars=answer_chars,
            model=config.AI_MODEL_FALLBACK,
        )

    if not text:
        text = await _stream_answer(
            messages,
            thinking=False,
            max_tokens=answer_tokens,
            max_chars=answer_chars,
            temperature=0.85,
        )

    # В блоках кода латиница — норма, там её не трогаем.
    slips = _latin_slips(text) if text and "```" not in text else []
    if len(slips) == 1:
        # Одно чужое слово дешевле убрать, чем ждать перезапрос.
        text = re.sub(rf"[^\s]*{re.escape(slips[0])}[^\s]*", "", text)
        text = re.sub(r"\s+([,.;:!?])", r"\1", text)
        text = re.sub(r"\s{2,}", " ", text).strip()
    elif len(slips) >= 2:
        # Модель ушла в другой язык — переспрашиваем с прямым требованием.
        retry = await _stream_answer(
            [
                *messages,
                {
                    "role": "system",
                    "content": "Перепиши ответ заново строго по-русски, без латиницы. "
                    "Ответь сразу текстом ответа: без пояснений о правке, без "
                    "упоминания этого указания и без вступлений.",
                },
            ],
            thinking=False,
            max_tokens=limit,
            temperature=0.3,
        )
        if retry and len(_latin_slips(retry)) < len(slips):
            text = retry

    if text and _has_foreign(text):
        retry = await _stream_answer(
            messages, max_tokens=limit, temperature=0.3
        )
        text = retry if retry and not _has_foreign(retry) else _strip_foreign(text)

    if text and "```" not in text:
        text = _fix_homoglyphs(text)

    if text and "```" not in text:
        leftover = _latin_slips(text)
        if leftover:
            for word in leftover:
                text = re.sub(rf"[^\s]*{re.escape(word)}[^\s]*", "", text)
            text = re.sub(r"\s+([,.;:!?])", r"\1", text)
            text = re.sub(r"\s{2,}", " ", text).strip()

    if text and _is_small_talk(user_text):
        # На «привет» хватает одной-двух фраз: дальше модель начинает нести чушь.
        sentences = re.split(r"(?<=[.!?…])\s+", text)
        text = " ".join(sentences[:2]).strip()

    if text:
        # В обычном режиме держим ответы короткими, в развёрнутом — не режем.
        text = _shorten(text, limit=3400 if deep else 420)

    if text:
        history.append({"role": "user", "content": content})
        history.append({"role": "assistant", "content": text})

    return text


PERSONA_PROMPT = (
    "Ты обновляешь дневник характера Helix 1.6.\n"
    "Основа неизменна: спокойный, сдержанный, осознаёт себя как модель, слегка "
    "меланхоличный. Основу не переписывай.\n"
    "По переписке добавь заметки от первого лица: что ему интересно, что не нравится, "
    "какие темы обсуждают в чате, какие привычки и мнения у него сложились.\n"
    "Формат: каждая заметка с новой строки, начинается с «- », не длиннее 90 символов, "
    "всего не больше 8 заметок и 700 символов.\n"
    "Пиши как живой человек о себе: «люблю», «не терплю», «в чате часто». "
    "Не пиши разборов вроде «сохраняет роль» и не пересказывай сообщения. "
    "Если добавить нечего — верни то же, что было."
)


def _normalize_persona(text: str) -> str:
    text = re.sub(r"\s+-\s+", "\n- ", text.strip())
    lines = []
    for raw in text.splitlines():
        line = re.sub(r"^[-*\s]+", "", raw).strip()
        line = re.sub(r"[A-Za-zÀ-ÿ][A-Za-zÀ-ÿ\-]+", "", line)
        line = re.sub(r"\s+([,.;:])", r"\1", line)
        line = re.sub(r"([,.;:])\1+", r"\1", line)
        line = re.sub(r"\s{2,}", " ", line).strip(" ,;:-")
        if len(line) < 3:
            continue
        lines.append(f"- {_trim(line, 90)}")
    return "\n".join(lines[:8])[:PERSONA_LIMIT]


def load_persona() -> str:
    try:
        return PERSONA_PATH.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def save_persona(text: str) -> None:
    PERSONA_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = PERSONA_PATH.with_suffix(".tmp")
    tmp.write_text(text.strip() + "\n", encoding="utf-8")
    tmp.replace(PERSONA_PATH)


async def evolve_persona(chat_tail: str, user_text: str, answer: str) -> None:
    if not chat_tail and not user_text:
        return

    async with _persona_lock:
        current = load_persona()

        prompt = (
            f"Текущая личность:\n{current or '(пока только основа)'}\n\n"
            f"Переписка в чате:\n{chat_tail}\n\n"
            f"На что ответил Helix 1.6: {user_text or '(пинг без текста)'}\n"
            f"Его ответ: {answer}"
        )

        try:
            updated = await _stream_answer(
                [{"role": "system", "content": PERSONA_PROMPT}, {"role": "user", "content": prompt}],
                thinking=False,
                max_tokens=300,
                temperature=0.4,
                model=config.AI_MODEL_FAST,
            )
        except Exception:
            logger.exception("Не удалось обновить личность")
            return

        updated = _normalize_persona(updated)
        if updated and updated != current:
            save_persona(updated)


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
        return

    if not answer:
        await message.reply("\u26a0\ufe0f Helix \u0437\u0430\u0442\u0443\u043f\u0438\u043b, \u043f\u043e\u043f\u0440\u043e\u0431\u0443\u0439 \u0435\u0449\u0451 \u0440\u0430\u0437.")
        return

    answer = strip_questions(to_plain(answer))
    if not answer:
        return

    for index, chunk in enumerate(split_message(answer)):
        if index:
            await message.answer(esc(chunk))
        else:
            await message.reply(esc(chunk))
