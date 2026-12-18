#!/usr/bin/env bash
# Сторож: раз в минуту проверяет, что супервизор жив, и поднимает его.
# Ещё следит за «залипшим» ботом: процесс есть, а в лог давно ничего не пишется.
# Переживает падения процессов, но не перезапуск контейнера.
set -u
cd "$(dirname "$0")/.."

LOGS="run/logs"
mkdir -p "$LOGS"
PORT="${PORT:-12000}"
STUCK_SECONDS="${STUCK_SECONDS:-1500}"

log() { echo "[$(date -Is)] $*" >> "$LOGS/watchdog.log"; }

# Один сторож на хост: второй экземпляр только мешает и плодит лишние рестарты.
# Проверяем pid-файл, а не flock: файловую блокировку наследуют дети (sleep,
# супервизор) и держат её уже после смерти сторожа.
pidfile="$LOGS/watchdog.pid"
if [ -f "$pidfile" ]; then
  old="$(cat "$pidfile" 2>/dev/null || true)"
  if [ -n "$old" ] && [ -d "/proc/$old" ] \
    && tr '\0' ' ' < "/proc/$old/cmdline" 2>/dev/null | grep -q "watchdog.sh"; then
    exit 0
  fi
fi
echo $$ > "$pidfile"
trap 'rm -f "$pidfile"' EXIT

while true; do
  if [ -f run/DISABLED ]; then
    sleep 60
    continue
  fi

  if ! pgrep -f "[r]un/supervise.sh" >/dev/null 2>&1; then
    log "супервизор мёртв, поднимаю"
    rm -f "$LOGS/supervisor.pid"
    setsid nohup env SERVICES="api bot" PORT="$PORT" ./run/supervise.sh \
      >/dev/null 2>&1 </dev/null &
    sleep 5
  fi

  if ! pgrep -f "[r]un/keepalive.sh" >/dev/null 2>&1; then
    log "вечный цикл мёртв, поднимаю"
    setsid nohup ./run/keepalive.sh >/dev/null 2>&1 </dev/null &
    sleep 2
  fi

  bot=$(pgrep -f "[b]ot.py" | head -1)
  if [ -n "$bot" ] && [ -f "$LOGS/bot.log" ]; then
    age=$(( $(date +%s) - $(stat -c %Y "$LOGS/bot.log") ))
    if [ "$age" -gt "$STUCK_SECONDS" ]; then
      log "бот молчит ${age}s, перезапускаю (pid $bot)"
      kill "$bot" 2>/dev/null
    fi
  fi

  sleep 60
done
