"""Внешний сторож бота: раз в 10 минут проверяет /health и будит песочницу, если бот лёг.

Живёт в сервисе автоматизаций OpenHands, а не в песочнице бота, поэтому
переживает её пересоздание. LLM не используется: проверка и вызов API — чистый код.
"""
import json
import os
import sys
import urllib.error
import urllib.request

HEALTH_URL = os.getenv(
    "BOT_HEALTH_URL",
    "https://work-1-ibllcyrulegzsivq.prod-runtime.all-hands.dev/health",
)
API_BASE = os.getenv("OPENHANDS_API_URL", "https://app.all-hands.dev").rstrip("/")
REPO = os.getenv("BOT_REPO", "komarovij/upd-femb-bot")
BRANCH = os.getenv("BOT_BRANCH", "graphite-panel")

REVIVE_PROMPT = (
    "Ты будильник для бота femboy-bot. Песочница только что проснулась.\n\n"
    "Сделай ровно это и ничего больше:\n"
    "1. cd /workspace/project\n"
    "2. bash run/boot.sh\n"
    "3. подожди 40 секунд и проверь: curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:12000/health\n"
    "4. если не 200 — bash run/full_restart.sh, подожди 40 секунд, проверь снова\n"
    "5. ответь одной строкой: 'поднял' или 'не смог: <причина>'\n\n"
    "Ничего не рефактори, не коммить, не открывай PR. Только подними сервисы."
)


def get_secret(name: str) -> str:
    """Берём секрет из настроек песочницы: локальный агент-сервер или облако."""
    url = os.environ.get("AGENT_SERVER_URL", "").rstrip("/")
    key = os.environ.get("SESSION_API_KEY") or os.environ.get("OH_SESSION_API_KEYS_0", "")
    if url:
        url = f"{url}/api/settings/secrets/{name}"
    else:
        api = os.environ.get("OPENHANDS_CLOUD_API_URL", API_BASE).rstrip("/")
        url = f"{api}/api/v1/sandboxes/{os.environ['SANDBOX_ID']}/settings/secrets/{name}"
    request = urllib.request.Request(url, headers={"X-Session-API-Key": key})
    with urllib.request.urlopen(request, timeout=20) as response:
        return response.read().decode().strip()


def fire_callback(status="COMPLETED", error=None, conversation_id=None):
    """Сообщаем сервису автоматизаций, чем кончился запуск."""
    url = os.environ.get("AUTOMATION_CALLBACK_URL", "")
    if not url:
        return
    body = {"status": status, "run_id": os.environ.get("AUTOMATION_RUN_ID", "")}
    if error:
        body["error"] = error
    if conversation_id:
        body["conversation_id"] = conversation_id
    request = urllib.request.Request(
        url,
        data=json.dumps(body).encode(),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {os.environ.get('AUTOMATION_CALLBACK_API_KEY', '')}",
        },
    )
    try:
        urllib.request.urlopen(request, timeout=20)
    except Exception as exc:
        print(f"callback error: {exc}")


def health_code() -> str:
    request = urllib.request.Request(
        HEALTH_URL, headers={"User-Agent": "helix-watchdog/1.0", "X-Helix-Chain": "1"}
    )
    try:
        with urllib.request.urlopen(request, timeout=25) as response:
            return str(response.status)
    except urllib.error.HTTPError as exc:
        return str(exc.code)
    except Exception as exc:
        return f"err:{type(exc).__name__}"


def wake_bot() -> str:
    try:
        api_key = get_secret("OPENHANDS_API_KEY")
    except Exception:
        api_key = os.getenv("OPENHANDS_API_KEY", "")
    if not api_key:
        return "нет ключа OPENHANDS_API_KEY — будить нечем"

    payload = {
        "initial_message": {"content": [{"type": "text", "text": REVIVE_PROMPT}]},
        "selected_repository": REPO,
        "selected_branch": BRANCH,
        "title": "будильник: поднять бота",
    }
    request = urllib.request.Request(
        f"{API_BASE}/api/v1/app-conversations",
        data=json.dumps(payload).encode(),
        method="POST",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            data = json.loads(response.read().decode() or "{}")
    except urllib.error.HTTPError as exc:
        return f"HTTP {exc.code}: {exc.read().decode()[:200]}"
    except Exception as exc:
        return f"ошибка: {type(exc).__name__}"
    return f"разбудил: {data.get('id') or data.get('app_conversation_id') or '?'}"


def main() -> int:
    code = health_code()
    print(f"{HEALTH_URL} -> {code}")
    if code == "200":
        fire_callback("COMPLETED")
        return 0
    result = wake_bot()
    print(result)
    fire_callback("COMPLETED" if "разбудил" in result else "FAILED", None if "разбудил" in result else result)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        fire_callback("FAILED", str(exc))
        sys.exit(1)
