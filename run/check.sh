#!/usr/bin/env bash
# Короткая проверка состояния: кто жив, сколько ошибок в хвосте лога.
cd "$(dirname "$0")/.." || exit 0

pid() { pgrep -f "$1" | head -1; }

bot=$(pid "[b]ot.py")
api=$(pid "[u]vicorn api.app")
sup=$(pid "[r]un/supervise.sh")
wd=$(pid "[r]un/watchdog.sh")
errs=$(tail -n 300 run/logs/bot.log 2>/dev/null | grep -c "Traceback\|ИИ ответил")

echo "$(date -Is) bot=${bot:-НЕТ} api=${api:-НЕТ} supervise=${sup:-НЕТ} watchdog=${wd:-НЕТ} ошибок_в_хвосте=${errs}"

[ -n "$bot" ] && [ -n "$api" ] && [ -n "$sup" ] && [ -n "$wd" ]
