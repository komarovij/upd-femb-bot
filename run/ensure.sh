#!/usr/bin/env bash
# Поднимает всё, что должно работать: супервизор сервисов и вечный цикл.
# Вызывается из ~/.bashrc и из run/check.sh, поэтому любой заход в шелл
# после перезапуска контейнера возвращает бота к жизни.
cd "$(dirname "$0")/.." || exit 0

# Флаг: сервисы выключены вручную, не поднимать.
[ -f run/DISABLED ] && exit 0

# Домашняя папка после перезапуска контейнера пустая, а токен для git
# остался только в .env — возвращаем его, иначе push просит пароль.
creds="$HOME/.git-credentials-upd-femb-bot"
if [ ! -f "$creds" ]; then
  token="$(grep -m1 '^GITHUB_TOKEN=' .env 2>/dev/null | cut -d= -f2-)"
  if [ -n "$token" ]; then
    printf 'https://komarovij:%s@github.com\n' "$token" > "$creds"
    chmod 600 "$creds"
    git config --global credential.helper "store --file=$creds"
  fi
fi

# Домашняя папка после перезапуска теряет и имя автора коммитов.
if [ -z "$(git config --global user.email 2>/dev/null)" ]; then
  git config --global user.name openhands
  git config --global user.email openhands@all-hands.dev
fi

# Бесконечный цикл держит песочницу и сам поднимает сервисы.
if ! pgrep -f "[r]un/keepalive.sh" >/dev/null 2>&1; then
  setsid ./run/keepalive.sh > /dev/null 2>&1 < /dev/null &
fi

pidfile="run/logs/supervisor.pid"
if [ -f "$pidfile" ]; then
  pid="$(cat "$pidfile" 2>/dev/null || true)"
  # PID из файла мог достаться чужому или зомби-процессу — проверяем cmdline.
  if [ -n "$pid" ] && [ -r "/proc/$pid/cmdline" ] \
    && tr '\0' ' ' < "/proc/$pid/cmdline" 2>/dev/null | grep -q "supervise.sh"; then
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
