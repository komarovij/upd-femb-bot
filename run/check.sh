#!/usr/bin/env bash
# Короткая проверка состояния и самолечение: если кто-то из процессов пропал,
# поднимаем его здесь же. Контейнер может перезапуститься в любой момент и убить
# всё сразу, поэтому проверка должна и лечить, а не только смотреть.
cd "$(dirname "$0")/.." || exit 0

pid() { pgrep -f "$1" | head -1; }

snapshot() {
  bot=$(pid "[b]ot.py")
  api=$(pid "[u]vicorn api.app")
  sup=$(pid "[r]un/supervise.sh")
  wd=$(pid "[r]un/watchdog.sh")
  ka=$(pid "[r]un/keepalive.sh")
}

snapshot
if [ -z "$sup" ] || [ -z "$bot" ] || [ -z "$api" ] || [ -z "$wd" ] || [ -z "$ka" ]; then
  bash run/ensure.sh
  if [ -z "$wd" ]; then
    setsid nohup ./run/watchdog.sh >/dev/null 2>&1 </dev/null &
  fi
  sleep 15
  snapshot
fi

errs=$(tail -n 300 run/logs/bot.log 2>/dev/null | grep -c "Traceback\|ИИ ответил")

echo "$(date -Is) bot=${bot:-НЕТ} api=${api:-НЕТ} supervise=${sup:-НЕТ} watchdog=${wd:-НЕТ} keepalive=${ka:-НЕТ} ошибок_в_хвосте=${errs}"

[ -n "$bot" ] && [ -n "$api" ] && [ -n "$sup" ] && [ -n "$wd" ] && [ -n "$ka" ]
