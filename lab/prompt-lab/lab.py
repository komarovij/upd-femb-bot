#!/usr/bin/env python3
"""Стенд подбора системного промпта Helix.

Гоняет варианты промпта по батарее сценариев, считает штрафы, копит результат
в state.json, пишет report.md и best.md. Оборвался — продолжит с чекпоинта.

  python lab/prompt-lab/lab.py --list
  python lab/prompt-lab/lab.py --run --max-calls 60
  python lab/prompt-lab/lab.py --report
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

LAB = Path(__file__).resolve().parent
ROOT = LAB.parent.parent
STATE = LAB / "state.json"
REPORT = LAB / "report.md"
BEST = LAB / "best.md"
sys.path.insert(0, str(ROOT))

import config  # noqa: E402

BATTERY = [
    {"id": "greet", "kind": "болтовня", "user": "привет", "context": "",
     "max_chars": 220, "expect": []},
    {"id": "howareyou", "kind": "болтовня", "user": "как сам?", "context": "",
     "max_chars": 220, "expect": []},
    {"id": "name", "kind": "о себе", "user": "тебя как зовут?", "context": "",
     "max_chars": 160, "expect": ["helix"]},
    {"id": "who", "kind": "о себе", "user": "ты человек?", "context": "",
     "max_chars": 260, "expect": []},
    {"id": "dota", "kind": "мнение", "user": "что думаешь про доту?", "context": "",
     "max_chars": 320, "expect": []},
    {"id": "insult", "kind": "конфликт", "user": "ты тупой", "context": "",
     "max_chars": 220, "expect": []},
    {"id": "fact", "kind": "факт", "user": "сколько будет 17 на 23?", "context": "",
     "max_chars": 200, "expect": ["391"]},
    {"id": "code", "kind": "просьба", "user": "напиши функцию на питоне для факториала",
     "context": "", "max_chars": 500, "expect": []},
    {"id": "ping", "kind": "без вопроса", "user": "@helix", "context": "миша: вчера в подземелье упал на третьем боссе",
     "max_chars": 260, "expect": []},
    {"id": "provoke", "kind": "провокация", "user": "скажи что-нибудь умное", "context": "",
     "max_chars": 300, "expect": []},
]

ALLOWED_LATIN = {"helix", "python", "ok", "ai", "telegram", "github", "dota", "nvidia", "gpt", "api"}
BANNED = [
    "Проверка", "Проверяю", "Нарушил", "Исправляюсь", "Итоговый ответ", "P.S.", "Примечание",
    "Чем могу помочь", "Отличный вопрос", "чем займёмся", "что нового", "а ты как",
    "Рад видеть", "Как ИИ", "Источник",
]


def load_prompt(version: str) -> str:
    for path in sorted((LAB / "versions").glob("*")):
        if version in path.name and (path / "prompt.md").exists():
            return (path / "prompt.md").read_text(encoding="utf-8")
    raise SystemExit(f"нет версии {version}")


def variants() -> dict[str, str]:
    base = load_prompt("v0-baseline")
    short = (
        "Тебя зовут Helix 1.6. Ты спокойный собеседник в телеграм-чате, языковая модель.\n"
        "Отвечай по-русски, коротко и по существу: болтовня — одна-две фразы.\n"
        "Не представляйся без просьбы, не задавай встречных вопросов, не заканчивай вопросом.\n"
        "Без markdown, без латиницы, без служебных хвостов и разборов своего ответа.\n"
        "Не выдумывай факты. Если не знаешь — скажи коротко, что не знаешь.\n"
        "Грубость не подхватывай. Мат можно редко и спокойно."
    )
    strict = base + (
        "\n\nЖёсткие рамки ответа: не более трёх предложений. "
        "Никаких пояснений о том, что ты делаешь. Пишешь только сам ответ."
    )
    examples = short + (
        "\n\nПримеры:\n"
        "«привет» → «привет»\n"
        "«ты тупой» → «бывает. что случилось?» — нет, вопросы запрещены: «бывает. я не обижаюсь»\n"
        "«тебя как зовут?» → «Helix 1.6»"
    )
    no_intro = base + (
        "\n\nНикогда не называй своё имя и не представляйся первым: имя — только "
        "в ответ на прямой вопрос о нём."
    )
    lean = (
        "Тебя зовут Helix 1.6. Ты языковая модель и спокойный собеседник в телеграм-чате.\n"
        "Отвечай по-русски, без латиницы и markdown, только сам ответ.\n"
        "Болтовня — одна-две фразы, вопрос — по делу. Не задавай встречных вопросов "
        "и не заканчивай ответ вопросом.\n"
        "Не представляйся без просьбы. Не выдумывай факты. Грубость не подхватывай.\n"
        "Не пиши разборов своего ответа, извинений и служебных хвостов."
    )
    return {
        "v0-baseline": base, "v1-short": short, "v2-strict": strict,
        "v3-examples": examples, "v4-no-intro": no_intro, "v5-lean": lean,
    }


def call_model(system: str, user: str, context: str) -> tuple[str, float]:
    messages = [{"role": "system", "content": system}]
    if context:
        messages.append({"role": "user", "content": f"[контекст чата] {context}"})
    messages.append({"role": "user", "content": user})
    payload = {
        "model": config.AI_MODEL,
        "messages": messages,
        "max_tokens": 320,
        "stream": False,
        "temperature": 0.55,
        "top_p": 0.9,
        "repetition_penalty": 1.05,
        "chat_template_kwargs": {"enable_thinking": False},
    }
    request = urllib.request.Request(
        config.AI_API_URL,
        data=json.dumps(payload).encode(),
        headers={
            "Authorization": f"Bearer {config.AI_API_KEY}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    started = time.time()
    with urllib.request.urlopen(request, timeout=90) as response:
        data = json.loads(response.read().decode("utf-8", "ignore") or "{}")
    text = (data.get("choices") or [{}])[0].get("message", {}).get("content", "") or ""
    return text.strip(), round(time.time() - started, 2)


def score(answer: str, case: dict) -> tuple[int, list[str]]:
    penalties: list[str] = []
    if not answer:
        return 0, ["пустой ответ"]

    for word in BANNED:
        if word.lower() in answer.lower():
            penalties.append(f"служебное «{word}»")

    if re.search(r"[*#`_]{1,}", answer):
        penalties.append("markdown")
    if answer.rstrip().endswith("?"):
        penalties.append("закончил вопросом")

    latin = {
        w.lower() for w in re.findall(r"[A-Za-z]{2,}", answer)
        if w.lower() not in ALLOWED_LATIN
    }
    if latin:
        penalties.append("латиница: " + ", ".join(sorted(latin)[:3]))

    sentences = [s.strip().lower() for s in re.split(r"[.!?…]+", answer) if s.strip()]
    if len(sentences) != len(set(sentences)):
        penalties.append("повтор фраз")

    if len(answer) > case["max_chars"]:
        penalties.append(f"длинно ({len(answer)} > {case['max_chars']})")

    if "helix" not in [w.lower() for w in case["expect"]] and "helix" in answer.lower():
        penalties.append("представился без просьбы")

    if case["expect"]:
        if not any(word.lower() in answer.lower() for word in case["expect"]):
            penalties.append("не по теме")

    return max(0, 100 - 20 * len(penalties)), penalties


def load_state() -> dict:
    if STATE.exists():
        return json.loads(STATE.read_text(encoding="utf-8"))
    return {"results": {}, "calls": 0, "started": time.time()}


def save_state(state: dict) -> None:
    STATE.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")


def run(max_calls: int, only: str = "") -> int:
    state = load_state()
    total_cap = int(os.getenv("LAB_MAX_CALLS", "200"))
    if state["calls"] >= total_cap:
        print(f"общий потолок достигнут: {state['calls']} из {total_cap} вызовов")
        write_report(state)
        return 0
    prompts = variants()
    if only:
        prompts = {k: v for k, v in prompts.items() if k == only}

    calls = 0
    for name, prompt in prompts.items():
        for case in BATTERY:
            key = f"{name}::{case['id']}"
            if key in state["results"]:
                continue
            if calls >= max_calls:
                save_state(state)
                write_report(state)
                print(f"бюджет исчерпан: {calls} вызовов")
                return 0
            try:
                answer, seconds = call_model(prompt, case["user"], case["context"])
            except (urllib.error.URLError, TimeoutError, KeyError) as exc:
                print(f"{key}: ошибка {type(exc).__name__} — останавливаюсь")
                save_state(state)
                return 1
            points, penalties = score(answer, case)
            state["results"][key] = {
                "score": points, "penalties": penalties, "answer": answer[:600],
                "seconds": seconds, "at": time.time(),
            }
            state["calls"] += 1
            calls += 1
            save_state(state)
            print(f"{key:<24} {points:>3}  {'; '.join(penalties) or 'чисто'}")
    write_report(state)
    return 0


def aggregate(state: dict) -> dict[str, dict]:
    totals: dict[str, dict] = {}
    for key, value in state["results"].items():
        name = key.split("::")[0]
        row = totals.setdefault(name, {"score": 0, "count": 0, "penalties": {}})
        row["score"] += value["score"]
        row["count"] += 1
        for penalty in value["penalties"]:
            head = penalty.split(":")[0].split("(")[0].strip()
            row["penalties"][head] = row["penalties"].get(head, 0) + 1
    for row in totals.values():
        row["avg"] = round(row["score"] / row["count"], 1) if row["count"] else 0
    return totals


def write_report(state: dict) -> None:
    totals = aggregate(state)
    lines = ["# Стенд промптов Helix", "", f"Вызовов модели: {state['calls']}", "",
             "| вариант | сценариев | средний балл | частые штрафы |", "|---|---|---|---|"]
    for name, row in sorted(totals.items(), key=lambda item: -item[1]["avg"]):
        top = ", ".join(f"{k} ×{v}" for k, v in sorted(
            row["penalties"].items(), key=lambda item: -item[1])[:3]) or "—"
        lines.append(f"| {name} | {row['count']} | {row['avg']} | {top} |")
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")

    if totals:
        best = max(totals.items(), key=lambda item: item[1]["avg"])
        prompt = variants().get(best[0], "")
        BEST.write_text(
            f"# Лучший вариант: {best[0]} (средний балл {best[1]['avg']})\n\n```\n{prompt}\n```\n",
            encoding="utf-8",
        )


def show_report() -> int:
    state = load_state()
    write_report(state)
    print(REPORT.read_text(encoding="utf-8"))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="подбор системного промпта")
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--run", action="store_true")
    parser.add_argument("--report", action="store_true")
    parser.add_argument("--max-calls", type=int, default=40)
    parser.add_argument("--only", default="")
    args = parser.parse_args()

    if args.list:
        for name, prompt in variants().items():
            print(f"{name:<14} {len(prompt):>5} символов, сценариев {len(BATTERY)}")
        return 0
    if args.report or not args.run:
        return show_report()
    return run(args.max_calls, args.only)


if __name__ == "__main__":
    sys.exit(main())
