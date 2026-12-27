#!/usr/bin/env bash
# Держит бота и Mini App API живыми и перезапускает их каждый день
# в RESTART_AT_MSK (по Москве, UTC+3). Упавшие процессы поднимает через 5 секунд.
set -u
cd "$(dirname "$0")/.."

LOGS="run/logs"
mkdir -p "$LOGS"
PY="${PY:-.venv/bin/python}"
PORT="${PORT:-8000}"
SERVICES="${SERVICES:-api bot}"
# В режиме вебхука бота держит API-процесс: второй поллер сломал бы доставку.
[ "${BOT_MODE:-polling}" = "webhook" ] && SERVICES="api"
RESTART_AT_MSK="${RESTART_AT_MSK:-00:00}"
LOG_MAX_BYTES=$((5 * 1024 * 1024))

log() { echo "[$(date -Is)] $*" >> "$LOGS/supervisor.log"; }

echo $$ > "$LOGS/supervisor.pid"

rotate() {
  local f="$1"
  if [ -f "$f" ] && [ "$(stat -c%s "$f")" -gt "$LOG_MAX_BYTES" ]; then
    mv -f "$f" "$f.1"
  fi
}

seconds_until_restart() {
  if [ -n "${RESTART_IN_SECONDS:-}" ]; then
    echo "$RESTART_IN_SECONDS"
    return
  fi
  "$PY" - "$RESTART_AT_MSK" <<'PY'
import datetime, sys

hh, mm = (int(part) for part in sys.argv[1].split(":"))
msk = datetime.timezone(datetime.timedelta(hours=3))
now = datetime.datetime.now(msk)
target = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
if target <= now:
    target += datetime.timedelta(days=1)
print(int((target - now).total_seconds()))
PY
}

BOT_PID=""
API_PID=""

start_bot() {
  # Второй экземпляр ломает long-polling: Telegram отвечает Conflict.
  pkill -f "[b]ot.py" 2>/dev/null
  sleep 1
  rotate "$LOGS/bot.log"
  log "start bot"
  "$PY" bot.py >> "$LOGS/bot.log" 2>&1 &
  BOT_PID=$!
}

start_api() {
  rotate "$LOGS/api.log"
  log "start api"
  "$PY" -m uvicorn api.app:app --host 0.0.0.0 --port "$PORT" --proxy-headers >> "$LOGS/api.log" 2>&1 &
  API_PID=$!
}

stop_all() {
  local pid
  for pid in $BOT_PID $API_PID; do
    [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null && kill -INT "$pid" 2>/dev/null
  done
  for _ in 1 2 3 4 5 6; do
    local alive=0
    for pid in $BOT_PID $API_PID; do
      [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null && alive=1
    done
    [ "$alive" -eq 0 ] && break
    sleep 1
  done
  for pid in $BOT_PID $API_PID; do
    [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null && kill -KILL "$pid" 2>/dev/null
  done
  wait 2>/dev/null
  BOT_PID=""
  API_PID=""
}

# Дочерние логи пишутся в файлы; на PaaS (Render) файлы никто не читает,
# поэтому дублируем их в stdout — иначе в панели видно только «service is live».
stream_logs() {
  local name
  for name in $SERVICES; do
    ( tail -n 0 -F "$LOGS/$name.log" 2>/dev/null | sed -u "s/^/[$name] /" ) &
  done
}

start_all() {
  case " $SERVICES " in *" bot "*) start_bot ;; esac
  case " $SERVICES " in *" api "*) start_api ;; esac
}

start_all
stream_logs
deadline=$(( $(date +%s) + $(seconds_until_restart) ))
log "supervisor up, next restart at $RESTART_AT_MSK MSK (in $(( deadline - $(date +%s) ))s)"

while :; do
  now=$(date +%s)
  if [ "$now" -ge "$deadline" ]; then
    log "nightly restart: stopping services"
    stop_all
    sleep 2
    start_all
    deadline=$(( $(date +%s) + $(seconds_until_restart) ))
    log "nightly restart done, next restart in $(( deadline - $(date +%s) ))s"
    continue
  fi

  case " $SERVICES " in
    *" bot "*)
      # run/BOT_OFF — бота выключили с пульта: не поднимаем его обратно.
      if [ -f run/BOT_OFF ]; then
        :
      elif [ -z "$BOT_PID" ] || ! kill -0 "$BOT_PID" 2>/dev/null; then
        log "bot not running, restarting"
        sleep 5
        start_bot
      fi
      ;;
  esac
  case " $SERVICES " in
    *" api "*)
      if [ -z "$API_PID" ] || ! kill -0 "$API_PID" 2>/dev/null; then
        # Порт мог занять процесс, запущенный не нами: подхватываем, а не
        # плодим близнецов, которые падают на «address already in use».
        existing=$(pgrep -f "[u]vicorn api\.app" | head -1)
        if [ -n "$existing" ]; then
          API_PID="$existing"
          log "api уже работает (pid $API_PID), подхватил"
        else
          log "api not running, restarting"
          sleep 5
          start_api
        fi
      fi
      ;;
  esac
  sleep 10
done
