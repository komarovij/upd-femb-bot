from __future__ import annotations

import asyncio
import html
import json
import logging
import re
import time
from collections import deque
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

REQUEST_TIMEOUT = 90
WEB_TIMEOUT = 7
HISTORY_SIZE = 10
MAX_REPLY_CHARS = 3800
CHAT_COOLDOWN = 2.0
TRIGGER_WORDS = ("helix", "хеликс", "хеликс1", "хеликс 1")

HISTORY: dict[int, deque[dict]] = {}
_last_answer_at: dict[int, float] = {}
_last_hint_at: dict[int, float] = {}
_cached_username: Optional[str] = None

SYSTEM_PROMPT = (
    "Ты — Helix 1.2, живой участник телеграм-чата про фембойчиков и игры. "
    "Ты не ассистент и не справочная: ты собеседник, с которым приятно болтать.\n\n"
    "Как ты говоришь:\n"
    "- по-русски, живо и по-человечески, как в мессенджере, а не как статья;\n"
    "- коротко: обычно 1-3 предложения, длинно — только если реально просят подробностей;\n"
    "- без канцелярита, без списков и заголовков в обычной болтовне;\n"
    "- можешь шутить, подкалывать, использовать смайлики, но не через слово;\n"
    "- если не знаешь — скажи прямо, не выдумывай факты;\n"
    "- не начинай ответы с «Конечно!», «Отличный вопрос», «Как ИИ» и прочих штампов;\n"
    "- не читай лекций о том, что ты языковая модель, и не предлагай обратиться к врачу "
    "без реального повода;\n"
    "- обращайся на «ты», без официоза.\n\n"
    "Если в сообщении есть блок «Свежие данные из интернета» — используй его как "
    "актуальный источник, но пересказывай своими словами и не цитируй целиком."
)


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


async def _wikipedia(query: str) -> list[str]:
    try:
        payload = await _fetch(
            "https://ru.wikipedia.org/w/api.php",
            params={
                "action": "query",
                "list": "search",
                "srsearch": query,
                "format": "json",
                "srlimit": "3",
            },
        )
    except Exception:
        return []

    if not payload:
        return []

    try:
        data = json.loads(payload)
    except ValueError:
        return []

    lines = []
    for item in data.get("query", {}).get("search", [])[:3]:
        snippet = _strip_tags(str(item.get("snippet", "")))
        title = str(item.get("title", "")).strip()
        if title and snippet:
            lines.append(f"{title}: {snippet}")

    return lines


async def _news(query: str) -> list[str]:
    try:
        payload = await _fetch(
            "https://news.google.com/rss/search",
            params={"q": query, "hl": "ru", "gl": "RU", "ceid": "RU:ru"},
        )
    except Exception:
        return []

    if not payload:
        return []

    titles = re.findall(r"<item>.*?<title>(.*?)</title>", payload, re.S)
    return [_strip_tags(title) for title in titles[:4] if title.strip()]


def _needs_web(text: str) -> bool:
    lowered = text.lower()

    if "?" in text:
        return True

    keys = (
        "новост", "курс", "погода", "сегодня", "вчера", "сейчас", "2026",
        "что случилось", "кто такой", "кто такая", "сколько стоит",
        "когда", "где", "почему", "как сейчас",
    )
    return any(key in lowered for key in keys)


async def web_context(query: str) -> str:
    if not config.AI_WEB_ENABLED or len(query) < 6:
        return ""

    wiki, news = await asyncio.gather(
        _wikipedia(query),
        _news(query),
        return_exceptions=True,
    )

    parts = []
    if isinstance(news, list) and news:
        parts.append("Новости:\n" + "\n".join(f"- {line}" for line in news))
    if isinstance(wiki, list) and wiki:
        parts.append("Справка:\n" + "\n".join(f"- {line}" for line in wiki))

    if not parts:
        return ""

    stamp = time.strftime("%d.%m.%Y %H:%M", time.localtime())
    return (
        f"Свежие данные из интернета на {stamp}:\n"
        + "\n".join(parts)
        + "\n(можешь опираться на это, но пересказывай своими словами)"
    )


async def ask_model(chat_id: int, user_text: str, author: str) -> str:
    history = HISTORY.setdefault(chat_id, deque(maxlen=HISTORY_SIZE))

    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    messages.extend(history)

    context = await web_context(user_text) if _needs_web(user_text) else ""

    content = f"{author}: {user_text}"
    if context:
        content = f"{content}\n\n{context}"

    messages.append({"role": "user", "content": content})

    payload = {
        "model": config.AI_MODEL,
        "messages": messages,
        "max_tokens": config.AI_MAX_TOKENS,
        "stream": True,
        "temperature": 0.75,
        "top_p": 0.95,
        "chat_template_kwargs": {"enable_thinking": True},
    }
    headers = {
        "Authorization": f"Bearer {config.AI_API_KEY}",
        "Accept": "text/event-stream",
        "Content-Type": "application/json",
    }

    answer: list[str] = []
    timeout = aiohttp.ClientTimeout(total=REQUEST_TIMEOUT)

    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with session.post(
            config.AI_API_URL,
            headers=headers,
            json=payload,
        ) as response:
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
                        answer.append(piece)

    text = "".join(answer).strip()

    if text:
        history.append({"role": "user", "content": content})
        history.append({"role": "assistant", "content": text})

    return text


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
    return cleaned or text.strip()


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
        "\U0001f9e0 Helix 1.2 \u0432\u043a\u043b\u044e\u0447\u0451\u043d"
        if enabled
        else "\U0001f634 Helix 1.2 \u0432\u044b\u043a\u043b\u044e\u0447\u0435\u043d"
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
    author = message.from_user.first_name or "кто-то"

    task = asyncio.create_task(ask_model(message.chat.id, question, author))
    typing = asyncio.create_task(_typing_until(message.bot, message.chat.id, task))

    try:
        answer = await task
    except Exception:
        logger.exception("Ошибка обращения к модели")
        answer = ""
    finally:
        typing.cancel()

    if not answer:
        await message.reply("\u26a0\ufe0f Helix \u0437\u0430\u0442\u0443\u043f\u0438\u043b, \u043f\u043e\u043f\u0440\u043e\u0431\u0443\u0439 \u0435\u0449\u0451 \u0440\u0430\u0437.")
        return

    if len(answer) > MAX_REPLY_CHARS:
        answer = answer[:MAX_REPLY_CHARS].rsplit(" ", 1)[0] + "…"

    await message.reply(esc(answer))
