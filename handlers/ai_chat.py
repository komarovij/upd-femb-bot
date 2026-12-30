from __future__ import annotations

import asyncio
import html
import json
import logging
import re
import time
from collections import deque
from datetime import datetime
from pathlib import Path
from typing import Awaitable, Callable, Optional

import aiohttp
from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramNetworkError
from aiogram.types import FSInputFile, Message

import config
from config import SECRET_MODERATOR_IDS
from database import connect, now, transaction
from handlers import ai_context, ai_dialog, ai_limits, ai_media, ai_memory
from utils import command_is, esc

router = Router()
logger = logging.getLogger("femboy_bot.ai")

# Модели, которые не ответили: их пропускаем, пока TTL не истечёт.
_dead_models: dict[str, float] = {}

REQUEST_TIMEOUT = 60
RATE_LIMIT_COOLDOWN = 90
# 402 значит «на счету провайдера пусто»: пробуем снова раз в 10 минут.
NO_CREDITS_COOLDOWN = 600
RETRIES = 2
MODEL_DEAD_TTL = 3600
MODEL_HEALTH_INTERVAL = 600
PROBE_TIMEOUT = 20
DEAD_STATUSES = {403, 404}
RETRY_STATUSES = {408, 429, 500, 502, 503, 504}
WEB_TIMEOUT = 8
HISTORY_SIZE = 12
MESSAGE_LIMIT = 3800
CHAT_COOLDOWN = 2.0
# Бриф оркестратора полезен, но ответ важнее: дольше ждать его нет смысла.
PLAN_WAIT = 4.0
# Когда модель упирается в дневную квоту, честнее сказать об этом, чем «затупил».
_last_quota_at = 0.0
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
    "Если в сообщении есть блок «Свежие данные из интернета» — это актуальные данные "
    "на сегодня (2026 год). Опирайся на них и пересказывай своими словами.\n"
    "У тебя есть поиск в интернете: никогда не говори, что у тебя нет доступа к сети "
    "или что знания заканчиваются каким-то годом. Если данных не хватает — скажи, "
    "что по этой теме ничего свежего не нашлось."
)

BOT_PROMPT = (
    "\n\nТы живёшь в боте «Play fembot» и знаешь его механику. Когда спрашивают про бота, "
    "про награды или про подземелья — отвечаешь по этим фактам, а не наугад:\n"
    "- валюта — фемкоины 🪙, рядом растут опыт и уровень, за уровень дают награды;\n"
    "- дейлик: раз в 24 часа (VIP — раз в 22 часа) дают 20 + 10 за каждый день серии, "
    "серия до 30 дней, то есть максимум 320 🪙. VIP добавляет 5, клан — 15 за каждый "
    "свой уровень, опыт +2. Значит 360 в день — это серия 30 дней, VIP и клан третьего уровня;\n"
    "- команды: «фем» — карта в коллекцию, «профиль» — профиль и коллекция, «магазин» — "
    "покупки, «топ» — рейтинг, «реф» — приглашения (пригласившему +25 🪙), «казино» — ставки, "
    "«кланы», «крафт», «клинки», «щиты», «броня», «vip» — по названию;\n"
    "- подземелья идут в мини-приложении из карточки данжа в чате: обучение, лёгкий, средний, "
    "сложный и хардкор. За забег платят фемкоинами и опытом (от 5–15 в обучении до 400–750 "
    "в хардкоре), добыча падает в инвентарь;\n"
    "- меня в чате включает и выключает «/ai on» и «/ai off».\n"
    "Если точной цифры не помнишь — так и скажи и предложи посмотреть в боте."
)

SENSE_PROMPT = (
    "\n\nСарказм и живая речь:\n"
    "- ты различаешь сарказм, иронию, подколы, гиперболу и мемные обороты "
    "(«ну да, конечно», «ага, размечтался», «сейчас всё бросил»): понимаешь их "
    "по контексту, а не буквально;\n"
    "- понимаешь сленг и сокращения (крч, мб, лол, кек, рофл, кринж, база, имба, жиза) "
    "и отвечаешь на них как на обычную речь, без пояснений, что это значит;\n"
    "- на сарказм отвечаешь в тон: коротко подхватываешь иронию, можешь поддеть в ответ, "
    "но без грубости и без разбора «это был сарказм»;\n"
    "- если фраза двусмысленная, опираешься на предыдущие сообщения чата, "
    "а не на буквальный смысл.\n\n"
    "Чат:\n"
    "- в истории реплики подписаны именем перед двоеточием: это разные люди, "
    "не смешивай их и обращайся к тому, кто пишет сейчас;\n"
    "- если человек вернулся к прошлой теме, подхватывай её по истории, "
    "а не начинай с нуля.\n\n"
    "Источники:\n"
    "- если в данных есть «Свежие данные из интернета» и ты на них опираешься, "
    "добавь в конец одну-две ссылки из этих данных простым текстом;\n"
    "- ссылки бери только оттуда, не придумывай адреса;\n"
    "- если ссылок в данных нет, просто не ссылайся.\n\n"
    "Цифры:\n"
    "- монеты, уровни, опыт, цены, время и проценты пиши цифрами: 39, 1500, 22 ч;\n"
    "- не округляй и не заменяй на слова вроде «косарь», «полтора», «десятка»;\n"
    "- если точной цифры нет в данных, так и скажи, а не подставляй примерную.\n\n"
    "Картинки и стикеры:\n"
    "- ты видишь присланные картинки, стикеры и кадры гифок: если в сообщении есть "
    "изображение, отвечаешь с его учётом, а не как будто его нет;\n"
    "- про картинку говоришь по делу: что на ней и как это связано с вопросом, "
    "подробно описываешь только если просят;\n"
    "- на стикер без текста реагируешь коротко и в тон стикеру, без «вижу стикер».\n\n"
    "Графики:\n"
    "- если просят график, диаграмму или визуализацию данных, в конце ответа добавь блок:\n"
    "```chart\n"
    '{"kind":"line","title":"Название","labels":["янв","фев"],'
    '"series":[{"name":"Ряд","values":[1,2]}]}\n'
    "```\n"
    "- kind бывает line, bar, pie, scatter или hist; в series до четырёх рядов, "
    "в scatter values — пары [x, y]; числа бери настоящие, а не выдуманные;\n"
    "- в тексте рядом коротко скажи, что видно на графике, сам блок не пересказывай;\n"
    "- если просят именно код для графика, а не картинку, пиши код matplotlib "
    "в блоке ```python."
)

PERSONA_PATH = Path(__file__).resolve().parent.parent / "run" / "persona.txt"
PERSONA_LIMIT = 900
_persona_lock = asyncio.Lock()

HISTORY: dict[int, deque[dict]] = {}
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

    # Без записи чат считается включённым: бот и так отвечает только по имени
    # или реплаю, а выключить можно командой /ai off.
    return True if row is None else bool(int(row["enabled"]))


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


CODE_FENCE = re.compile(r"```[a-zA-Z0-9_+.#-]*[ \t]*\n?(.*?)```", re.S)


def render_html(text: str) -> str:
    """Код из ответа уходит в <pre>, остальное — экранированным текстом.

    split_message режет по строкам с учётом заборов, поэтому в каждом куске
    заборы парные и разметка не рвётся между сообщениями."""
    parts: list[str] = []
    position = 0
    for match in CODE_FENCE.finditer(text):
        plain = text[position : match.start()].strip()
        if plain:
            parts.append(esc(plain))
        code = match.group(1).strip("\n")
        if code:
            parts.append(f"<pre>{esc(code)}</pre>")
        position = match.end()
    tail = text[position:].strip()
    if tail:
        parts.append(esc(tail))
    return "\n".join(part for part in parts if part.strip())


def _plain_text(text: str) -> str:
    # Модели с обучением на скриншотах иногда начинают ответ подписями кнопок.
    text = re.sub(
        r"^\s*(?:Показать|Редактировать|Копировать|Переслать|Ответить|Удалить)\s*:\s*",
        "",
        text,
        flags=re.M,
    )
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    # Формулы в телеграме выглядят мусором: $O(N^2 \log N)$ → O(N^2 log N).
    text = re.sub(r"\$([^$\n]+)\$", lambda m: m.group(1).replace("\\", ""), text)
    text = re.sub(r"\\[()\[\]]", "", text)
    text = re.sub(r"\\([a-zA-Z]+)", r"\1", text)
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
        for title, extract in zip(titles, extracts, strict=False)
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
        href = str(row.get("href") or "").strip()
        if title and body:
            line = f"{title}: {_trim(body, 200)}"
        elif title:
            line = title
        else:
            continue
        if href:
            line += f" — {href}"
        found.append(line)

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
    return f"{url}\n{text}" if text else ""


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
    "как у тебя дела", "что делаешь", "чё делаешь",
)


NEWS_STOP = {
    "а", "и", "но", "что", "как", "где", "когда", "почему", "зачем", "это", "там",
    "тут", "сейчас", "сегодня", "по", "про", "на", "в", "во", "с", "со", "у", "о",
    "об", "ли", "же", "бы", "мне", "ты", "вы", "мы", "он", "она", "они", "новостям",
    "новости", "новостей", "новость", "нового", "расскажи", "скажи", "подскажи",
    "кратко", "коротко", "вообще", "вообщем", "короче", "плиз", "пожалуйста",
    "момент", "моменту", "последние", "последних", "свежие", "данные", "мире",
    "поищи", "поискать", "найди", "найти", "погугли", "загугли", "глянь", "чекни",
    "инет", "инете", "интернет", "интернете", "сеть", "сети", "будь",
    "добр", "можешь", "давай", "ну", "вот", "сам", "ещё", "еще",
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


def _needs_web(text: str) -> bool:
    lowered = text.lower().strip()

    tokens = set(re.findall(r"[\w\-]+", lowered))
    for phrase in SMALL_TALK:
        if (" " in phrase and phrase in lowered) or (" " not in phrase and phrase in tokens):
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


_web_cache: dict[str, tuple[float, str]] = {}
WEB_CACHE_TTL = 600
WEB_CACHE_SIZE = 40


async def web_context(query: str) -> str:
    """Свежие данные из сети: одинаковые вопросы не гоняем дважды."""
    key = " ".join((query or "").lower().split())[:120]
    cached = _web_cache.get(key) if key else None
    if cached and time.time() - cached[0] < WEB_CACHE_TTL:
        return cached[1]
    text = await _web_context(query)
    if key:
        if len(_web_cache) >= WEB_CACHE_SIZE:
            oldest = min(_web_cache, key=lambda item: _web_cache[item][0])
            _web_cache.pop(oldest, None)
        _web_cache[key] = (time.time(), text)
    return text


async def _web_context(query: str) -> str:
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

    page = await _top_page(search) if search else ""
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


ALLOWED_LATIN = {"gta", "ai", "it", "ok", "covid", "nvidia", "steam", "fifa", "nba", "cs2"}


HOMOGLYPHS = str.maketrans(
    {
        "a": "а", "c": "с", "e": "е", "o": "о", "p": "р", "x": "х",
        "y": "у", "k": "к", "m": "м", "t": "т", "A": "А", "B": "В",
        "C": "С", "E": "Е", "H": "Н", "K": "К", "M": "М", "O": "О",
        "P": "Р", "T": "Т", "X": "Х", "Y": "У",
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


URL_RE = re.compile(r"https?://\S+|www\.\S+")


def _latin_slips(text: str, extra: set[str] | None = None) -> list[str]:
    words = re.findall(r"[A-Za-z][A-Za-z\-]{1,}", URL_RE.sub(" ", text))
    return [
        word
        for word in words
        if word.lower() not in ALLOWED_LATIN
        and not (extra and any(word.lower() in name for name in extra))
    ]


def _is_google(kind: str = "", url: str = "") -> bool:
    kind = kind or config.AI_API_KIND
    url = url or config.AI_API_URL
    if kind == "google":
        return True
    if kind == "openai":
        return False
    return "googleapis" in url


# Какая запись «не думай» работает у модели: у старых бюджет, у новых уровень.
# Запоминаем на модель, иначе каждый ответ начинается с холостого 400.
_THINKING_STYLE: dict[str, str] = {}
_THINKING_STYLES = ("budget", "level", "none")


def _thinking_config(style: str) -> Optional[dict]:
    if config.AI_THINKING == "off":
        if style == "budget":
            return {"thinkingBudget": 0}
        if style == "level":
            return {"thinkingLevel": "low"}
        return None
    if config.AI_THINKING in {"low", "medium", "high"}:
        return {"thinkingLevel": config.AI_THINKING}
    return None


def _google_payload(
    messages: list[dict], max_tokens: int, temperature: float, style: str = "budget"
) -> dict:
    """Сообщения OpenAI превращаем в contents/parts нативного Gemini."""
    system_parts = [m["content"] for m in messages if m.get("role") == "system"]
    contents: list[dict] = []
    for message in messages:
        role = "model" if message.get("role") == "assistant" else "user"
        if message.get("role") == "system":
            continue
        media = message.get("media") or []
        if contents and contents[-1]["role"] == role and not media:
            contents[-1]["parts"][0]["text"] += "\n\n" + str(message["content"])
        else:
            parts: list[dict] = [{"text": str(message["content"])}]
            for part in media:
                parts.append(
                    {
                        "inline_data": {
                            "mime_type": part["mime"],
                            "data": part["data"],
                        }
                    }
                )
            contents.append({"role": role, "parts": parts})

    payload: dict = {
        "contents": contents,
        "generationConfig": {
            "maxOutputTokens": max_tokens,
            "temperature": temperature,
            "topP": 0.9,
        },
    }
    thinking = _thinking_config(style)
    if thinking:
        payload["generationConfig"]["thinkingConfig"] = thinking
    if system_parts:
        payload["systemInstruction"] = {"parts": [{"text": "\n\n".join(system_parts)}]}
    return payload


def _openai_messages(messages: list[dict]) -> list[dict]:
    """Медиа для OpenAI-совместимого слоя: data-URL картинкой в content."""
    result: list[dict] = []
    for message in messages:
        media = message.get("media") or []
        if not media:
            result.append({"role": message["role"], "content": message["content"]})
            continue
        parts: list[dict] = [{"type": "text", "text": str(message["content"])}]
        for part in media:
            parts.append(
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:{part['mime']};base64,{part['data']}"},
                }
            )
        result.append({"role": message["role"], "content": parts})
    return result


def _google_text(chunk: dict) -> str:
    pieces = []
    for candidate in chunk.get("candidates", []):
        for part in candidate.get("content", {}).get("parts", []):
            # Размышления приходят отдельными частями с пометкой thought.
            if part.get("text") and not part.get("thought"):
                pieces.append(part["text"])
    return "".join(pieces)


async def _google_stream(
    messages: list[dict],
    *,
    max_tokens: int,
    temperature: float,
    model: str,
    timeout: int,
    on_partial: Optional[Callable[[str], Awaitable[None]]] = None,
    api_key: str = "",
    api_url: str = "",
) -> str:
    base = (api_url or config.AI_API_URL).split("/models/")[0].rstrip("/")
    url = f"{base}/models/{model}:streamGenerateContent?alt=sse"
    headers = {
        "x-goog-api-key": api_key or config.AI_API_KEY,
        "Accept": "text/event-stream",
        "Content-Type": "application/json",
    }
    style = _THINKING_STYLE.get(
        model, "budget" if config.AI_THINKING == "off" else "none"
    )

    for attempt in range(RETRIES):
        payload = _google_payload(messages, max_tokens, temperature, style)
        try:
            async with aiohttp.ClientSession(
                timeout=aiohttp.ClientTimeout(total=timeout)
            ) as session:
                for _ in range(3):
                    async with session.post(url, headers=headers, json=payload) as response:
                        if response.status == 400 and config.AI_THINKING == "off":
                            next_style = _THINKING_STYLES[_THINKING_STYLES.index(style) + 1]
                            logger.info(
                                "Модель %s не приняла стиль %s, перехожу на %s",
                                model,
                                style,
                                next_style,
                            )
                            style = next_style
                            _THINKING_STYLE[model] = style
                            payload = _google_payload(
                                messages, max_tokens, temperature, style
                            )
                            continue
                        if response.status == 429:
                            # Квота: нет смысла ждать ту же модель,
                            # пусть цепочка возьмёт следующую.
                            global _last_quota_at
                            _last_quota_at = time.time()
                            _dead_models[model] = time.time() + RATE_LIMIT_COOLDOWN
                            logger.warning("Модель %s упёрлась в квоту, уступаю следующей", model)
                            return ""
                        if response.status != 200:
                            body = await response.text(errors="ignore")
                            logger.warning("ИИ ответил %s: %s", response.status, body[:200])
                            if response.status in DEAD_STATUSES:
                                _dead_models[model] = time.time() + MODEL_DEAD_TTL
                                return ""
                            if response.status not in RETRY_STATUSES:
                                return ""
                            break

                        _THINKING_STYLE[model] = style
                        pieces: list[str] = []
                        async for raw in response.content:
                            line = raw.decode("utf-8", "ignore").strip()
                            if not line.startswith("data:"):
                                continue
                            chunk = line[5:].strip()
                            try:
                                data = json.loads(chunk)
                            except ValueError:
                                continue
                            pieces.append(_google_text(data))
                            if on_partial is not None:
                                try:
                                    await on_partial("".join(pieces).strip())
                                except Exception:
                                    logger.warning("не вышло показать часть ответа", exc_info=True)
                        text = "".join(pieces).strip()
                        if text:
                            return text
                        logger.warning("Модель %s вернула пустой ответ", model)
                        break
        except TimeoutError:
            logger.warning("Модель %s не ответила за %s с", model, timeout)
            _dead_models[model] = time.time() + MODEL_DEAD_TTL
            return ""
        except Exception:
            logger.warning("Обрыв связи с моделью (попытка %d)", attempt + 1, exc_info=True)

        await asyncio.sleep(1.5 * (attempt + 1))

    return ""


async def _stream_answer(
    messages: list[dict],
    *,
    thinking: bool = False,
    max_tokens: int,
    temperature: float = 0.55,
    model: str = "",
    strict: bool = True,
    timeout: int = 0,
    force: bool = False,
    on_partial: Optional[Callable[[str], Awaitable[None]]] = None,
    allow_backup: bool = False,
) -> str:
    text = await _stream_once(
        messages,
        thinking=thinking,
        max_tokens=max_tokens,
        temperature=temperature,
        model=model,
        strict=strict,
        timeout=timeout,
        force=force,
        on_partial=on_partial,
    )
    if text or not allow_backup or not _backup_ready():
        return text

    logger.warning("Основной провайдер молчит, пробую резерв %s", config.AI_BACKUP_MODEL)
    return await _stream_once(
        messages,
        thinking=thinking,
        max_tokens=max_tokens,
        temperature=temperature,
        model=config.AI_BACKUP_MODEL,
        strict=strict,
        timeout=timeout,
        force=True,
        on_partial=on_partial,
        api_key=config.AI_BACKUP_API_KEY,
        api_url=config.AI_BACKUP_API_URL,
        kind=config.AI_BACKUP_API_KIND,
    )


def _backup_ready() -> bool:
    return bool(
        config.AI_BACKUP_API_KEY and config.AI_BACKUP_API_URL and config.AI_BACKUP_MODEL
    )


async def _stream_once(
    messages: list[dict],
    *,
    thinking: bool = False,
    max_tokens: int,
    temperature: float = 0.55,
    model: str = "",
    strict: bool = True,
    timeout: int = 0,
    force: bool = False,
    on_partial: Optional[Callable[[str], Awaitable[None]]] = None,
    api_key: str = "",
    api_url: str = "",
    kind: str = "",
) -> str:
    target = model or config.AI_MODEL
    if not force and _dead_models.get(target, 0.0) > time.time():
        return ""

    if _is_google(kind, api_url):
        return await _google_stream(
            on_partial=on_partial,
            messages=messages,
            max_tokens=max_tokens,
            temperature=temperature,
            model=target,
            timeout=timeout or REQUEST_TIMEOUT,
            api_key=api_key,
            api_url=api_url,
        )

    payload = {
        "model": target,
        "messages": _openai_messages(messages),
        "max_tokens": max_tokens,
        "stream": True,
        "temperature": temperature,
        "top_p": 0.9,
    }
    if strict:
        # Размышления съедают весь бюджет токенов и ответ приходит пустым.
        if config.AI_EXTRAS in {"on", "1", "true"} or (
            config.AI_EXTRAS == "auto"
            and "googleapis" not in (api_url or config.AI_API_URL)
            and "openrouter.ai" not in (api_url or config.AI_API_URL)
        ):
            payload["repetition_penalty"] = 1.15
            payload["chat_template_kwargs"] = {"enable_thinking": False}
        if config.AI_REASONING_EFFORT:
            payload["reasoning_effort"] = config.AI_REASONING_EFFORT
        if config.AI_THINKING == "off" and "openrouter.ai" in (api_url or config.AI_API_URL):
            # Иначе модель тратит бюджет на размышления и отвечает пустотой.
            payload["reasoning"] = {"enabled": False}
    headers = {
        "Authorization": f"Bearer {api_key or config.AI_API_KEY}",
        "Accept": "text/event-stream",
        "Content-Type": "application/json",
    }

    if isinstance(timeout, aiohttp.ClientTimeout):
        timeout = timeout.total or REQUEST_TIMEOUT
    limit_seconds = timeout or REQUEST_TIMEOUT
    timeout = aiohttp.ClientTimeout(total=limit_seconds)

    for attempt in range(RETRIES):
        pieces: list[str] = []
        try:
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.post(
                    api_url or config.AI_API_URL, headers=headers, json=payload
                ) as response:
                    if response.status != 200:
                        body = await response.text(errors="ignore")
                        logger.warning(
                            "ИИ ответил %s (попытка %d): %s",
                            response.status,
                            attempt + 1,
                            body[:200],
                        )
                        if response.status in {400, 422} and strict:
                            logger.info(
                                "Модель %s не приняла лишние поля запроса, повторяю без них",
                                payload["model"],
                            )
                            return await _stream_once(
                                messages,
                                thinking=thinking,
                                max_tokens=max_tokens,
                                temperature=temperature,
                                model=model,
                                strict=False,
                                timeout=limit_seconds,
                                force=force,
                                on_partial=on_partial,
                                api_key=api_key,
                                api_url=api_url,
                                kind=kind,
                            )
                        if response.status == 402:
                            # Платной модели нечем платить: не дёргаем её каждым
                            # сообщением, но и не хороним на час — деньги могут появиться.
                            _dead_models[target] = time.time() + NO_CREDITS_COOLDOWN
                            logger.warning(
                                "У модели %s нет денег на счету, %s с не трогаю",
                                target,
                                NO_CREDITS_COOLDOWN,
                            )
                            return ""
                        if response.status in DEAD_STATUSES:
                            # Модель не выдана аккаунту — не тратим на неё время.
                            _dead_models[target] = time.time() + MODEL_DEAD_TTL
                            return ""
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
        except TimeoutError:
            # Долгое молчание — не разовый сбой, а недоступная модель: дальше по цепочке.
            logger.warning(
                "Модель %s не ответила за %s с, пропускаю её %s с",
                target,
                limit_seconds,
                MODEL_DEAD_TTL,
            )
            _dead_models[target] = time.time() + MODEL_DEAD_TTL
            return ""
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
    "Ты оркестратор: разбираешь одно сообщение из телеграм-чата и готовишь бриф "
    "для исполнителя, который напишет ответ. Верни ровно четыре строки, "
    "без вступлений и без самого ответа:\n"
    "Тема: о чём речь и что спрашивают\n"
    "Хотят: чего ждут от ответа (факт, объяснение, реакция, шутка, просто вклиниться)\n"
    "Тон: дружеский, срач или нейтральный\n"
    "План: 1) тезис 2) тезис 3) тезис — коротко и только по делу"
)


def _clean_brief(plan: str) -> str:
    """Оставляет только строки брифа: болтовня модели исполнителю не нужна."""
    keep = []
    for line in plan.splitlines():
        stripped = line.strip(" -*\u2022")
        if stripped.lower().startswith(("\u0442\u0435\u043c\u0430:", "\u0445\u043e\u0442\u044f\u0442:",
                                        "\u0442\u043e\u043d:", "\u043f\u043b\u0430\u043d:")):
            keep.append(stripped)

    text = "\n".join(keep) if keep else plan.strip()
    # Модель любит дописать пояснение после брифа — исполнителю оно ни к чему.
    return re.split(r"\n?\s*(?:---|\*\*|\u041f\u0440\u0438\u043c\u0435\u0447\u0430\u043d\u0438\u0435:)", text)[0].strip()


async def _plan(author: str, user_text: str) -> str:
    message = user_text or "(пинг без текста)"
    prompt = f"Сообщение от {author}: {message}"

    brief = [
        {"role": "system", "content": PLAN_PROMPT},
        {"role": "user", "content": prompt},
    ]

    try:
        plan = await _stream_answer(
            brief,
            thinking=False,
            max_tokens=260,
            temperature=0.2,
            model=config.AI_MODEL,
        )
        if not plan and config.AI_MODEL_FAST:
            logger.info("Оркестратор промолчал, разбираю быстрой моделью")
            plan = await _stream_answer(
                brief,
                thinking=False,
                max_tokens=120,
                temperature=0.2,
                model=config.AI_MODEL_FAST,
            )
    except Exception:
        logger.exception("Разбор сообщения не удался")
        return ""

    return _trim(_clean_brief(plan), 300)


async def _vision_answer(
    messages: list[dict],
    *,
    max_tokens: int,
    on_partial: Optional[Callable[[str], Awaitable[None]]] = None,
) -> str:
    """Картинку понимает не каждая модель: сначала зрячая, потом резервный провайдер."""
    if config.AI_MODEL_VISION:
        text = await _stream_answer(
            messages,
            max_tokens=max_tokens,
            model=config.AI_MODEL_VISION,
            on_partial=on_partial,
        )
        if text:
            return text

    if not _backup_ready():
        return ""

    return await _stream_once(
        messages,
        max_tokens=max_tokens,
        model=config.AI_BACKUP_MODEL,
        force=True,
        on_partial=on_partial,
        api_key=config.AI_BACKUP_API_KEY,
        api_url=config.AI_BACKUP_API_URL,
        kind=config.AI_BACKUP_API_KIND,
    )


async def ask_model(
    chat_id: int,
    user_text: str,
    author: str,
    media: dict | None = None,
    user_id: int | None = None,
    on_partial: Optional[Callable[[str], Awaitable[None]]] = None,
) -> str:
    history = HISTORY.setdefault(chat_id, deque(maxlen=HISTORY_SIZE))
    if not history and chat_id not in _history_loaded:
        # После перезапуска поднимаем хвост прошлого разговора из базы.
        _history_loaded.add(chat_id)
        for turn in await ai_dialog.recent(chat_id):
            history.append(turn)

    own_answers = [
        turn["content"] for turn in history if turn.get("role") == "assistant"
    ]
    started = time.monotonic()

    query = user_text
    if not query and own_answers:
        # Пинг без текста: продолжаем собственную последнюю мысль.
        query = own_answers[-1][:200]

    # Бриф и свежие данные друг от друга не зависят — гоним их вместе.
    personal = bool(user_id) and ai_context.is_about_data(user_text or query)
    plan_job = asyncio.ensure_future(_plan(author, user_text))
    web_job = (
        asyncio.ensure_future(web_context(query))
        if _needs_web(query) and not personal
        else None
    )

    try:
        plan = await asyncio.wait_for(asyncio.shield(plan_job), timeout=PLAN_WAIT)
    except asyncio.TimeoutError:
        logger.info("Оркестратор думает дольше %.0f с, отвечаю без брифа", PLAN_WAIT)
        plan = ""

    conflict = bool(
        (plan and re.search(r"срач|агресс|конфликт|оскорб|руга", plan, re.IGNORECASE))
        or re.search(
            r"нахуй|похуй|нихуя|хуй|бля|пизд|ебан|заеб|дебил|мудак|идиот|дурак|заткн",
            user_text or "",
            re.IGNORECASE,
        )
    )

    persona = load_persona()
    system_prompt = NAME_PROMPT + BOT_PROMPT + SENSE_PROMPT
    system_prompt += f"\n\nСегодня {datetime.now():%d.%m.%Y}."
    data_block = ""
    if user_id:
        system_prompt += ai_memory.block(await ai_memory.facts(user_id))
        data_block = await ai_context.build(user_text or query, user_id)
        system_prompt += data_block
    # Ники в данных бота — латиница по делу, её нельзя вычищать как опечатку.
    extra_latin = {
        word.lower() for word in re.findall(r"[A-Za-z][A-Za-z0-9_\-]{1,}", data_block)
    }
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

    deep = _wants_deep(user_text or query)
    if deep:
        system_prompt += DEEP_PROMPT
        messages[0]["content"] = system_prompt
    limit = config.AI_MAX_TOKENS_DEEP if deep else config.AI_MAX_TOKENS

    context = await web_job if web_job else ""

    if user_text:
        content = f"{author}: {user_text}"
    elif media:
        content = f"{author} прислал {'картинку' if not media.get('note') else media['note']}."
    else:
        content = (
            f"{author} пинганул тебя без вопроса. Ответь на последнее сообщение "
            "чата по существу, коротко."
        )
    # В историю и в базу идёт чистая реплика, без брифа и свежих новостей:
    # они нужны только для текущего ответа и через день уже мусор.
    spoken = content
    if plan:
        content = (
            f"{content}\n\nБриф от оркестратора (используй как опору для ответа, "
            f"сам бриф не пересказывай):\n{plan}"
        )
    if context:
        content = (
            f"{content}\n\n{context}\n\n"
            "Ответь по этим свежим данным и не говори, что твои знания ограничены."
        )

    turn: dict = {"role": "user", "content": content}
    if media and media.get("parts"):
        turn["media"] = media["parts"]
        if media.get("note"):
            content = f"{content}\n\nПометка к картинке: {media['note']}."
            turn["content"] = content
    messages.append(turn)
    history.append({"role": "user", "content": spoken})
    await ai_dialog.remember(chat_id, user_id or 0, "user", spoken)
    logger.info(
        "Подготовка ответа %.1f с, веб %s%s",
        time.monotonic() - started,
        "да" if context else "нет",
        " (развёрнутый)" if deep else "",
    )

    has_image = bool(media and media.get("parts"))
    if has_image:
        # Текстовые модели на фото отвечают 404 и уходят в карантин на час,
        # поэтому картинки сразу идут зрячей модели, минуя текстовую цепочку.
        model_used = config.AI_MODEL_VISION or config.AI_BACKUP_MODEL or "резерв"
        text = await _vision_answer(
            messages,
            max_tokens=limit,
            on_partial=on_partial,
        )
    else:
        model_used = config.AI_MODEL_EXECUTOR
        text = await _stream_answer(
            messages,
            thinking=False,
            max_tokens=limit,
            model=model_used,
            on_partial=on_partial,
        )

    if text and conflict:
        text = soften_profanity(text)

    if not text and not has_image:
        # Исполнитель молчит — отвечаем тем, кто уже разобрал сообщение.
        logger.warning("Исполнитель %s молчит, отвечаю оркестратором", config.AI_MODEL_EXECUTOR)
        model_used = config.AI_MODEL
        text = await _stream_answer(
            messages,
            thinking=False,
            max_tokens=limit,
            model=model_used,
        )

    if not text and not has_image and config.AI_MODEL_FALLBACK:
        # Оба молчат или упираются в лимит — резервная, чтобы не ждать ещё таймаут.
        logger.warning("Оркестратор не ответил, пробую резервную модель")
        model_used = config.AI_MODEL_FALLBACK
        text = await _stream_answer(
            messages,
            thinking=False,
            max_tokens=limit,
            model=model_used,
        )

    if not text and not has_image:
        model_used = config.AI_MODEL_EXECUTOR
        text = await _stream_answer(
            messages,
            thinking=False,
            max_tokens=limit,
            temperature=0.85,
            model=model_used,
            allow_backup=True,
        )

    if text:
        logger.info(
            "Ответила %s за %.1f с",
            model_used,
            time.monotonic() - started,
        )

    # В блоках кода латиница — норма, там её не трогаем.
    slips = _latin_slips(text, extra_latin) if text and "```" not in text else []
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
            model=config.AI_MODEL_EXECUTOR,
        )
        if retry and len(_latin_slips(retry, extra_latin)) < len(slips):
            text = retry

    if text and _has_foreign(text):
        retry = await _stream_answer(
            messages,
            max_tokens=limit,
            temperature=0.3,
            model=config.AI_MODEL_EXECUTOR,
        )
        text = retry if retry and not _has_foreign(retry) else _strip_foreign(text)

    if text and "```" not in text:
        text = _fix_homoglyphs(text)

    if text and "```" not in text:
        leftover = _latin_slips(text, extra_latin)
        if leftover:
            for word in leftover:
                text = re.sub(rf"[^\s]*{re.escape(word)}[^\s]*", "", text)
            text = re.sub(r"\s+([,.;:!?])", r"\1", text)
            text = re.sub(r"\s{2,}", " ", text).strip()

    if text:
        # В обычном режиме держим ответы короткими, в развёрнутом — не режем.
        text = _shorten(text, limit=3400 if deep else 420)

    if text:
        history.append({"role": "assistant", "content": text})
        await ai_dialog.remember(chat_id, user_id or 0, "assistant", text)
        if user_id:
            _memory_tick(chat_id, user_id)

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
    cleaned = re.sub(r"\bhelix\b|\bхеликс\b", " ", cleaned, flags=re.IGNORECASE)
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


async def warmup_models() -> None:
    """Проверяет модели в фоне: первый живой запрос не должен ждать молчащую."""
    logger.info("Картинки и графики: %s", ai_media.capabilities())
    if not config.AI_API_KEY:
        return

    pairs = (
        ("\u043e\u0440\u043a\u0435\u0441\u0442\u0440\u0430\u0442\u043e\u0440", config.AI_MODEL),
        ("\u0438\u0441\u043f\u043e\u043b\u043d\u0438\u0442\u0435\u043b\u044c", config.AI_MODEL_EXECUTOR),
        ("\u0440\u0435\u0437\u0435\u0440\u0432", config.AI_MODEL_FALLBACK),
    )

    async def probe(label: str, model: str) -> None:
        if not model:
            return
        started = time.monotonic()
        alive = await _stream_answer(
            [{"role": "user", "content": "ping"}],
            max_tokens=24,
            temperature=0.0,
            model=model,
            timeout=PROBE_TIMEOUT,
        )
        logger.info(
            "\u041c\u043e\u0434\u0435\u043b\u044c %s %s: %s \u0437\u0430 %.1f \u0441",
            label,
            model,
            "\u0436\u0438\u0432\u0430\u044f" if alive else "\u043c\u043e\u043b\u0447\u0438\u0442",
            time.monotonic() - started,
        )

    await asyncio.gather(*(probe(label, model) for label, model in pairs))


async def model_health_worker() -> None:
    """Возвращает в работу модели, которые раньше не ответили.

    Молчащую модель нельзя проверять в запросе пользователя — он будет ждать
    таймаут. Поэтому недоступные модели перепроверяются в фоне.
    """
    while True:
        await asyncio.sleep(MODEL_HEALTH_INTERVAL)
        now = time.time()
        for model, until in list(_dead_models.items()):
            if until <= now:
                _dead_models.pop(model, None)
                continue

            started = time.monotonic()
            alive = await _stream_answer(
                [{"role": "user", "content": "ping"}],
                max_tokens=8,
                temperature=0.0,
                model=model,
                timeout=PROBE_TIMEOUT,
                force=True,
            )
            logger.info(
                "\u041f\u0435\u0440\u0435\u043f\u0440\u043e\u0432\u0435\u0440\u043a\u0430 %s: %s \u0437\u0430 %.1f \u0441",
                model,
                "\u0436\u0438\u0432\u0430\u044f" if alive else "\u043c\u043e\u043b\u0447\u0438\u0442",
                time.monotonic() - started,
            )


async def _ping_report() -> str:
    lines = ["\U0001f9ea <b>\u041c\u043e\u0434\u0435\u043b\u0438 Helix 1.6</b>"]
    pairs = (
        ("\u043e\u0440\u043a\u0435\u0441\u0442\u0440\u0430\u0442\u043e\u0440", config.AI_MODEL),
        ("\u0438\u0441\u043f\u043e\u043b\u043d\u0438\u0442\u0435\u043b\u044c", config.AI_MODEL_EXECUTOR),
        ("\u0440\u0435\u0437\u0435\u0440\u0432", config.AI_MODEL_FALLBACK),
    )

    for label, model in pairs:
        if not model:
            continue
        # Проверка должна быть честной: снимаем метку «недоступна» перед запросом.
        _dead_models.pop(model, None)
        started = time.monotonic()
        probe = await _stream_answer(
            [{"role": "user", "content": "\u041e\u0442\u0432\u0435\u0442\u044c \u043e\u0434\u043d\u0438\u043c \u0441\u043b\u043e\u0432\u043e\u043c: \u0440\u0430\u0431\u043e\u0442\u0430\u0435\u0442"}],
            max_tokens=24,
            temperature=0.1,
            model=model,
            timeout=PROBE_TIMEOUT,
            force=True,
        )
        spent = time.monotonic() - started
        if probe:
            lines.append(f"\u2705 {label}: <code>{esc(model)}</code> \u2014 {spent:.1f} \u0441")
        else:
            lines.append(
                f"\u274c {label}: <code>{esc(model)}</code> \u2014 "
                f"\u043c\u043e\u043b\u0447\u0438\u0442 ({spent:.1f} \u0441)"
            )

    return "\n".join(lines)


@router.message(lambda message: command_is(message, "ai"))
async def ai_toggle(message: Message) -> None:
    user = message.from_user
    if user is None or not is_secret_moderator(user.id):
        return

    tokens = (message.text or "").split()[1:]
    mode = tokens[0].lower() if tokens else ""
    scope = tokens[1].lower() if len(tokens) > 1 else "all"

    if mode == "ping":
        await message.answer(await _ping_report())
        return

    if mode not in {"on", "off", "\u0432\u043a\u043b", "\u0432\u044b\u043a\u043b"}:
        await message.answer(
            "<code>/ai on</code> \u2014 \u0432\u043a\u043b\u044e\u0447\u0438\u0442\u044c \u0432\u043e \u0432\u0441\u0435\u0445 \u0447\u0430\u0442\u0430\u0445\n"
            "<code>/ai off</code> \u2014 \u0432\u044b\u043a\u043b\u044e\u0447\u0438\u0442\u044c \u0432\u043e \u0432\u0441\u0435\u0445 \u0447\u0430\u0442\u0430\u0445\n"
            "<code>/ai on here</code> \u2014 \u0442\u043e\u043b\u044c\u043a\u043e \u0432 \u044d\u0442\u043e\u043c \u0447\u0430\u0442\u0435\n"
            "<code>/ai ping</code> \u2014 \u043f\u0440\u043e\u0432\u0435\u0440\u0438\u0442\u044c, \u043a\u0430\u043a\u0438\u0435 \u043c\u043e\u0434\u0435\u043b\u0438 \u0436\u0438\u0432\u044b"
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


async def _send_with_retry(send, *args, **kwargs):
    """Связь с Телеграмом иногда рвётся на один пакет — повторяем отправку."""
    for attempt in range(3):
        try:
            return await send(*args, **kwargs)
        except TelegramNetworkError:
            logger.warning("Телеграм не принял сообщение (попытка %d)", attempt + 1)
            await asyncio.sleep(1.0 + attempt)
    return None


@router.message(lambda message: command_is(message, "забудь", "forget"))
async def forget_command(message: Message) -> None:
    if message.from_user is not None:
        await ai_memory.forget(message.from_user.id)
        await ai_dialog.forget(message.from_user.id)
        HISTORY.pop(message.chat.id, None)
        _history_loaded.discard(message.chat.id)
    await message.reply("Стёр, что помнил о тебе. Начнём с чистого листа.")


@router.message(lambda message: command_is(message, "лимит", "лимиты", "limit", "limits"))
async def limit_command(message: Message) -> None:
    if message.from_user is None:
        return

    limit, vip = await ai_limits.limit_for(message.from_user.id)
    used = await ai_limits.used_today(message.from_user.id)
    left = max(0, limit - used)
    if vip:
        note = "У тебя ВИП, поэтому лимит <b>100</b> в день ✨"
    else:
        note = "Обычный лимит — <b>20</b> в день. С ВИПом будет <b>100</b>: /vip"

    await message.reply(
        "🧠 <b>Запросы к ИИ</b>\n\n"
        f"Осталось сегодня: <b>{left}</b> из <b>{limit}</b>\n"
        f"{note}"
    )


_history_loaded: set[int] = set()
_memory_calls: dict[int, int] = {}
_last_reaction: dict[int, float] = {}
REACTION_COOLDOWN = 90
REACTIONS = (
    (("ахах", "хаха", "лол", "рофл", "кек", "ору", "ржал", "ржака"), "😂"),
    (("жиза", "база", "имба", "плюсую", "согласен"), "💯"),
    (("кринж", "фу", "ужас", "стыд"), "🗿"),
    (("люблю", "обожаю", "милый", "милая", "няш"), "❤️"),
    (("спасибо", "спс", "благодар"), "🙏"),
    (("привет", "прив", "хай", "здравствуй"), "👋"),
    (("груст", "устал", "тяжело", "плохо мне", "депресс"), "🤗"),
    (("победил", "выиграл", "топ", "рекорд", "легенда"), "🏆"),
    (("думаю", "интересно", "почему", "как так"), "🤔"),
)


def _reaction_for(text: str) -> str:
    lowered = (text or "").lower()
    for words, emoji in REACTIONS:
        if any(word in lowered for word in words):
            return emoji
    return ""


async def _maybe_react(message: Message, text: str) -> None:
    """На стикер или шутку хватает реакции: это быстрее ответа и не спамит."""
    sticker = getattr(message, "sticker", None)
    emoji = getattr(sticker, "emoji", "") or _reaction_for(text)
    if not emoji:
        return
    chat_id = message.chat.id
    if time.time() - _last_reaction.get(chat_id, 0.0) < REACTION_COOLDOWN:
        return
    _last_reaction[chat_id] = time.time()
    try:
        from aiogram.types import ReactionTypeEmoji

        await message.react([ReactionTypeEmoji(emoji=emoji)])
    except Exception:
        logger.info("реакция не поставилась", exc_info=True)


def _memory_tick(chat_id: int, user_id: int) -> None:
    count = _memory_calls.get(user_id, 0) + 1
    if count < ai_memory.EXTRACT_EVERY:
        _memory_calls[user_id] = count
        return
    _memory_calls[user_id] = 0
    asyncio.ensure_future(_update_memory(chat_id, user_id))


async def _update_memory(chat_id: int, user_id: int) -> None:
    """Раз в несколько реплик просим дешёвую модель выписать факты о человеке."""
    try:
        turns = list(HISTORY.get(chat_id, ()))[-6:]
        if not turns:
            return
        dialogue = "\n".join(
            f"{'бот' if turn['role'] == 'assistant' else 'человек'}: "
            f"{str(turn.get('content'))[:300]}"
            for turn in turns
        )
        known = await ai_memory.facts(user_id)
        text = await _stream_answer(
            [
                {"role": "system", "content": ai_memory.EXTRACT_PROMPT},
                {
                    "role": "user",
                    "content": f"Что уже известно:\n{known or 'ничего'}\n\n"
                    f"Диалог:\n{dialogue}\n\nОбнови память о человеке.",
                },
            ],
            thinking=False,
            max_tokens=160,
            temperature=0.2,
            model=config.AI_MODEL_FAST or config.AI_MODEL,
        )
        if not text or "UNCHANGED" in text.upper():
            return
        lines = [
            line.strip(" -•\t")
            for line in text.splitlines()
            if line.strip() and "UNCHANGED" not in line.upper()
        ]
        cleaned = "\n".join(f"- {line}" for line in lines if line)[: ai_memory.FACTS_LIMIT]
        if cleaned:
            await ai_memory.remember(user_id, chat_id, cleaned)
    except Exception:
        logger.warning("память не обновилась", exc_info=True)


class _LiveAnswer:
    """Показывает ответ по мере генерации: первая порция — сообщением, дальше правки."""

    def __init__(self, message: Message) -> None:
        self.message = message
        self.sent: Optional[Message] = None
        self.text = ""
        self.shown_html = ""
        self.shown_at = 0.0

    async def update(self, text: str) -> None:
        if len(text) < 24 or text == self.text:
            return
        moment = time.time()
        if moment - self.shown_at < 1.1:
            return
        if text.count("```") % 2:
            return
        self.text = text
        self.shown_at = moment
        html = render_html(text)
        try:
            if self.sent is None:
                self.sent = await self.message.reply(html, parse_mode="HTML")
            else:
                await self.sent.edit_text(html, parse_mode="HTML")
            self.shown_html = html
        except Exception:
            logger.info("правка ответа не прошла", exc_info=True)

    async def finish(self, html: str) -> bool:
        """Доводит показанный ответ до финального вида. False — нужен новый."""
        if self.sent is None:
            return False
        if html == self.shown_html:
            return True
        try:
            await self.sent.edit_text(html, parse_mode="HTML")
            self.shown_html = html
            return True
        except Exception as error:
            # «message is not modified» — текст уже такой, повтор не нужен.
            if "not modified" in str(error).lower():
                return True
            logger.info("финальная правка не прошла", exc_info=True)
            return False

    async def drop(self) -> None:
        if self.sent is None:
            return
        try:
            await self.sent.delete()
        except Exception:
            logger.info("промежуточный ответ не удалился", exc_info=True)
        self.sent = None

    @property
    def shown(self) -> bool:
        return self.sent is not None


def quota_recent(window: float = 300.0) -> bool:
    return time.time() - _last_quota_at < window


def has_media(message: Message) -> bool:
    """Картинка, стикер, гифка, видео или голосовое — всё, что модель понимает."""
    if (
        message.photo
        or message.sticker
        or message.animation
        or message.video
        or message.video_note
        or message.voice
        or message.audio
    ):
        return True
    return bool(
        message.document
        and (message.document.mime_type or "").startswith(("image/", "video/"))
    )


@router.message(lambda message: message.text is not None or has_media(message))
async def ai_reply(message: Message) -> None:
    text = (message.text or message.caption or "").strip()
    with_media = has_media(message)
    if not text and (message.entities or message.caption_entities):
        # Премиум-эмодзи в тексте не видны, модели нужна хотя бы пометка.
        text = "(кастомные эмодзи)"

    if not text and not with_media:
        return
    if text.startswith("/") and not with_media:
        return

    if message.from_user is None or message.from_user.is_bot:
        return

    author_name = message.from_user.first_name or "кто-то"
    lowered = text.lower()

    if "забудь меня" in lowered or lowered.strip() in {"забудь", "forget me"}:
        await ai_memory.forget(message.from_user.id)
        await ai_dialog.forget(message.from_user.id)
        HISTORY.pop(message.chat.id, None)
        _history_loaded.discard(message.chat.id)
        await message.reply("Стёр, что помнил о тебе. Начнём с чистого листа.")
        return

    username = await bot_username(message.bot)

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
        if mentioned or replied_to_bot or by_name:
            logger.info(
                "\u0418\u0418 \u0432\u044b\u043a\u043b\u044e\u0447\u0435\u043d\u0430 \u0432 \u0447\u0430\u0442\u0435 %s, \u043f\u0440\u043e\u043f\u0443\u0441\u043a\u0430\u044e \u043e\u0431\u0440\u0430\u0449\u0435\u043d\u0438\u0435",
                message.chat.id,
            )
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

    allowed, used, limit = await ai_limits.take(message.from_user.id)
    if not allowed:
        await _send_with_retry(
            message.reply,
            "🚫 <b>Лимит на сегодня</b>\n\n"
            f"Ты израсходовал все <b>{limit}</b> запросов к ИИ.\n"
            "Обычным хватает 20 в день, с ВИПом — 100. Новые будут после полуночи.",
        )
        return
    _last_answer_at[message.chat.id] = current

    question = _clean_incoming(text, username) if username else text
    if question.strip() in {"", "."}:
        question = ""
    author = author_name

    media = await ai_media.message_media(message) if with_media else None

    await _maybe_react(message, question or text)
    live = _LiveAnswer(message)

    task = asyncio.create_task(
        ask_model(
            message.chat.id,
            question,
            author,
            media,
            user_id=message.from_user.id,
            on_partial=live.update,
        )
    )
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
        await live.drop()
        await ai_limits.refund(message.from_user.id)
        note = (
            "⚠️ У модели кончился лимит запросов, отвечу, когда он обновится."
            if quota_recent()
            else "⚠️ Helix затупил, попробуй ещё раз."
        )
        await _send_with_retry(message.reply, note)
        return

    answer, chart = ai_media.take_chart(answer)
    answer = strip_questions(to_plain(answer))

    if chart:
        await live.drop()
        await _send_chart(message, chart, answer)
        return

    if not answer:
        await live.drop()
        return

    chunks = split_message(answer)
    if live.shown and len(chunks) == 1 and await live.finish(render_html(chunks[0])):
        # Ответ уже виден и совпал с финальным: второе сообщение не нужно.
        return

    await live.drop()
    for index, chunk in enumerate(chunks):
        send = message.answer if index else message.reply
        await _send_with_retry(send, render_html(chunk), parse_mode="HTML")


async def _send_chart(message: Message, spec: dict, caption: str) -> None:
    """График уходит картинкой, текст ответа — подписью или следующим сообщением."""
    try:
        path = await asyncio.to_thread(ai_media.render_chart, spec)
    except Exception:
        logger.warning("график не нарисовался", exc_info=True)
        if caption:
            for index, chunk in enumerate(split_message(caption)):
                send = message.answer if index else message.reply
                await _send_with_retry(send, render_html(chunk), parse_mode="HTML")
        return

    try:
        short = len(caption) <= 900
        await message.reply_photo(
            FSInputFile(path),
            caption=caption if short else None,
        )
        if not short:
            for chunk in split_message(caption):
                await _send_with_retry(message.answer, render_html(chunk), parse_mode="HTML")
    except Exception:
        logger.warning("график не отправился", exc_info=True)
    finally:
        path.unlink(missing_ok=True)
