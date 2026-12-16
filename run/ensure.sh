#!/usr/bin/env bash
# Запускает супервизор, если он не работает. Вызывается из ~/.bashrc,
# поэтому переживает перезапуск контейнера: любой заход в шелл поднимает бота.
cd "$(dirname "$0")/.." || exit 0

# Флаг: сервисы выключены вручную, не поднимать.
[ -f run/DISABLED ] && exit 0
pidfile="run/logs/supervisor.pid"
if [ -f "$pidfile" ]; then
  pid="$(cat "$pidfile" 2>/dev/null || true)"
  # PID из файла мог достаться чужому или зомби-процессу — проверяем cmdline.
  if [ -n "$pid" ] && tr '\0' ' ' < "/proc/$pid/cmdline" 2>/dev/null | grep -q "supervise.sh"; then
    exit 0
  fi
  rm -f "$pidfile"
fi
if pgrep -f "[r]un/supervise.sh" >/dev/null 2>&1; then
  exit 0
fi
SERVICES="${SERVICES:-api bot}" PORT="${PORT:-12000}" \
  setsid ./run/supervise.sh > /dev/null 2>&1 < /dev/null &
exit 0
