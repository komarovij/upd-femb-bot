#!/usr/bin/env bash
# Полный перезапуск всей связки: гасит бота, API, супервизор, сторожа и вечный
# цикл, затем поднимает всё заново с чистого листа.
# Запускать только отвязанным (setsid), иначе умрёт вместе с тем, кто позвал.
set -u
cd "$(dirname "$0")/.." || exit 0

LOGS="run/logs"
mkdir -p "$LOGS"

log() { echo "[$(date -Is)] $*" >> "$LOGS/full_restart.log"; }

PATTERNS="[b]ot\.py|[u]vicorn api\.app|[r]un/supervise\.sh|[r]un/watchdog\.sh|[r]un/keepalive\.sh"

log "полный перезапуск начат"
rm -f run/DISABLED run/BOT_OFF

# Даём пульту отдать ответ, прежде чем убивать API, который его обслуживает.
sleep 1

pkill -TERM -f "[b]ot\.py" 2>/dev/null
pkill -TERM -f "[u]vicorn api\.app" 2>/dev/null
pkill -TERM -f "[r]un/supervise\.sh" 2>/dev/null
pkill -TERM -f "[r]un/watchdog\.sh" 2>/dev/null
pkill -TERM -f "[r]un/keepalive\.sh" 2>/dev/null

for _ in $(seq 1 12); do
  pgrep -f "$PATTERNS" >/dev/null 2>&1 || break
  sleep 1
done

pkill -KILL -f "[b]ot\.py" 2>/dev/null
pkill -KILL -f "[u]vicorn api\.app" 2>/dev/null
pkill -KILL -f "[r]un/supervise\.sh" 2>/dev/null
pkill -KILL -f "[r]un/watchdog\.sh" 2>/dev/null
pkill -KILL -f "[r]un/keepalive\.sh" 2>/dev/null
sleep 1

rm -f run/logs/supervisor.pid run/logs/keepalive.pid

# ensure.sh поднимает вечный цикл и супервизор, а те — бота и API.
bash run/ensure.sh
sleep 2
setsid nohup ./run/watchdog.sh >/dev/null 2>&1 </dev/null &

log "полный перезапуск закончен"
