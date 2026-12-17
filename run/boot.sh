#!/usr/bin/env bash
# Поднимает связку, если контейнер стартовал и ничего не работает.
# Вызывается из ~/.bashrc, /etc/profile.d и run/check.sh --boot.
set -u

cd "$(dirname "$0")/.." || exit 1

alive() { pgrep -f "$1" >/dev/null 2>&1; }

if alive "[b]ot.py" && alive "[u]vicorn api.app" && alive "[r]un/supervise.sh"; then
  exit 0
fi

echo "[$(date -Is)] boot: поднимаю связку" >> run/logs/boot.log
setsid nohup bash run/full_restart.sh >>run/logs/boot.log 2>&1 </dev/null &
