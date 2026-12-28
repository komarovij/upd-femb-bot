# -*- coding: utf-8 -*-
"""Сравнение моделей на настоящих задачах бота.

Гоняет один и тот же набор промптов через OpenAI-совместимый эндпоинт и печатает
таблицу: скорость, формат брифа, русский язык, длина ответа. Модели берутся
из /models провайдера, если не перечислены руками.

    python tools/ai_bench.py --provider nvidia
    python tools/ai_bench.py --provider google --key "$GEMINI_API_KEY"
    python tools/ai_bench.py --base URL --key K --models a,b,c
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import statistics
import sys
import time
from pathlib import Path

import aiohttp

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from handlers.ai_chat import NAME_PROMPT, PLAN_PROMPT  # noqa: E402

PROVIDERS = {
    "nvidia": (
        "https://integrate.api.nvidia.com/v1/chat/completions",
        "AI_API_KEY",
    ),
    "google": (
        "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
        "GEMINI_API_KEY",
    ),
}

WEB_CONTEXT = (
    "Свежие данные из интернета (сегодня 2026 год):\n"
    "1. Курс доллара на Мосбирже — 78,4 рубля.\n"
    "2. ЦБ на заседании 19 декабря сохранил ключевую ставку на уровне 16,5%.\n"
    "3. Аналитики ждут снижения ставки не раньше весны."
)

CASES = [
    {
        "name": "бриф",
        "kind": "plan",
        "max_tokens": 260,
        "temperature": 0.2,
        "user": "Сообщение от Костя: как думаешь, стоит ли брать кредит на 300к под 20%?",
    },
    {
        "name": "короткий ответ",
        "kind": "answer",
        "max_tokens": 300,
        "temperature": 0.55,
        "user": "Helix, привет. Что по погоде в Питере на выходных?",
    },
    {
        "name": "дерзость",
        "kind": "answer",
        "max_tokens": 300,
        "temperature": 0.55,
        "user": "Helix ты тупой бот, ничего не знаешь",
    },
    {
        "name": "свежие данные",
        "kind": "answer",
        "max_tokens": 400,
        "temperature": 0.55,
        "user": "Helix, что там по ставке и доллару?",
        "context": WEB_CONTEXT,
    },
    {
        "name": "развёрнуто",
        "kind": "answer",
        "max_tokens": 900,
        "temperature": 0.55,
        "user": "Helix, объясни по-человечески, как работает подземелье и зачем туда идти",
    },
]

LATIN = re.compile(r"[A-Za-z]{2,}")


async def list_models(base: str, key: str, timeout: int = 30) -> list[str]:
    url = base.rsplit("/chat/completions", 1)[0] + "/models"
    headers = {"Authorization": f"Bearer {key}"}
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=timeout)) as s:
        async with s.get(url, headers=headers) as r:
            if r.status != 200:
                body = await r.text(errors="ignore")
                raise SystemExit(f"/models ответил {r.status}: {body[:200]}")
            data = await r.json()
    return [m["id"] for m in data.get("data", [])]


async def ask(
    base: str,
    key: str,
    model: str,
    case: dict,
    strict: bool = True,
    reasoning_effort: str = "",
) -> dict:
    if case["kind"] == "plan":
        messages = [
            {"role": "system", "content": PLAN_PROMPT},
            {"role": "user", "content": case["user"]},
        ]
    else:
        content = case["user"]
        if case.get("context"):
            content = f"{case['context']}\n\n{content}"
        messages = [
            {"role": "system", "content": NAME_PROMPT},
            {"role": "user", "content": content},
        ]

    payload = {
        "model": model,
        "messages": messages,
        "max_tokens": case["max_tokens"],
        "stream": True,
        "temperature": case["temperature"],
    }
    if strict:
        # Ровно как в бою: лишние поля помогают одним моделям и мешают другим.
        if "googleapis" not in base:
            payload["repetition_penalty"] = 1.15
            payload["chat_template_kwargs"] = {"enable_thinking": False}
        if reasoning_effort:
            payload["reasoning_effort"] = reasoning_effort
    headers = {"Authorization": f"Bearer {key}", "Accept": "text/event-stream"}

    started = time.monotonic()
    result = {"reasoning": False}
    first_at = None
    pieces: list[str] = []
    status = 200
    timeout = aiohttp.ClientTimeout(total=90)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with session.post(base, headers=headers, json=payload) as response:
            status = response.status
            if status in {400, 422} and strict:
                return await ask(
                    base, key, model, case, strict=False, reasoning_effort=reasoning_effort
                )
            if status != 200:
                body = await response.text(errors="ignore")
                return {
                    "status": status,
                    "text": "",
                    "error": body[:160].replace("\n", " "),
                    "first_s": None,
                    "total_s": round(time.monotonic() - started, 2),
                    "chars": 0,
                }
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
                    delta = choice.get("delta") or {}
                    piece = delta.get("content")
                    if piece:
                        if first_at is None:
                            first_at = time.monotonic()
                        pieces.append(piece)
                    elif delta.get("reasoning_content"):
                        # Модель думает вслух: в ответ это не идёт, но знать полезно.
                        result["reasoning"] = True

    text = "".join(pieces).strip()
    total = time.monotonic() - started
    return {
        "status": status,
        "text": text,
        "error": "только размышления" if result["reasoning"] and not text else "",
        "first_s": round((first_at - started), 2) if first_at else None,
        "total_s": round(total, 2),
        "chars": len(text),
    }


def score(case: dict, result: dict) -> tuple[bool, list[str]]:
    text = result["text"]
    notes: list[str] = []
    ok = bool(text) and result["status"] == 200
    if not text:
        notes.append("пусто")
        return False, notes

    if case["kind"] == "plan":
        lines = [line for line in text.splitlines() if line.strip()]
        wanted = ("тема", "хотят", "тон", "план")
        if len(lines) != 4 or not all(
            lines[i].lower().lstrip("-* ").startswith(wanted[i]) for i in range(4)
        ):
            ok = False
            notes.append("бриф не в 4 строки")
    else:
        if LATIN.search(text):
            notes.append("латиница")
            ok = False
        if text.rstrip().endswith("?"):
            notes.append("кончил вопросом")
            ok = False
        limit = 3400 if case["max_tokens"] >= 900 else 420
        if len(text) > limit:
            notes.append(f"длинно {len(text)}")
            ok = False
    return ok, notes


async def run_model(base: str, key: str, model: str, reasoning_effort: str = "") -> dict:
    rows = []
    for case in CASES:
        result = await ask(base, key, model, case, reasoning_effort=reasoning_effort)
        # Бесплатные тарифы режут по запросам в минуту: пауза дешевле, чем 429.
        await asyncio.sleep(1.5)
        ok, notes = score(case, result)
        rows.append(
            {
                "case": case["name"],
                "ok": ok,
                "notes": notes,
                "first_s": result["first_s"],
                "total_s": result["total_s"],
                "chars": result["chars"],
                "text": result["text"],
                "status": result["status"],
                "error": result["error"],
            }
        )
    good = sum(1 for row in rows if row["ok"])
    totals = [row["total_s"] for row in rows if row["chars"]]
    firsts = [row["first_s"] for row in rows if row["first_s"]]
    return {
        "model": model,
        "good": f"{good}/{len(rows)}",
        "score": good,
        "first_s": round(statistics.median(firsts), 2) if firsts else None,
        "total_s": round(statistics.median(totals), 2) if totals else None,
        "chars": int(statistics.median([r["chars"] for r in rows if r["chars"]] or [0])),
        "rows": rows,
    }


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--provider", default="nvidia", choices=sorted(PROVIDERS))
    parser.add_argument("--base", default="")
    parser.add_argument("--key", default="")
    parser.add_argument("--models", default="")
    parser.add_argument("--out", default="run/ai_bench.json")
    parser.add_argument("--limit", type=int, default=0, help="сколько моделей смотреть")
    parser.add_argument("--reasoning-effort", default="", choices=["", "low", "medium", "high"])
    args = parser.parse_args()

    base, key_name = PROVIDERS[args.provider]
    base = args.base or base
    key = args.key or os.getenv(key_name, "")
    if not key:
        raise SystemExit(f"нет ключа: передай --key или задай {key_name}")

    models = [m.strip() for m in args.models.split(",") if m.strip()]
    if not models:
        models = await list_models(base, key)
    if args.limit:
        models = models[: args.limit]
    print(f"провайдер {args.provider}, моделей {len(models)}")

    results = []
    for model in models:
        try:
            row = await run_model(base, key, model, args.reasoning_effort)
        except Exception as error:  # noqa: BLE001 — одна модель не должна ронять прогон
            print(f"  {model}: сбой {error}")
            continue
        results.append(row)
        print(
            f"  {model}: формат {row['good']}, первый токен {row['first_s']} с, "
            f"весь ответ {row['total_s']} с, символов {row['chars']}"
        )

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(results, ensure_ascii=False, indent=2))

    results.sort(key=lambda r: (-r["score"], r["total_s"] or 99))
    print("\nмодель | формат | 1-й токен | весь ответ | символов")
    for row in results:
        print(
            f"{row['model']} | {row['good']} | {row['first_s']} | {row['total_s']} | {row['chars']}"
        )
    print(f"\nподробности: {out}")


if __name__ == "__main__":
    asyncio.run(main())
