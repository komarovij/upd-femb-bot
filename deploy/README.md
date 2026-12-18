# Деплой на VPS (systemd + nginx)

## Почему не песочница агента

Бот в Agent Canvas живёт в контейнере сессии. Сессия кончилась или упала — рантайм убивает
всю cgroup, и бот умирает вместе с супервизором и сторожем. `setsid` не помогает: режут
контейнер, а не группу процессов. Автоматизация «прогон» тоже не спасёт — она поднимает
новую песочницу и может только пинговать адрес, но не воскресить старую.

Для рекламы нужен хост, который живёт сам по себе. Дальше — как его получить.

## Можно ли держать бота на GitHub Actions

Нет, и вот почему конкретно:

- джоб живёт максимум **6 часов**, дальше его убивают принудительно;
- `schedule` не чаще **5 минут**, и на практике он опаздывает на 5–20 минут;
- планировщик **отключается сам** после 60 дней без коммитов в репозиторий;
- у джоба нет постоянного диска: база не переживёт перезапуск;
- и главное — GitHub прямо запрещает использовать Actions как хостинг
  (Acceptable Use Policies). За 24/7-поллинг прилетает блокировка аккаунта.

Что GitHub умеет делать хорошо: **держать код и доставлять его на сервер**.
Это и есть правильная схема: сервер держит бота, GitHub по пушу в `main`
заливает новую версию и перезапускает сервисы.

Готовый файл — `deploy/github-workflows/deploy.yml`. Положить в
`.github/workflows/deploy.yml` через веб-интерфейс (токен агента не имеет
scope `workflow`) и добавить секреты `SSH_HOST`, `SSH_USER`, `SSH_KEY`, `APP_DIR`.

## Где взять 24/7

| Вариант | Цена | Мощность | Годится для рекламы |
|---|---|---|---|
| Oracle Cloud Always Free (ARM A1) | 0 ₽ навсегда | 4 ядра / 24 ГБ | да, лучший бесплатный |
| Свой старый ПК или мини-ПК с Ubuntu | 0 ₽ | любые | да, если не выключать |
| VPS у REG.RU / Timeweb / Aeza | 150–400 ₽/мес | 1–2 ядра | да, самый простой |
| Render / Koyeb free | 0 ₽ | 512 МБ, засыпает | нет, поллинг умирает |
| GitHub Codespaces | 0 ₽ (лимит часов) | 2 ядра | нет, не 24/7 |

Домен `fm-fem-boy.online` сейчас показывает парковку REG.RU (`95.163.244.138`),
то есть сервера за ним нет. Как только появится VPS — A-запись домена на его IP,
и панель с Mini App будут по `https://fm-fem-boy.online`.

## Установка одной командой

```bash
git clone https://github.com/komarovij/upd-femb-bot.git && cd upd-femb-bot
cp .env.example .env && nano .env      # BOT_TOKEN, SUPER_ADMIN_ID, CONTROL_TOKEN, WEBAPP_URL
sudo bash deploy/install.sh            # venv, пользователь, systemd, автозапуск
```

`Restart=always` в юнитах поднимает упавший процесс за 5 секунд, а после ребута сервера
всё стартует само. Никаких сторожей и вечных циклов на VPS не нужно — этим занимается systemd.

## Перенос базы

```bash
scp fem_bot.db user@server:/opt/femboy_bot/
sudo systemctl restart femboy-bot
```

Базу копировать при остановленном боте, иначе рискуешь получить битый файл.

Инструкция для Ubuntu/Debian на `fm-fem-boy.online`. Даёт два постоянных
сервиса: бот (long polling) и API Mini App за nginx с HTTPS.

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

## 6. Обновление кода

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
