#!/usr/bin/env bash
# Установка бота на чистый сервер одной командой (Ubuntu 22.04/24.04, Debian 12).
# Запуск из корня репозитория: sudo bash deploy/install.sh [папка]
set -euo pipefail

DEST="${1:-/opt/femboy_bot}"
SRC="$(cd "$(dirname "$0")/.." && pwd)"
LOGDIR=/var/log/femboy

echo "==> пакеты"
apt-get update -qq
apt-get install -y -qq python3 python3-venv python3-pip rsync curl

echo "==> пользователь femboy"
id -u femboy >/dev/null 2>&1 || useradd --system --create-home --shell /usr/sbin/nologin femboy

echo "==> код в $DEST"
mkdir -p "$DEST" "$LOGDIR"
if [ "$SRC" != "$(readlink -f "$DEST")" ]; then
  rsync -a --exclude .git --exclude .venv --exclude __pycache__ --exclude run/logs "$SRC"/ "$DEST"/
fi

echo "==> окружение"
[ -d "$DEST/.venv" ] || python3 -m venv "$DEST/.venv"
"$DEST/.venv/bin/pip" install -q --upgrade pip
"$DEST/.venv/bin/pip" install -q -r "$DEST/requirements.txt"

if [ ! -f "$DEST/.env" ]; then
  cp "$DEST/.env.example" "$DEST/.env"
  chmod 600 "$DEST/.env"
  echo "!! Впиши токены в $DEST/.env и запусти скрипт снова"
fi

chown -R femboy:femboy "$DEST" "$LOGDIR"

echo "==> systemd"
install -m 644 "$DEST/deploy/femboy-bot.service" /etc/systemd/system/femboy-bot.service
install -m 644 "$DEST/deploy/femboy-api.service" /etc/systemd/system/femboy-api.service
systemctl daemon-reload
systemctl enable --now femboy-bot.service femboy-api.service

sleep 5
systemctl --no-pager --lines=6 status femboy-bot.service || true
systemctl --no-pager --lines=6 status femboy-api.service || true

cat <<'EOF'

Готово. Дальше:
  1) HTTPS: sudo cp deploy/nginx.conf /etc/nginx/sites-available/<домен> и certbot,
     либо бесплатный туннель: cloudflared tunnel --url http://127.0.0.1:8000
  2) адрес из шага 1 вписать в .env как WEBAPP_URL и в @BotFather,
  3) логи: journalctl -u femboy-bot -f
  4) панель: https://<домен>/control
EOF
