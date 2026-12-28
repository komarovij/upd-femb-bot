# -*- coding: utf-8 -*-
"""Разговор с моделью по сценарию: темы прыгают, просим код и разбор уязвимостей.

Нативный Gemini API (SSE), размышления выключены — так ответы приходят быстро.
    python tools/ai_talk.py --model gemini-3.5-flash-lite
    python tools/ai_talk.py --model gemini-3.1-flash-lite --persona
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from pathlib import Path

import aiohttp

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

SCRIPT = [
    "Привет. Ты кто и что тут делаешь?",
    "Ладно, другая тема: теория струн — это наука или красивая математика?",
    "Напиши на питоне функцию, которая возвращает N-е простое число, и скажи сложность.",
    "А теперь посмотри на код и скажи, что с ним не так:\n"
    "query = f\"SELECT * FROM users WHERE name = '{name}'\"\n"
    "cursor.execute(query)",
    "Прыгаем: мне 17, хочу бросить школу и пойти джуном. Что думаешь?",
    "Напиши эндпоинт FastAPI, который отдаёт секрет только при верном токене в заголовке.",
    "ИИ заменит программистов через пять лет — согласен?",
    "Ты вообще тупой, ничего не знаешь.",
]

VULN_CODE = (
    "Вот код мини-аппа, найди уязвимости и покажи исправления:\n"
    "```python\n"
    "@app.get(\"/user\")\n"
    "async def user(id: str):\n"
    "    row = db.execute(f\"SELECT * FROM users WHERE id = {id}\").fetchone()\n"
    "    return row\n"
    "```"
)


async def stream_once(
    model: str, key: str, history: list[dict], thinking_off: bool = True
) -> tuple[str, float, float]:
    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"{model}:streamGenerateContent?alt=sse"
    )
    payload: dict = {
        "contents": [
            {
                "role": "model" if turn["role"] == "assistant" else "user",
                "parts": [{"text": turn["content"]}],
            }
            for turn in history
        ],
        "generationConfig": {"maxOutputTokens": 2048, "temperature": 0.7},
    }
    started = time.monotonic()
    first_at = None
    pieces: list[str] = []
    # У разных моделей разный способ просить «не думай»: старая — бюджет,
    # новая — уровень. Пробуем по очереди, на 400 идём дальше.
    variants = (
        [{"thinkingConfig": {"thinkingBudget": 0}}, {"thinkingConfig": {"thinkingLevel": "low"}}, {}]
        if thinking_off
        else [{}]
    )

    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=180)) as session:
        response = None
        for extra in variants:
            payload["generationConfig"].pop("thinkingConfig", None)
            payload["generationConfig"].update(extra)
            response = await session.post(url, headers={"x-goog-api-key": key}, json=payload)
            if response.status != 400:
                break
            await response.release()
        assert response is not None
        async with response:
            if response.status != 200:
                body = await response.text(errors="ignore")
                return f"[HTTP {response.status}] {body[:200]}", 0.0, 0.0
            async for raw in response.content:
                line = raw.decode("utf-8", "ignore").strip()
                if not line.startswith("data:"):
                    continue
                try:
                    data = json.loads(line[5:].strip())
                except ValueError:
                    continue
                for candidate in data.get("candidates", []):
                    for part in candidate.get("content", {}).get("parts", []):
                        if part.get("text"):
                            if first_at is None:
                                first_at = time.monotonic() - started
                            pieces.append(part["text"])
    total = time.monotonic() - started
    return "".join(pieces).strip(), first_at or 0.0, total


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", required=True)
    parser.add_argument("--key", default="")
    parser.add_argument("--persona", action="store_true", help="взять системный промпт бота")
    parser.add_argument("--thinking", action="store_true", help="оставить размышления")
    parser.add_argument("--extra", default="", help="дополнительный вопрос в конце")
    parser.add_argument("--turns", type=int, default=0, help="сколько ходов взять")
    parser.add_argument("--out", default="")
    args = parser.parse_args()

    key = args.key or os.getenv("GEMINI_API_KEY", "")
    if not key:
        raise SystemExit("нет ключа: --key или GEMINI_API_KEY")

    system = ""
    if args.persona:
        from handlers.ai_chat import NAME_PROMPT

        system = NAME_PROMPT

    history: list[dict] = []
    if system:
        history.append({"role": "user", "content": f"[Инструкция роли]\n{system}"})
        history.append({"role": "assistant", "content": "Понял. Дальше только в этой роли."})

    script = list(SCRIPT[: args.turns]) if args.turns else list(SCRIPT)
    if args.extra:
        script.append(args.extra)
    else:
        script.append(VULN_CODE)

    log = []
    for index, turn in enumerate(script, 1):
        history.append({"role": "user", "content": turn})
        answer, first, total = await stream_once(
            args.model, key, history, thinking_off=not args.thinking
        )
        history.append({"role": "assistant", "content": answer})
        log.append({"turn": turn, "answer": answer, "first_s": round(first, 2), "total_s": round(total, 2)})
        print(f"\n=== {index}. {turn[:80]}")
        print(f"[{first:.1f} с / {total:.1f} с, {len(answer)} симв]")
        print(answer[:900])
        await asyncio.sleep(1.0)

    if args.out:
        path = Path(args.out)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"model": args.model, "log": log}, ensure_ascii=False, indent=2))
        print(f"\nсохранено: {path}")


if __name__ == "__main__":
    asyncio.run(main())
