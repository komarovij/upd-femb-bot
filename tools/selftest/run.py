#!/usr/bin/env python3
"""Прогон автотеста по всем данжам и сборка отчёта.

    python3 tools/selftest/run.py            # все данжи
    python3 tools/selftest/run.py --keep     # оставить браузер открытым

Скрипт поднимает server.py, открывает /selftest в headless Chromium, ждёт
результат бота в tools/selftest/results/latest.json и пересобирает REPORT.md.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import pathlib
import subprocess
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parents[2]
TOOL = ROOT / "tools" / "selftest"
RESULT = TOOL / "results" / "latest.json"
REPORT = TOOL / "REPORT.md"
SHOTS = TOOL / "shots"

CHROMIUM = "/usr/bin/chromium"


def wait_for_result(browser: subprocess.Popen, timeout: float) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if RESULT.exists():
            return True
        if browser.poll() is not None:
            return RESULT.exists()
        time.sleep(0.5)
    return False


def outcome_icon(outcome: str) -> str:
    return {
        "boss-down": "✓",
        "finished": "✓",
        "stuck": "✗",
        "boss-timeout": "≈",
        "timeout": "≈",
    }.get(outcome, "?")


def build_report(report: dict) -> str:
    lines = ["# Автотест данжей", ""]
    stamp = dt.datetime.fromisoformat(report["startedAt"].replace("Z", "+00:00"))
    lines.append(
        f"Прогон: {stamp:%d.%m.%Y %H:%M} UTC · экран {report.get('viewport', '?')} · "
        "бот играет сам через `window.__dbg`"
    )
    lines.append("")
    lines.append("| данж | комнаты | итог | смертей | hp | сим-время | кадров |")
    lines.append("| --- | --- | --- | --- | --- | --- | --- |")
    for d in report.get("dungeons", []):
        icon = outcome_icon(d["outcome"])
        lines.append(
            f"| {d['code']} · {d['name']} | {d['roomsReached']}/{d['roomsTotal']} | "
            f"{icon} {d['outcome']} | {d['deaths']} | {d.get('playerHp', 0)} | "
            f"{d['simSeconds']} с | {d['frames']} |"
        )
    lines.append("")

    for d in report.get("dungeons", []):
        lines.append(f"## {d['code']} · {d['name']}")
        lines.append("")
        if d.get("boss"):
            lines.append(f"Босс: {d['boss']}, осталось hp: {d.get('bossHpEnd')}")
            lines.append("")
        lines.append("| комната | итог | hp | убито | смертей | кадров |")
        lines.append("| --- | --- | --- | --- | --- | --- |")
        for r in d["rooms"]:
            kind = "босс" if r["boss"] else "комната"
            hp = f"{r['hpStart']}→{r['hpEnd']}"
            if r.get("bossHp") is not None:
                hp += f" (босс {r['bossHp']})"
            lines.append(
                f"| {kind} {r['room']} | {r['outcome']} | {hp} | {r['kills']} | "
                f"{r['deaths']} | {r['frames']} |"
            )
        lines.append("")

    errors = report.get("errors", [])
    lines.append(f"## Ошибки JS: {len(errors)}")
    lines.append("")
    if errors:
        for e in errors:
            lines.append("```")
            lines.append(e.strip())
            lines.append("```")
    else:
        lines.append("Консоль чистая: ни одного исключения за все прогоны.")
    lines.append("")
    tag = report.get("tag", "portrait")
    shots = sorted((SHOTS / tag).glob("*.png")) if (SHOTS / tag).exists() else []
    if shots:
        lines.append("## Кадры")
        lines.append("")
        lines.append("| файл |")
        lines.append("| --- |")
        for s in shots:
            lines.append(f"| [{s.name}](shots/{tag}/{s.name}) |")
        lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8100)
    parser.add_argument("--size", default="390x844", help="окно браузера, WxH")
    parser.add_argument("--tag", default="portrait", help="папка кадров: portrait, pc, …")
    parser.add_argument("--timeout", type=float, default=600)
    parser.add_argument("--keep", action="store_true")
    parser.add_argument("--report", default="REPORT.md")
    args = parser.parse_args()

    width, height = (int(v) for v in args.size.lower().split("x"))
    RESULT.unlink(missing_ok=True)
    shots_dir = SHOTS / args.tag
    if shots_dir.exists():
        for shot in shots_dir.glob("*.png"):
            shot.unlink()

    server = subprocess.Popen(
        [sys.executable, str(TOOL / "server.py"), "--port", str(args.port)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    time.sleep(1.0)

    profile = pathlib.Path("/tmp/selftest-profile")
    browser = subprocess.Popen(
        [
            CHROMIUM,
            "--headless=new",
            "--no-sandbox",
            "--disable-gpu",
            "--hide-scrollbars",
            "--no-first-run",
            "--window-size=390,844",
            f"--user-data-dir={profile}",
            f"http://127.0.0.1:{args.port}/selftest?dungeon_id=0123456789abcdef"
            f"&w={width}&h={height}&tag={args.tag}",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    try:
        ok = wait_for_result(browser, args.timeout)
    finally:
        if not args.keep:
            browser.terminate()
            server.terminate()
            browser.wait(timeout=10)
            server.wait(timeout=10)
        else:
            print(f"браузер и сервер остались жить: http://127.0.0.1:{args.port}/selftest")

    if not ok or not RESULT.exists():
        print("отчёта нет: бот не доиграл или страница не загрузилась", file=sys.stderr)
        return 1

    report = json.loads(RESULT.read_text(encoding="utf-8"))
    out = TOOL / args.report
    out.write_text(build_report(report), encoding="utf-8")

    print("\nданж  комнаты  итог           смертей  hp  время  кадры")
    for d in report.get("dungeons", []):
        print(
            f"{d['code']:>4}  {d['roomsReached']:>2}/{d['roomsTotal']:<4}  "
            f"{d['outcome']:<14}  {d['deaths']:>7}  {d.get('playerHp', 0):>3}  "
            f"{d['simSeconds']:>4}с  {d['frames']:>6}"
        )
    errors = report.get("errors", [])
    print(f"ошибок JS: {len(errors)}")
    for e in errors[:5]:
        print("  -", e.splitlines()[0])
    print(f"\nотчёт: {out.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
