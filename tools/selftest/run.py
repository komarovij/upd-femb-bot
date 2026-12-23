#!/usr/bin/env python3
"""Гоняет сценарии автотеста в headless Chromium и собирает отчёты.

    python3 tools/selftest/run.py                        # все сценарии, портрет
    python3 tools/selftest/run.py --matrix               # портрет + ПК
    python3 tools/selftest/run.py --modes mechanics      # только механики
    python3 tools/selftest/run.py --modes play --size 1440x900 --tag pc

Результаты: tools/selftest/results/<mode>-<tag>.json, REPORT.md, report.html.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import datetime
import json
import pathlib
import shutil
import socket
import subprocess
import tempfile
import sys
import time
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[2]
TOOL = ROOT / "tools" / "selftest"
RESULTS = TOOL / "results"
SHOTS = TOOL / "shots"

ALL_MODES = ("play", "mechanics", "content", "camera", "fuzz", "soak", "orient", "trace")
MATRIX = (("portrait", 390, 844), ("landscape", 1440, 900))


def free_port(start: int) -> int:
    for port in range(start, start + 400):
        with socket.socket() as sock:
            try:
                sock.bind(("127.0.0.1", port))
            except OSError:
                continue
            return port
    raise RuntimeError("нет свободного порта")


def chromium_bin() -> str:
    for name in ("chromium", "chromium-browser", "google-chrome"):
        path = shutil.which(name)
        if path:
            return path
    raise RuntimeError("не нашёл chromium")


def run_one(mode: str, tag: str, width: int, height: int, port: int, timeout: int, extra: dict) -> dict:
    """Поднимает сервер, играет сценарий в браузере, возвращает отчёт."""
    out = RESULTS / f"{mode}-{tag}.json"
    out.unlink(missing_ok=True)
    shots_dir = SHOTS / tag
    # чистим только свои кадры: иначе orient стирал скриншоты play
    if shots_dir.exists():
        patterns = {
            "play": ("*-start.png", "*-victory.png", "*-phase2.png", "*-cleared.png"),
            "orient": ("orient-*.png",),
        }.get(mode, ())
        for pattern in patterns:
            for shot in shots_dir.glob(pattern):
                shot.unlink()

    server = subprocess.Popen(
        [sys.executable, str(TOOL / "server.py"), "--port", str(port)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        for _ in range(80):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=0.5).read()
                break
            except Exception:
                time.sleep(0.1)

        query = f"mode={mode}&tag={tag}&w={width}&h={height}&dungeon_id=0123456789abcdef"
        for key, value in extra.items():
            query += f"&{key}={value}"
        url = f"http://127.0.0.1:{port}/selftest?{query}"

        profile = tempfile.mkdtemp(prefix=f"selftest-{mode}-{tag}-")
        browser = subprocess.Popen(
            [
                chromium_bin(),
                "--headless=new",
                "--no-sandbox",
                # свой профиль на прогон: общий каталог блокируется между процессами
                f"--user-data-dir={profile}",
                "--no-first-run",
                "--no-default-browser-check",
                "--disable-extensions",
                "--disable-gpu",
                "--disable-dev-shm-usage",
                "--hide-scrollbars",
                "--mute-audio",
                "--force-device-scale-factor=1",
                f"--window-size={width},{height}",
                url,
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        deadline = time.time() + timeout
        try:
            while time.time() < deadline:
                if out.exists() or browser.poll() is not None:
                    break
                time.sleep(0.3)
            if not out.exists() and browser.poll() is not None:
                tail = b""
                try:
                    tail = browser.stderr.read() or b""
                except Exception:
                    pass
                log = tail.decode("utf-8", "replace").strip().splitlines()[-4:]
                return {
                    "mode": mode,
                    "tag": tag,
                    "ok": False,
                    "timeout": False,
                    "errors": [f"браузер завершился (код {browser.returncode}): " + " | ".join(log)],
                    "dungeons": [],
                    "shots": [],
                }
        finally:
            browser.terminate()
            try:
                browser.wait(timeout=10)
            except subprocess.TimeoutExpired:
                browser.kill()
            shutil.rmtree(profile, ignore_errors=True)
    finally:
        server.terminate()
        try:
            server.wait(timeout=5)
        except subprocess.TimeoutExpired:
            server.kill()

    if not out.exists():
        return {
            "mode": mode,
            "tag": tag,
            "ok": False,
            "timeout": True,
            "errors": [f"сценарий не завершился за {timeout} с"],
            "dungeons": [],
            "shots": [],
        }
    return json.loads(out.read_text(encoding="utf-8"))


def fmt_table(headers: list[str], rows: list[list[str]]) -> list[str]:
    lines = ["| " + " | ".join(headers) + " |", "| " + " | ".join("---" for _ in headers) + " |"]
    for row in rows:
        lines.append("| " + " | ".join(str(cell) for cell in row) + " |")
    return lines


def outcome_ru(value: str) -> str:
    return {
        "boss-down": "✓ босс убит",
        "finished": "✓ данж закрыт",
        "stuck": "✕ застрял",
        "timeout": "✕ не успел",
        "boss-timeout": "✕ босс выжил",
    }.get(value, value or "?")


def build_report(runs: list[dict], started: datetime.datetime) -> str:
    groups: dict[str, list[dict]] = {}
    for run in runs:
        groups.setdefault(run["mode"], []).append(run)

    lines = ["# Автотест данжей", ""]
    lines.append(
        f"Прогон: {started:%d.%m.%Y %H:%M} UTC · сценариев {len(runs)} · "
        "бот играет сам через `window.__dbg`"
    )
    lines.append("")
    rows = []
    for run in runs:
        checks = run.get("checks") or {}
        rows.append(
            [
                run["mode"],
                run.get("viewport", "?"),
                "✓" if run.get("ok") else "✕",
                checks.get("total", 0),
                len(run.get("errors") or []),
                len(run.get("failures") or []),
                f"{run.get('durationMs', 0) / 1000:.0f} с" if run.get("durationMs") else "—",
            ]
        )
    lines += fmt_table(["сценарий", "экран", "итог", "нарушений", "ошибок JS", "провалов", "время"], rows)
    lines.append("")

    for mode in ALL_MODES:
        runs_here = groups.get(mode, [])
        if not runs_here:
            continue
        lines.append(f"## {mode}")
        lines.append("")

        if mode == "play":
            for run in runs_here:
                lines.append(f"### {run.get('viewport', '?')}")
                stats: dict[str, list[int]] = {}
                for d in run.get("dungeons", []):
                    slot = stats.setdefault(d.get("code", "?"), [0, 0])
                    slot[1] += 1
                    if d.get("outcome") in ("finished", "boss-down"):
                        slot[0] += 1
                if any(total > 1 for _, total in stats.values()):
                    summary = ", ".join(f"{code} {ok}/{total}" for code, (ok, total) in stats.items())
                    lines.append(f"Стабильность забегов: {summary}")
                    lines.append("")
                table = []
                for d in run.get("dungeons", []):
                    table.append(
                        [
                            d.get("pass", 1),
                            d.get("code", "?"),
                            d.get("name", ""),
                            f"{d.get('roomsReached', 0)}/{d.get('roomsTotal', 0)}",
                            outcome_ru(d.get("outcome", "")),
                            d.get("deaths", 0),
                            d.get("playerHp", 0),
                            f"{d.get('simSeconds', 0)} с",
                            d.get("frames", 0),
                            "✓" if d.get("resultScreen") else "—",
                            sum(len(room.get("patterns") or []) for room in d.get("rooms", [])),
                        ]
                    )
                lines += fmt_table(
                    [
                        "заход",
                        "данж",
                        "название",
                        "комнаты",
                        "итог",
                        "смертей",
                        "hp",
                        "сим-время",
                        "кадров",
                        "экран",
                        "паттернов",
                    ],
                    table,
                )
                lines.append("")

        elif mode == "content":
            for run in runs_here:
                table = [
                    [("✓" if c.get("ok") else "✕"), c.get("name", ""), c.get("detail", "")]
                    for c in run.get("checksList", [])
                ]
                lines += fmt_table(["итог", "проверка", "детали"], table)
                lines.append("")

        elif mode == "mechanics":
            for run in runs_here:
                lines.append(f"### {run.get('viewport', '?')}")
                table = [
                    [("✓" if c.get("ok") else "✕"), c.get("name", ""), c.get("detail", "")]
                    for c in run.get("checksList", [])
                ]
                lines += fmt_table(["итог", "проверка", "детали"], table)
                lines.append("")

        elif mode == "fuzz":
            for run in runs_here:
                total = sum(d.get("frames", 0) for d in run.get("dungeons", []))
                bad = sum(1 for d in run.get("dungeons", []) if d.get("violations"))
                lines.append(
                    f"### {run.get('viewport', '?')}: {total} кадров случайного ввода, "
                    f"комнат с нарушениями {bad}"
                )
                table = [
                    [
                        d.get("code", "?"),
                        d.get("room", 0),
                        d.get("frames", 0),
                        d.get("pauses", 0),
                        d.get("respawns", 0),
                        d.get("violations", 0),
                    ]
                    for d in run.get("dungeons", [])
                ]
                lines += fmt_table(["данж", "комната", "кадров", "пауз", "возрождений", "нарушений"], table)
                lines.append("")

        elif mode == "soak":
            for run in runs_here:
                lines.append(f"### {run.get('viewport', '?')}")
                table = [
                    [
                        d.get("pass", 1),
                        d.get("code", "?"),
                        f"{d.get('roomsReached', 0)}/{d.get('roomsTotal', 0)}",
                        outcome_ru(d.get("outcome", "")),
                        d.get("frames", 0),
                    ]
                    for d in run.get("dungeons", [])
                ]
                lines += fmt_table(["заход", "данж", "комнаты", "итог", "кадров"], table)
                peak = run.get("peak") or {}
                if peak:
                    lines.append("")
                    lines.append(
                        f"Пики массивов: врагов {peak.get('enemies', 0)}, снарядов "
                        f"{peak.get('projectiles', 0)}, эффектов {peak.get('effects', 0)}"
                    )
                perf = run.get("perf") or {}
                if perf:
                    lines.append("")
                    lines.append(
                        f"Кадр логики: в среднем {perf.get('avgMs', 0)} мс, p95 {perf.get('p95Ms', 0)} мс, "
                        f"максимум {perf.get('maxMs', 0)} мс"
                    )
                lines.append("")

        elif mode == "camera":
            for run in runs_here:
                table = [
                    [
                        d.get("name"),
                        d.get("viewport"),
                        f"{d.get('scale')}",
                        f"{d.get('viewWorld')}",
                        d.get("camera"),
                        "да" if d.get("playerVisible") else "НЕТ",
                        "—" if d.get("bossVisible") is None else ("да" if d.get("bossVisible") else "НЕТ"),
                    ]
                    for d in run.get("dungeons", [])
                ]
                lines += fmt_table(
                    ["комната", "экран", "масштаб", "мир в кадре", "камера", "герой в кадре", "босс в кадре"],
                    table,
                )
                lines.append("")

        elif mode == "orient":
            for run in runs_here:
                table = [
                    [
                        d.get("name", ""),
                        d.get("viewport", ""),
                        d.get("scale", ""),
                        d.get("canvas", ""),
                        "да" if d.get("portrait") else "нет",
                    ]
                    for d in run.get("dungeons", [])
                ]
                lines += fmt_table(["экран", "вьюпорт", "масштаб", "канвас", "портрет"], table)
                lines.append("")

    problems: list[str] = []
    for run in runs:
        for err in run.get("errors") or []:
            problems.append(f"- `{run['mode']}/{run['tag']}` ошибка JS: {err}")
        for fail in run.get("failures") or []:
            problems.append(f"- `{run['mode']}/{run['tag']}` провал: {fail}")
        checks = run.get("checks") or {}
        for v in checks.get("first") or []:
            problems.append(f"- `{run['mode']}/{run['tag']}` нарушение ({v.get('kind')}): {v.get('message')}")
    lines.append("## Проблемы")
    lines.append("")
    lines += problems or ["Не найдено: ошибок JS нет, инварианты держатся, все проверки механик прошли."]
    lines.append("")

    shots = [(run["tag"], name) for run in runs for name in run.get("shots") or []]
    if shots:
        lines.append("## Кадры")
        lines.append("")
        for tag, name in shots[:80]:
            lines.append(f"![{name}](shots/{tag}/{name}.png)")
            lines.append("")
    return "\n".join(lines)


def build_html(runs: list[dict], started: datetime.datetime) -> str:
    def esc(value) -> str:
        return (
            str(value)
            .replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
        )

    cards = []
    for run in runs:
        checks = run.get("checks") or {}
        status = "ok" if run.get("ok") else "bad"
        cards.append(
            f"""<section class="card {status}">
  <h2>{esc(run['mode'])} <small>{esc(run.get('viewport', ''))}</small></h2>
  <p class="badge">{'✓ без проблем' if run.get('ok') else '✕ есть проблемы'}</p>
  <ul>
    <li>нарушений инвариантов: {checks.get('total', 0)}</li>
    <li>ошибок JS: {len(run.get('errors') or [])}</li>
    <li>провалов проверок: {len(run.get('failures') or [])}</li>
  </ul>
</section>"""
        )

    problems = []
    for run in runs:
        for err in run.get("errors") or []:
            problems.append(f"<li><b>{esc(run['mode'])}</b> ошибка JS: {esc(err)}</li>")
        for fail in run.get("failures") or []:
            problems.append(f"<li><b>{esc(run['mode'])}</b> провал: {esc(fail)}</li>")
        for v in (run.get("checks") or {}).get("first") or []:
            problems.append(f"<li><b>{esc(run['mode'])}</b> {esc(v.get('kind'))}: {esc(v.get('message'))}</li>")
    problem_list = "\n".join(problems) or "<li>Проблем не найдено</li>"

    gallery = []
    for run in runs:
        if run["mode"] != "play":
            continue
        for name in run.get("shots") or []:
            gallery.append(
                f'<figure><img src="shots/{esc(run["tag"])}/{esc(name)}.png" alt="{esc(name)}">'
                f"<figcaption>{esc(run['tag'])} · {esc(name)}</figcaption></figure>"
            )
    gallery_html = "\n".join(gallery) or "<p>кадров нет</p>"

    play_rows = []
    for run in runs:
        if run["mode"] != "play":
            continue
        for d in run.get("dungeons", []):
            play_rows.append(
                "<tr>"
                f"<td>{esc(run.get('viewport'))}</td><td>{esc(d.get('code'))}</td>"
                f"<td>{esc(d.get('name'))}</td>"
                f"<td>{d.get('roomsReached', 0)}/{d.get('roomsTotal', 0)}</td>"
                f"<td>{esc(outcome_ru(d.get('outcome', '')))}</td>"
                f"<td>{d.get('deaths', 0)}</td><td>{d.get('playerHp', 0)}</td>"
                f"<td>{d.get('simSeconds', 0)} с</td>"
                "</tr>"
            )

    mech_rows = []
    for run in runs:
        if run["mode"] != "mechanics":
            continue
        for c in run.get("checksList", []):
            mech_rows.append(
                f"<tr><td>{'✓' if c.get('ok') else '✕'}</td><td>{esc(c.get('name'))}</td>"
                f"<td>{esc(c.get('detail', ''))}</td></tr>"
            )

    return f"""<!doctype html>
<html lang="ru">
<meta charset="utf-8">
<title>Автотест данжей</title>
<style>
:root {{ color-scheme: dark; }}
body {{ margin: 0; padding: 32px; background: #0a0c14; color: #d8d5ee;
  font: 15px/1.5 "Inter", system-ui, sans-serif; }}
h1 {{ font-size: 26px; margin: 0 0 4px; }}
h2 {{ font-size: 17px; margin: 22px 0 8px; }}
h2 small {{ color: #7f78a8; font-weight: 400; }}
.sub {{ color: #8b86ad; margin-bottom: 24px; }}
.cards {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 14px; }}
.card {{ background: #11141f; border: 1px solid #1e2335; border-radius: 12px; padding: 16px; }}
.card.ok {{ border-color: #2f6f4f; }}
.card.bad {{ border-color: #7a3140; }}
.badge {{ margin: 0 0 10px; font-weight: 600; }}
.card.ok .badge {{ color: #57d693; }}
.card.bad .badge {{ color: #ff7b8f; }}
ul {{ margin: 0; padding-left: 18px; color: #a9a4c8; }}
table {{ width: 100%; border-collapse: collapse; margin: 12px 0 28px; font-size: 14px; }}
th, td {{ text-align: left; padding: 7px 10px; border-bottom: 1px solid #1b2030; }}
th {{ color: #8b86ad; font-weight: 600; }}
.gallery {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: 12px; }}
figure {{ margin: 0; background: #11141f; border: 1px solid #1e2335; border-radius: 10px; padding: 8px; }}
figure img {{ width: 100%; display: block; image-rendering: pixelated; border-radius: 6px; }}
figcaption {{ color: #7f78a8; font-size: 11px; margin-top: 6px; }}
.problems li {{ color: #ffb3bf; }}
</style>
<h1>Автотест данжей</h1>
<p class="sub">Прогон {started:%d.%m.%Y %H:%M} UTC · сценариев {len(runs)}</p>
<div class="cards">
{''.join(cards)}
</div>
<h2>Проблемы</h2>
<ul class="problems">
{problem_list}
</ul>
<h2>Прохождения</h2>
<table>
<tr><th>экран</th><th>данж</th><th>название</th><th>комнаты</th><th>итог</th><th>смертей</th><th>hp</th><th>сим-время</th></tr>
{''.join(play_rows)}
</table>
<h2>Проверки механик</h2>
<table>
<tr><th>итог</th><th>проверка</th><th>детали</th></tr>
{''.join(mech_rows)}
</table>
<h2>Кадры</h2>
<div class="gallery">
{gallery_html}
</div>
</html>
"""


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--modes", default=",".join(ALL_MODES))
    parser.add_argument("--size", default="390x844")
    parser.add_argument("--tag", default="portrait")
    parser.add_argument("--matrix", action="store_true", help="портрет + ландшафт")
    parser.add_argument("--timeout", type=int, default=600, help="секунд на сценарий")
    parser.add_argument("--jobs", type=int, default=3)
    parser.add_argument("--retries", type=int, default=1, help="повторов упавшего сценария")
    parser.add_argument("--frames", type=int, default=420, help="кадров на комнату в fuzz")
    parser.add_argument("--passes", type=int, default=2, help="заходов в soak")
    parser.add_argument("--code", default="B", help="данж для trace")
    parser.add_argument("--room", type=int, default=0, help="комната для trace")
    parser.add_argument("--trace-frames", type=int, default=1200)
    parser.add_argument("--codes", default="", help="данжи для play, например B,A")
    parser.add_argument("--repeat", type=int, default=1, help="повторов play на один данж")
    parser.add_argument("--report", default="REPORT.md")
    parser.add_argument("--html", default="report.html")
    args = parser.parse_args()

    modes = [m.strip() for m in args.modes.split(",") if m.strip()]
    for mode in modes:
        if mode not in ALL_MODES:
            raise SystemExit(f"неизвестный сценарий: {mode}")

    if args.matrix:
        viewports = MATRIX
    else:
        width, height = (int(v) for v in args.size.lower().split("x"))
        viewports = ((args.tag, width, height),)

    extra = {
        "frames": args.frames,
        "passes": args.passes,
        "code": args.code,
        "room": args.room,
        "traceFrames": args.trace_frames,
        "codes": args.codes,
        "repeat": args.repeat,
    }
    started = datetime.datetime.now(datetime.timezone.utc)
    jobs = []
    port = 8200
    for mode in modes:
        for tag, width, height in viewports:
            jobs.append((mode, tag, width, height, free_port(port)))
            port += 1

    print(f"сценариев к запуску: {len(jobs)}")
    runs: list[dict] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.jobs)) as pool:
        futures = {
            pool.submit(run_one, mode, tag, width, height, port, args.timeout, extra): (mode, tag)
            for mode, tag, width, height, port in jobs
        }
        for future in concurrent.futures.as_completed(futures):
            mode, tag = futures[future]
            try:
                run = future.result()
            except Exception as err:  # noqa: BLE001 — падение прогона не должно ронять отчёт
                run = {"mode": mode, "tag": tag, "ok": False, "errors": [str(err)], "dungeons": []}
            # запуск браузера в контейнере иногда срывается — повторяем упавший сценарий
            for attempt in range(args.retries):
                if run.get("ok") or run.get("dungeons") and not run.get("errors"):
                    break
                port = free_port(8300 + attempt * 50)
                print(f"  повтор {mode}/{tag} ({attempt + 1}/{args.retries})", flush=True)
                retry = run_one(mode, tag, *next((w, h) for t, w, h in viewports if t == tag), port, args.timeout, extra)
                retry.setdefault("mode", mode)
                retry.setdefault("tag", tag)
                if retry.get("ok") or (retry.get("dungeons") and not retry.get("errors")):
                    run = retry
                    break
            run.setdefault("mode", mode)
            run.setdefault("tag", tag)
            runs.append(run)
            checks = run.get("checks") or {}
            print(
                f"  {mode}/{tag}: {'ok' if run.get('ok') else 'проблемы'}"
                f" · нарушений {checks.get('total', 0)}"
                f" · ошибок JS {len(run.get('errors') or [])}"
                f" · провалов {len(run.get('failures') or [])}",
                flush=True,
            )

    runs.sort(key=lambda r: (ALL_MODES.index(r["mode"]) if r["mode"] in ALL_MODES else 99, r["tag"]))
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / "summary.json").write_text(
        json.dumps({"startedAt": started.isoformat(), "runs": runs}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (TOOL / args.report).write_text(build_report(runs, started), encoding="utf-8")
    (TOOL / args.html).write_text(build_html(runs, started), encoding="utf-8")
    print(f"\nотчёт: {(TOOL / args.report).relative_to(ROOT)}")
    print(f"html:   {(TOOL / args.html).relative_to(ROOT)}")

    bad = [r for r in runs if not r.get("ok")]
    sys.exit(0 if not bad else 1)


if __name__ == "__main__":
    main()
