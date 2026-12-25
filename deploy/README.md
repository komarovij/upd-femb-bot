# Деплой на VPS (systemd + nginx)

Даёт два постоянных сервиса: бот (long polling) и API Mini App за nginx с HTTPS.
Оба с `Restart=always` и ежедневным рестартом в 00:00 МСК, сервер перезагрузился —
поднялись сами.

## Быстрый путь: одна команда

На чистом Ubuntu 22.04+/Debian 12, где домен уже указывает на IP сервера:

```bash
sudo DOMAIN=example.com EMAIL=you@mail.ru \
  bash <(curl -fsSL https://raw.githubusercontent.com/komarovij/upd-femb-bot/main/deploy/install.sh)
```

Репозиторий приватный — тогда вместо `curl` скопируй папку `deploy` на сервер
или клонируй вручную и запусти:

```bash
sudo DOMAIN=example.com EMAIL=you@mail.ru REPO_URL=https://<token>@github.com/komarovij/upd-femb-bot.git \
  bash deploy/install.sh
```

Скрипт ставит пакеты, создаёт пользователя `femboy`, клонирует код в
`/opt/femboy_bot`, поднимает venv, ставит юниты и таймер, настраивает nginx и
выпускает сертификат Let's Encrypt. Если `.env` ещё нет, он создаст его из
`.env.example` и **не запустит бота**, пока не впишешь `BOT_TOKEN`:

```bash
sudo nano /opt/femboy_bot/.env      # BOT_TOKEN, SUPER_ADMIN_ID
sudo systemctl start femboy-bot femboy-api
```

Проверить, ничего не меняя: `DRY_RUN=1 sudo DOMAIN=example.com bash deploy/install.sh`.
Повторный запуск безопасен — сделанные шаги пропускаются.

Дальше — ручные шаги, если нужен контроль над каждым этапом.

## 1. Код и зависимости

```bash
sudo useradd -r -m -d /opt/femboy_bot -s /usr/sbin/nologin femboy
sudo -u femboy git clone https://github.com/komarovij/upd-femb-bot.git /opt/femboy_bot
cd /opt/femboy_bot
sudo -u femboy python3 -m venv .venv
sudo -u femboy .venv/bin/pip install -r requirements.txt
```

## 2. `.env`

```bash
sudo -u femboy cp .env.example /opt/femboy_bot/.env
sudo -u femboy nano /opt/femboy_bot/.env
sudo chmod 600 /opt/femboy_bot/.env
```

`WEBAPP_URL` — публичный HTTPS-адрес Mini App. Под эту инструкцию:

```
WEBAPP_URL=https://fm-fem-boy.online/dungeon
```

Если хочется оставить `/webhook` — nginx ниже отдаёт ту же страницу по этому
пути, оба варианта рабочие.

## 3. Логи и права

```bash
sudo mkdir -p /var/log/femboy
sudo chown femboy:femboy /var/log/femboy
sudo chown -R femboy:femboy /opt/femboy_bot
```

## 4. systemd

```bash
sudo cp /opt/femboy_bot/deploy/femboy-bot.service /etc/systemd/system/
sudo cp /opt/femboy_bot/deploy/femboy-api.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now femboy-api femboy-bot
systemctl status femboy-bot femboy-api --no-pager
journalctl -u femboy-bot -n 50 --no-pager
```

Оба юнита с `Restart=always`: упавший процесс поднимается через 5 секунд,
после ребута сервера всё стартует само.

## 5. Ежедневный перезапуск в 00:00 МСК

Таймер перезапускает оба сервиса каждую ночь: `systemctl restart` идёт через
systemd, поэтому простой — около секунды, и после рестарта сервисы поднимаются
сами (`Restart=always`).

```bash
sudo cp /opt/femboy_bot/deploy/femboy-restart.service /etc/systemd/system/
sudo cp /opt/femboy_bot/deploy/femboy-restart.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now femboy-restart.timer
systemctl list-timers femboy-restart.timer --no-pager
```

`systemctl list-timers` покажет `NEXT` — это и есть ближайшие 00:00 по Москве.
Проверить руками, не дожидаясь ночи:

```bash
sudo systemctl start femboy-restart.service
systemctl status femboy-bot femboy-api --no-pager
```

Если хочется не мгновенный рестарт, а паузу (остановка в 23:58, старт в 00:00),
добавьте второй таймер с `OnCalendar=*-*-* 20:58:00 UTC` и
`ExecStart=/bin/systemctl stop femboy-api.service femboy-bot.service`, а в
`femboy-restart.timer` поставьте `OnCalendar=*-*-* 21:00:00 UTC`. Две минуты
простоя при этом ничего не чинят — обычный рестарт надёжнее.

## 6. nginx и сертификат

```bash
sudo apt install -y nginx certbot python3-certbot-nginx
sudo cp /opt/femboy_bot/deploy/nginx.conf /etc/nginx/sites-available/fm-fem-boy.online
sudo ln -sf /etc/nginx/sites-available/fm-fem-boy.online /etc/nginx/sites-enabled/
sudo rm -f /etc/nginx/sites-enabled/default
sudo nginx -t
```

Сертификат нужно выпустить до включения конфига с `ssl_certificate`, поэтому:

```bash
sudo certbot certonly --nginx -d fm-fem-boy.online
sudo systemctl reload nginx
```

Проверка:

```bash
curl -I https://fm-fem-boy.online/health
curl -I https://fm-fem-boy.online/dungeon
```

## 7. Обновление кода

```bash
cd /opt/femboy_bot
sudo -u femboy git pull
sudo -u femboy .venv/bin/pip install -r requirements.txt
sudo systemctl restart femboy-bot femboy-api
```

## Заметки

- Один токен — один процесс. Если бот уже запущен где-то ещё (в том числе в
  режиме webhook), второй экземпляр получит конфликт: `bot.py` при старте
  делает `deleteWebhook`, то есть забирает апдейты себе.
- База `fem_bot.db` лежит в рабочей папке. Бэкап — обычное копирование файла
  (лучше через `sqlite3 fem_bot.db ".backup backup.db"`).
- Логи растут: при желании добавьте `/etc/logrotate.d/femboy` с
  `rotate 7` и `daily`.
