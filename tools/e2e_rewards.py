#!/usr/bin/env python3
"""Сквозная проверка наград данжа на живом API.

    python3 tools/e2e_rewards.py

Гоняет цепочку лобби → вход → итог и сверяет ответ API с базой: монеты, опыт,
лут в артефактах, повторный итог, просроченное окно, штраф хардкора, лимит
жизней. Коды ответов берутся с реального сервера, initData подписывается
токеном бота. Возвращает код 1, если хоть одна проверка провалилась.
"""
import asyncio
import hashlib
import hmac
import json
import os
import pathlib
import secrets
import sqlite3
import sys
import time
import urllib.parse
import aiohttp
from dotenv import load_dotenv

ROOT = pathlib.Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")
sys.path.insert(0, str(ROOT))
BASE = "http://127.0.0.1:12000"
DB = str(ROOT / "fem_bot.db")
TOKEN = os.environ["BOT_TOKEN"]
from dungeon.service import create_lobby, AlreadyJoined, join_lobby

results = []

def check(name, ok, detail=""):
    results.append((name, ok, detail))
    print(("  ok   " if ok else "  БАГ  ") + name + (f" — {detail}" if detail else ""))

def init_data(uid, username):
    fields = {
        "query_id": "AAF" + secrets.token_hex(4),
        "user": json.dumps({"id": uid, "first_name": username, "username": username}, separators=(",", ":")),
        "auth_date": str(int(time.time())),
    }
    dcs = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    secret = hmac.new(b"WebAppData", TOKEN.encode(), hashlib.sha256).digest()
    fields["hash"] = hmac.new(secret, dcs.encode(), hashlib.sha256).hexdigest()
    return urllib.parse.urlencode(fields)

def db_row(sql, params=()):
    con = sqlite3.connect(DB); con.row_factory = sqlite3.Row
    try:
        return con.execute(sql, params).fetchone()
    finally:
        con.close()

def db_all(sql, params=()):
    con = sqlite3.connect(DB); con.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in con.execute(sql, params)]
    finally:
        con.close()

async def state(s, did, uid, name):
    async with s.get(f"{BASE}/api/dungeon/state?dungeon_id={did}",
                     headers={"X-Telegram-Init-Data": init_data(uid, name)}) as r:
        return r.status, await r.json()

async def finish(s, did, uid, name, *, success=True, deaths=0, rooms=5, secs=60):
    body = {"dungeon_id": did, "success": success, "deaths": deaths, "damage_dealt": 500,
            "damage_taken": 100, "time_seconds": secs, "rooms_cleared": rooms, "hero_class": "knight"}
    async with s.post(f"{BASE}/api/dungeon/finish", json=body,
                      headers={"X-Telegram-Init-Data": init_data(uid, name)}) as r:
        return r.status, await r.json()

async def new_run(difficulty, uid, name, *, live=True, joined=True, expired_ago=60):
    started = time.time()
    run = await create_lobby(difficulty=difficulty, chat_id=-100999, creator_id=uid)
    did = run["dungeon_id"] if isinstance(run, dict) else run
    if joined:
        try:
            await join_lobby(did, uid)
        except AlreadyJoined:
            pass
    if not live:
        con = sqlite3.connect(DB)
        con.execute("UPDATE dungeon_runs SET expires_at = ? WHERE dungeon_id = ?", (started - expired_ago, did))
        con.commit(); con.close()
    return did

async def open_run(s, difficulty, uid, name, **kw):
    did = await new_run(difficulty, uid, name, **kw)
    st, body = await state(s, did, uid, name)
    return did, st, body

async def main():
    async with aiohttp.ClientSession() as s:
        print("1. Успех в C: монеты, опыт, лут, артефакты")
        uid, name = 999000201, "e2e_c"
        did, st, _ = await open_run(s, "C", uid, name)
        before = db_row("SELECT femcoins, experience, level FROM users WHERE user_id=?", (uid,))
        arts_before = db_all("SELECT artifact_type, subtype, amount FROM artifacts WHERE user_id=?", (uid,))
        st, res = await finish(s, did, uid, name)
        after = db_row("SELECT femcoins, experience, level FROM users WHERE user_id=?", (uid,))
        arts_after = db_all("SELECT artifact_type, subtype, amount FROM artifacts WHERE user_id=?", (uid,))
        check("finish → 200", st == 200, f"статус {st}")
        gained = after["femcoins"] - before["femcoins"]
        check("монеты начислены", gained >= res["coins_awarded"],
              f"+{gained} при заявленных {res['coins_awarded']} и уровне {before['level']}→{after['level']}")
        xp_gain = after["experience"] - before["experience"]
        check("опыт начислен", xp_gain > 0 or after["level"] > before["level"],
              f"опыт +{xp_gain}, уровень {before['level']}→{after['level']}")
        check("лут в ответе", len(res["loot"]) >= 1, str(res["loot"]))
        check("лут попал в артефакты", arts_after != arts_before,
              f"до {arts_before}, после {arts_after}")
        row = db_row("SELECT success, loot_json FROM dungeon_run_results WHERE dungeon_id=?", (did,))
        check("результат записан в БД", row is not None and row["success"] == 1, str(dict(row) if row else None))

        print("2. Повторный finish того же забега")
        st2, res2 = await finish(s, did, uid, name)
        check("повтор отклонён", st2 in (400, 409), f"статус {st2}, {res2.get('detail')}")

        print("3a. Окно истекло только что — игрок добивал босса")
        did, _, _ = await open_run(s, "C", uid, name, live=False, expired_ago=30)
        st, res = await finish(s, did, uid, name)
        check("в запасе 10 минут итог принимается", st == 200, f"статус {st}")

        print("3b. Забег протух два часа назад")
        did, _, _ = await open_run(s, "C", uid, name, live=False, expired_ago=2 * 3600)
        before = db_row("SELECT femcoins FROM users WHERE user_id=?", (uid,))
        st, res = await finish(s, did, uid, name)
        after = db_row("SELECT femcoins FROM users WHERE user_id=?", (uid,))
        check("протухший забег не платит", st == 410,
              f"статус {st}, монеты +{after['femcoins'] - before['femcoins']}")

        print("4. Поражение в C без штрафа")
        did, _, _ = await open_run(s, "C", uid, name)
        before = db_row("SELECT femcoins FROM users WHERE user_id=?", (uid,))
        st, res = await finish(s, did, uid, name, success=False, deaths=1)
        after = db_row("SELECT femcoins FROM users WHERE user_id=?", (uid,))
        check("поражение без штрафа", res["coins_lost"] == 0 and after["femcoins"] == before["femcoins"],
              f"штраф {res['coins_lost']}, монеты {before['femcoins']}→{after['femcoins']}")

        print("5. Хардкор A: поражение списывает штраф")
        did, _, _ = await open_run(s, "A", uid, name)
        con = sqlite3.connect(DB); con.execute("UPDATE users SET femcoins=1000 WHERE user_id=?", (uid,)); con.commit(); con.close()
        st, res = await finish(s, did, uid, name, success=False, deaths=1)
        after = db_row("SELECT femcoins FROM users WHERE user_id=?", (uid,))
        check("штраф A списан", res["coins_lost"] > 0 and after["femcoins"] == 1000 - res["coins_lost"],
              f"штраф {res['coins_lost']} ({res['penalty']}%), осталось {after['femcoins']}")

        print("6. deaths >= lives: успех превращается в поражение")
        did, _, _ = await open_run(s, "C", uid, name)
        st, res = await finish(s, did, uid, name, success=True, deaths=5)
        check("превращено в поражение", res["success"] is False, f"success={res['success']}")

        print("7. Прогресс опыта: level up")
        con = sqlite3.connect(DB)
        con.execute("UPDATE users SET level=1, experience=0 WHERE user_id=?", (uid,)); con.commit(); con.close()
        did, _, _ = await open_run(s, "A", uid, name)
        st, res = await finish(s, did, uid, name, success=True, secs=40)
        after = db_row("SELECT level, experience FROM users WHERE user_id=?", (uid,))
        check("опыт A начислен", after["experience"] > 0 or after["level"] > 1,
              f"уровень {after['level']}, опыт {after['experience']}, +{res['experience_awarded']}")

        print("8. Лут соответствует сложности")
        from dungeon.rewards import LOOT_TABLE
        labels_a = {i.label for i in LOOT_TABLE["A"]}
        bad = [l for l in res["loot"] if l not in labels_a]
        check("лут из таблицы A", not bad, f"чужеродные: {bad}")

    bad = [r for r in results if not r[1]]
    print(f"\nитого проверок {len(results)}, провалов {len(bad)}")
    for name, _, detail in bad:
        print("  ✗", name, "—", detail)
    sys.exit(1 if bad else 0)

asyncio.run(main())
