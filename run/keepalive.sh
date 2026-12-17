#!/usr/bin/env bash
# Бесконечный цикл: держит бота, Mini App API и песочницу живыми.
# Раз в минуту проверяет процессы и дёргает API, чтобы контейнер не считался
# простаивающим. Сам не выходит никогда, при падении его поднимает supervise
# или следующий заход в шелл через run/ensure.sh.
set -u
cd "$(dirname "$0")/.." || exit 0

LOGS="run/logs"
mkdir -p "$LOGS"
INTERVAL="${INTERVAL:-60}"
API_URL="${API_URL:-http://127.0.0.1:12000/}"
PUBLIC_URL="${PUBLIC_URL:-https://work-1-ibllcyrulegzsivq.prod-runtime.all-hands.dev/}"
PUBLIC_EVERY="${PUBLIC_EVERY:-5}"

log() { echo "[$(date -Is)] $*" >> "$LOGS/keepalive.log"; }

echo $$ > "$LOGS/keepalive.pid"
log "старт, интервал ${INTERVAL}s"

tick=0
fails=0
while true; do
  tick=$((tick + 1))

  bash run/ensure.sh

  if ! pgrep -f "[r]un/watchdog.sh" >/dev/null 2>&1; then
    log "сторож мёртв, поднимаю"
    setsid nohup ./run/watchdog.sh >/dev/null 2>&1 </dev/null &
  fi

  code=$(curl -s -o /dev/null -m 10 -w "%{http_code}" "$API_URL" 2>/dev/null) || code="000"
  if [ "$code" != "200" ]; then
    fails=$((fails + 1))
    log "локальный API ответил ${code} (подряд ${fails})"
    bash run/ensure.sh
    # Супервизор и сторож не помогли три круга подряд — перезапускаем связку целиком.
    if [ "$fails" -ge 3 ]; then
      log "API не поднимается, полный перезапуск связки"
      setsid nohup bash run/full_restart.sh >/dev/null 2>&1 </dev/null &
      fails=0
      sleep 30
      continue
    fi
  else
    fails=0
  fi

  if [ $((tick % PUBLIC_EVERY)) -eq 0 ]; then
    pcode=$(curl -s -o /dev/null -m 15 -w "%{http_code}" "$PUBLIC_URL" 2>/dev/null) || pcode="000"
    [ "$pcode" = "200" ] || log "снаружи ${pcode}"
  fi

  if [ $((tick % 5)) -eq 0 ]; then
    bot=$(pgrep -f "[b]ot.py" | head -1)
    api=$(pgrep -f "[u]vicorn api.app" | head -1)
    log "живут: bot=${bot:-НЕТ} api=${api:-НЕТ}"
  fi

  sleep "$INTERVAL"
done
