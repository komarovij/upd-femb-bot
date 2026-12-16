#!/usr/bin/env bash
# Сторож: раз в минуту проверяет, что супервизор жив, и поднимает его.
# Переживает падения процессов, но не перезапуск контейнера.
set -u
cd "$(dirname "$0")/.."

LOGS="run/logs"
mkdir -p "$LOGS"
PORT="${PORT:-12000}"

log() { echo "[$(date -Is)] $*" >> "$LOGS/watchdog.log"; }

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

  sleep 60
done
