#!/usr/bin/env python3
"""Заглушка Telegram + песочница автотестов данжей.

Мини-приложение требует валидный X-Telegram-Init-Data, поэтому тесты ходят
сюда: сервер подделывает Telegram.WebApp, отдаёт мок /api/dungeon/state и
принимает отчёты сценариев на /result.

    python3 tools/selftest/server.py --port 8100
    # http://127.0.0.1:8100/selftest?mode=play&dungeon_id=0123456789abcdef
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import pathlib
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = pathlib.Path(__file__).resolve().parents[2]
WEBAPP = ROOT / "webapp"
TOOL = ROOT / "tools" / "selftest"
RESULTS = TOOL / "results"
SHOTS = TOOL / "shots"

SCRIPTS = ("harness.js", "checks.js", "bot.js", "scenarios.js")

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
  color:#9b8cff;font:12px monospace;padding:6px 10px;border:1px solid #232a44;max-width:70vw}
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


def page(with_harness: bool) -> str:
    html = (WEBAPP / "index.html").read_text(encoding="utf-8")
    html = html.replace(
        '<script src="https://telegram.org/js/telegram-web-app.js"></script>',
        TELEGRAM_STUB,
    )
    if not with_harness:
        return html
    scripts = "".join(f'<script src="/selftest/{name}"></script>' for name in SCRIPTS)
    inject = SIZE_OVERRIDE + SELFTEST_HEAD + '<div id="selftest-log">загрузка…</div>' + scripts
    return html.replace("</head>", inject + "</head>")


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):  # тише в консоли прогона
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
        if path.startswith("/selftest/") and path.endswith(".js"):
            name = path.rsplit("/", 1)[-1]
            target = TOOL / name
            if target.exists():
                self._send(target.read_bytes(), CONTENT_TYPES[".js"])
            else:
                self._send("not found", code=404)
            return
        if path == "/api/dungeon/state":
            query = urllib.parse.parse_qs(parsed.query)
            data = json.loads(json.dumps(DUNGEON_STATE))
            data["dungeon"]["code"] = query.get("code", ["C"])[0]
            data["player"]["blades"] = int(
                query.get("blades", [os.environ.get("SELFTEST_BLADES", "0")])[0]
            )
            self._send(json.dumps(data), "application/json")
            return
        # статика мини-аппа: /js/…, /static/…, /assets/… и что угодно из webapp
        rel = path[len("/static/"):] if path.startswith("/static/") else path.lstrip("/")
        target = (WEBAPP / rel).resolve()
        if target.is_file() and WEBAPP.resolve() in target.parents:
            self._send(target.read_bytes(), CONTENT_TYPES.get(target.suffix, "application/octet-stream"))
            return
        self._send("not found", code=404)

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        length = int(self.headers.get("Content-Length", "0"))
        payload = self.rfile.read(length) if length else b"{}"

        if parsed.path == "/result":
            report = json.loads(payload or b"{}")
            RESULTS.mkdir(parents=True, exist_ok=True)
            name = f"{report.get('mode', 'run')}-{report.get('tag', 'default')}.json"
            text = json.dumps(report, ensure_ascii=False, indent=2)
            (RESULTS / name).write_text(text, encoding="utf-8")
            (RESULTS / "latest.json").write_text(text, encoding="utf-8")
            print(
                f"отчёт {name}: {'ok' if report.get('ok') else 'проблемы'}, "
                f"ошибок {len(report.get('errors', []))}",
                flush=True,
            )
            self._send("ok")
            return

        if parsed.path == "/shot":
            query = urllib.parse.parse_qs(parsed.query)
            name = query.get("name", ["shot"])[0]
            tag = query.get("tag", ["default"])[0]
            raw = payload.decode()
            if raw.startswith("data:image/png;base64,"):
                raw = raw.split(",", 1)[1]
            target = SHOTS / tag
            target.mkdir(parents=True, exist_ok=True)
            (target / f"{name}.png").write_bytes(base64.b64decode(raw))
            self._send("ok")
            return

        # завершение забега и прочие ручки мини-приложения
        self._send(json.dumps({"ok": True, "experience_awarded": 12, "coins_awarded": 30}), "application/json")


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
