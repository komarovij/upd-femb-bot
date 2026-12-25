#!/usr/bin/env bash
# Установка бота на чистый VPS (Ubuntu 22.04+/Debian 12+).
#
#   sudo DOMAIN=example.com bash deploy/install.sh
#
# Переменные:
#   DOMAIN   — домен для Mini App и HTTPS (обязательно)
#   EMAIL    — почта для Let's Encrypt (без неё certbot спросит сам)
#   REPO_URL — откуда клонировать (по умолчанию публичный https)
#   DRY_RUN=1 — только напечатать команды, ничего не менять
#
# Повторный запуск безопасен: уже сделанные шаги пропускаются.

set -uo pipefail

DOMAIN="${DOMAIN:-}"
EMAIL="${EMAIL:-}"
REPO_URL="${REPO_URL:-https://github.com/komarovij/upd-femb-bot.git}"
APP_DIR="/opt/femboy_bot"
LOG_DIR="/var/log/femboy"
APP_USER="femboy"
DRY_RUN="${DRY_RUN:-0}"

fail() { echo "ошибка: $*" >&2; exit 1; }
say() { echo "==> $*"; }

run() {
    if [ "$DRY_RUN" = "1" ]; then
        printf '    %s\n' "$*"
        return 0
    fi
    "$@" || fail "команда не выполнилась: $*"
}

as_app() {
    if [ "$DRY_RUN" = "1" ]; then
        printf '    (femboy) %s\n' "$*"
        return 0
    fi
    runuser -u "$APP_USER" -- "$@" || fail "команда не выполнилась от $APP_USER: $*"
}

[ -n "$DOMAIN" ] || fail "укажи домен: sudo DOMAIN=example.com bash deploy/install.sh"
if [ "$DRY_RUN" != "1" ]; then
    [ "$(id -u)" = "0" ] || fail "запускай через sudo"
    command -v systemctl >/dev/null || fail "нужен systemd"
fi

say "пакеты"
run apt-get update -qq
run env DEBIAN_FRONTEND=noninteractive apt-get install -y -qq \
    python3 python3-venv python3-pip git curl nginx certbot python3-certbot-nginx

say "пользователь $APP_USER"
if id "$APP_USER" >/dev/null 2>&1; then
    echo "    уже есть"
else
    run useradd -r -m -d "$APP_DIR" -s /usr/sbin/nologin "$APP_USER"
fi
run mkdir -p "$APP_DIR" "$LOG_DIR"
run chown -R "$APP_USER:$APP_USER" "$APP_DIR" "$LOG_DIR"

say "код"
if [ -d "$APP_DIR/.git" ]; then
    as_app git -C "$APP_DIR" pull --ff-only
else
    rmdir "$APP_DIR" 2>/dev/null || true
    as_app git clone --depth 1 "$REPO_URL" "$APP_DIR"
fi

say "зависимости"
if [ ! -x "$APP_DIR/.venv/bin/python" ]; then
    as_app python3 -m venv "$APP_DIR/.venv"
fi
as_app "$APP_DIR/.venv/bin/pip" install -q --upgrade pip
as_app "$APP_DIR/.venv/bin/pip" install -q -r "$APP_DIR/requirements.txt"

say ".env"
NEED_TOKEN=0
if [ -f "$APP_DIR/.env" ]; then
    echo "    уже есть, не трогаю"
else
    NEED_TOKEN=1
    run cp "$APP_DIR/.env.example" "$APP_DIR/.env"
    run sed -i "s|^WEBAPP_URL=.*|WEBAPP_URL=https://$DOMAIN/dungeon|" "$APP_DIR/.env"
    run chown "$APP_USER:$APP_USER" "$APP_DIR/.env"
    run chmod 600 "$APP_DIR/.env"
    echo "    создан $APP_DIR/.env — впиши BOT_TOKEN и SUPER_ADMIN_ID"
fi
if [ "$DRY_RUN" != "1" ] && ! grep -qE '^BOT_TOKEN=[0-9]+:' "$APP_DIR/.env"; then
    NEED_TOKEN=1
fi

say "systemd"
for unit in femboy-bot femboy-api femboy-restart; do
    run cp "$APP_DIR/deploy/$unit.service" /etc/systemd/system/
done
run cp "$APP_DIR/deploy/femboy-restart.timer" /etc/systemd/system/
run systemctl daemon-reload
if [ "$NEED_TOKEN" = "1" ]; then
    # Без токена бот уйдёт в цикл падений — включаем автозапуск, но не стартуем.
    run systemctl enable femboy-api femboy-bot
    say "впиши BOT_TOKEN и SUPER_ADMIN_ID в $APP_DIR/.env, потом: systemctl start femboy-bot femboy-api"
else
    run systemctl enable --now femboy-api femboy-bot
fi
run systemctl enable --now femboy-restart.timer

say "nginx"
CONF="/etc/nginx/sites-available/$DOMAIN"
run sh -c "sed 's|fm-fem-boy.online|$DOMAIN|g' '$APP_DIR/deploy/nginx.conf' > '$CONF'"
run ln -sf "$CONF" "/etc/nginx/sites-enabled/$DOMAIN"

say "сертификат"
if [ -f "/etc/letsencrypt/live/$DOMAIN/fullchain.pem" ]; then
    echo "    уже выпущен"
elif [ -n "$EMAIL" ]; then
    run certbot certonly --nginx -d "$DOMAIN" --agree-tos -m "$EMAIL" -n
else
    run certbot certonly --nginx -d "$DOMAIN"
fi

run rm -f /etc/nginx/sites-enabled/default
run nginx -t
run systemctl reload nginx

say "проверка"
if [ "$NEED_TOKEN" = "1" ]; then
    echo "    пропускаю: сервисы ещё не запущены, нет токена"
elif [ "$DRY_RUN" = "1" ]; then
    echo "    curl -fsS https://$DOMAIN/health"
else
    sleep 3
    curl -fsS --max-time 10 "https://$DOMAIN/health" || fail "health не ответил, смотри journalctl -u femboy-api"
    echo
fi

say "готово"
cat <<EOF
Бот:  systemctl status femboy-bot
API:  systemctl status femboy-api
Логи: journalctl -u femboy-bot -f
Обновление: sudo -u $APP_USER git -C $APP_DIR pull && sudo systemctl restart femboy-bot femboy-api
EOF
