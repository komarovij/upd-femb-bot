#!/usr/bin/env bash
# Поднимает всё, что должно работать: супервизор сервисов и вечный цикл.
# Вызывается из ~/.bashrc и из run/check.sh, поэтому любой заход в шелл
# после перезапуска контейнера возвращает бота к жизни.
cd "$(dirname "$0")/.." || exit 0

# Флаг: сервисы выключены вручную, не поднимать.
[ -f run/DISABLED ] && exit 0

# Бесконечный цикл держит песочницу и сам поднимает сервисы.
if ! pgrep -f "[r]un/keepalive.sh" >/dev/null 2>&1; then
  setsid ./run/keepalive.sh > /dev/null 2>&1 < /dev/null &
fi

# Цепь дозора: проверяет бота каждые пять минут, поднимает его и будит субагента.
if ! pgrep -f "[r]un/chain.sh" >/dev/null 2>&1; then
  setsid ./run/chain.sh > /dev/null 2>&1 < /dev/null &
fi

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
