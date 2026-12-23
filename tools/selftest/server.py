#!/usr/bin/env python3
"""Заглушка Telegram + песочница для автотеста данжей.

Мини-приложение требует валидный X-Telegram-Init-Data, поэтому тесты ходят
сюда: сервер подделывает Telegram.WebApp, отдаёт мок /api/dungeon/state и
принимает отчёт бота на /result.

    python3 tools/selftest/server.py --port 8100
    # http://127.0.0.1:8100/selftest — бот проходит все данжи и POST-ит отчёт
"""
from __future__ import annotations

import argparse
import base64
import json
import pathlib
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = pathlib.Path(__file__).resolve().parents[2]
WEBAPP = ROOT / "webapp"
RESULTS = ROOT / "tools" / "selftest" / "results"
SHOTS = ROOT / "tools" / "selftest" / "shots"

TELEGRAM_STUB = """<script>
window.Telegram = { WebApp: {
  initData: "dev-stub", initDataUnsafe: {user:{id:1895093527,username:"dev"}},
  ready(){}, expand(){}, close(){}, setHeaderColor(){}, setBackgroundColor(){},
  requestFullscreen(){}, HapticFeedback:{impactOccurred(){},notificationOccurred(){}}
}};
</script>"""

SIZE_OVERRIDE = """<script>
// headless не даёт выставить окно, поэтому подменяем размеры вьюпорта до boot
(() => {
  const q = new URLSearchParams(location.search);
  const w = Number(q.get("w"));
  const h = Number(q.get("h"));
  if (!w || !h) return;
  Object.defineProperty(window, "innerWidth", { get: () => w });
  Object.defineProperty(window, "innerHeight", { get: () => h });
  document.documentElement.style.width = w + "px";
  document.documentElement.style.height = h + "px";
})();
</script>"""

SELFTEST_HEAD = """<style>
#selftest-log{position:fixed;left:8px;bottom:8px;z-index:9999;background:#0b0e18;
  color:#9b8cff;font:12px monospace;padding:6px 10px;border:1px solid #232a44}
</style>"""

DUNGEON_STATE = {
    "dungeon_id": "0123456789abcdef",
    "status": "open",
    "dungeon": {
        "code": "C",
        "title": "Средний данж",
        "difficulty": "Средняя",
        "lives": 5,
        "training": False,
        "respawn_penalty": False,
        "a_penalty": 0,
    },
    "player": {
        "user_id": 1895093527,
        "username": "dev",
        "level": 7,
        "femcoins": 1250,
        "blades": 1,
        "shields": 0,
        "armor": 2,
    },
}

CONTENT_TYPES = {
    ".js": "application/javascript",
    ".css": "text/css",
    ".html": "text/html",
    ".png": "image/png",
    ".woff2": "font/woff2",
    ".webmanifest": "application/manifest+json",
    ".json": "application/json",
}


def page(with_bot: bool) -> str:
    html = (WEBAPP / "index.html").read_text(encoding="utf-8")
    html = html.replace(
        '<script src="https://telegram.org/js/telegram-web-app.js"></script>',
        TELEGRAM_STUB,
    )
    if not with_bot:
        return html
    inject = (
        SIZE_OVERRIDE
        + SELFTEST_HEAD
        + '<div id="selftest-log">загрузка…</div><script src="/selftest/bot.js"></script>'
    )
    return html.replace("</head>", inject + "</head>")


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):  # noqa: D401 - тише в консоли прогона
        pass

    def _send(self, body, ctype="text/plain; charset=utf-8", code=200):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        if path in ("/", "/dungeon"):
            self._send(page(False), "text/html; charset=utf-8")
            return
        if path == "/selftest":
            self._send(page(True), "text/html; charset=utf-8")
            return
        if path == "/selftest/bot.js":
            self._send((ROOT / "tools" / "selftest" / "bot.js").read_bytes(), CONTENT_TYPES[".js"])
            return
        if path == "/api/dungeon/state":
            query = urllib.parse.parse_qs(parsed.query)
            data = json.loads(json.dumps(DUNGEON_STATE))
            data["dungeon"]["code"] = query.get("code", ["C"])[0]
            self._send(json.dumps(data), "application/json")
            return
        if path.startswith("/static/"):
            target = WEBAPP / path[len("/static/"):]
            if not target.exists() or target.is_dir():
                self._send("not found", code=404)
                return
            self._send(target.read_bytes(), CONTENT_TYPES.get(target.suffix, "application/octet-stream"))
            return
        self._send("not found", code=404)

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        length = int(self.headers.get("Content-Length", "0"))
        payload = self.rfile.read(length) if length else b"{}"

        if parsed.path == "/result":
            RESULTS.mkdir(parents=True, exist_ok=True)
            report = json.loads(payload or b"{}")
            (RESULTS / "latest.json").write_text(
                json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            summarise(report)
            self._send("ok")
            return

        if parsed.path == "/shot":
            query = urllib.parse.parse_qs(parsed.query)
            name = query.get("name", ["shot"])[0]
            tag = query.get("tag", ["portrait"])[0]
            raw = payload.decode()
            if raw.startswith("data:image/png;base64,"):
                raw = raw.split(",", 1)[1]
            target = SHOTS / tag
            target.mkdir(parents=True, exist_ok=True)
            (target / f"{name}.png").write_bytes(base64.b64decode(raw))
            self._send("ok")
            return

        # завершение забега и прочие ручки мини-приложения
        self._send(json.dumps({"ok": True}), "application/json")


def summarise(report: dict) -> None:
    print("\nданж  комнаты  итог          смертей  hp   время  кадры")
    for d in report.get("dungeons", []):
        print(
            f"{d['code']:>4}  {d['roomsReached']:>2}/{d['roomsTotal']:<4}  "
            f"{d['outcome']:<13}  {d['deaths']:>7}  {d.get('playerHp', 0):>3}  "
            f"{d['simSeconds']:>5}с  {d['frames']:>6}"
        )
        for r in d["rooms"]:
            boss = " босс" if r["boss"] else ""
            print(
                f"      комната {r['room']}{boss}: {r['outcome']:<10} "
                f"hp {r['hpStart']}→{r['hpEnd']} убито {r['kills']} "
                f"смертей {r['deaths']} кадров {r['frames']}"
                + (f" hp босса {r['bossHp']}" if r["boss"] else "")
            )
    errors = report.get("errors", [])
    print(f"\nошибок JS: {len(errors)}")
    for e in errors[:10]:
        print("  -", e.splitlines()[0])


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8100)
    parser.add_argument("--host", default="127.0.0.1")
    args = parser.parse_args()
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"selftest на http://{args.host}:{args.port}/selftest", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
