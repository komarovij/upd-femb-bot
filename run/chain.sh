#!/usr/bin/env bash
# Цепь дозора: каждые пять минут проверяет бота и поднимает его.
# Живёт, пока жив контейнер. После пересоздания контейнера цепь поднимает
# boot.sh, а если и он не смог — run/revive.py будит субагента в облаке.
set -u
cd "$(dirname "$0")/.." || exit 0

INTERVAL="${CHAIN_INTERVAL:-300}"
mkdir -p run/logs

echo $$ > run/logs/chain.pid
echo "[$(date -Is)] цепь запущена, интервал ${INTERVAL}s" >> run/logs/chain.log

while :; do
  if [ -f run/CHAIN_OFF ]; then
    echo "[$(date -Is)] флаг run/CHAIN_OFF — цепь остановлена" >> run/logs/chain.log
    exit 0
  fi
  .venv/bin/python run/revive.py >> run/logs/chain.log 2>&1 || true
  sleep "$INTERVAL"
done
