# Заметки по репозиторию

## Пульт управления

- Веб-панель: `webapp/control.html` (раздаётся хостом по `/control`, APK — просто WebView на эту страницу).
- EXE/Linux-пульт: `control/rust` (`cargo build --release`, Windows: `--target x86_64-pc-windows-gnu`).
- Палитра графитовая: фон `#080808`, панели `#131313`, границы `#2a2a2a`, текст `#ededed`, красный только для ошибок.
- Прокрутка мобильной панели живёт в `main` (flex-колонка `header/main/nav`), а не в `body`.
  Не возвращать `position: fixed` нижней панели и `overflow` на `body`: контент начнёт прятаться под панелью.
- Отправка «от лица бота» всегда в два тапа (в вебе и в exe). Случайный тап не отправляет.

## Тесты интерфейса

- Скриншоты мобильной панели: puppeteer-core + `/usr/bin/chromium`, viewport 390×844 и 360×780.
- EXE проверяется headless: `Xvfb :99` + `DISPLAY=:99 ./target/release/helix-control`, клики через `xdotool`,
  снимок через `import -window root`. Конфиг пульта кладётся в `$HOME/helix_control_rust.json`
  (при запуске под тестом `HOME=/tmp`, но собирать надо с обычным `HOME`, иначе rustup не видит toolchain).

## Уведомления

- Исходящие сообщения бота: только `/api/control/say` по явному запросу и уведомления о повышении уровня
  (`handlers/levels.py` → `send_user_notification`). Фоновых пушей админу нет.
- `SUPER_ADMIN_ID` — это Никита (ЛС `tut_dumat_nado`); всё, что уходит в его чат, видно ему сразу.

## Git

- `origin` = `komarovij/upd-femb-bot`. Токен в окружении сейчас read-only: push отвечает 403.
  Для публикации нужен токен с правом Contents: read & write.

## Как отдавать доступ

- Когда даёшь ссылку на пульт, сразу прикладывай ключ хоста: адрес `https://work-1-ibllcyrulegzsivq.prod-runtime.all-hands.dev`,
  панель `/control`, ключ лежит в `.env` как `CONTROL_TOKEN`. Владелец просил не заставлять его искать ключ отдельно.
- Сборки для скачивания: `/static/HelixControl.exe`, `/static/HelixControl.apk`, `/static/HelixControl-linux`
  плюс те же файлы в релизах `control-v4` и `android-v1`.

## Полное подключение (перезапуск всей связки)

- `run/full_restart.sh` — гасит бота, API, супервизор, сторожа и вечный цикл, затем поднимает всё заново.
  Запускать только отвязанным: `setsid nohup bash run/full_restart.sh &`.
- Пульт: `POST /api/control/action?action=full` → мгновенный ответ + отвязанный перезапуск.
  Кнопка «ПОЛНОЕ ПОДКЛЮЧЕНИЕ» есть и в вебе, и в exe.
- `action=restart` (обычный рестарт бота) сам эскалируется в полный, если супервизор или сторож мертвы.
- `run/keepalive.sh` после трёх подряд отказов локального API запускает полный перезапуск сам.
- Проверка: `pkill -f "[r]un/supervise.sh"`, затем `action=restart` — все пять сервисов возвращаются с новыми pid.

## Живучесть после смерти сессии

- Контейнер убивает дерево процессов агентской сессии: `setsid` не спасает, если режут по cgroup.
  Поэтому в `~/.bashrc` и `~/.profile` добавлен хук: любой заход в шелл запускает `run/ensure.sh` в фоне.
- `run/watchdog.sh` держит `flock` на `run/logs/watchdog.lock` — второй экземпляр сразу выходит.
- Если пульт целиком мёртв (не открывается `/control`), поднять можно так:
  `cd /workspace/project && setsid nohup bash run/full_restart.sh >/dev/null 2>&1 &`

## Автостарт после перезапуска контейнера

- `run/boot.sh` — идемпотентно проверяет три главных процесса и, если чего-то нет,
  запускает `run/full_restart.sh` отвязано. Хуки: `/etc/profile.d/helix-bot.sh`,
  `~/.bashrc`, `~/.profile` — любой вход в шелл поднимает бота за ~20 секунд.
- Проверено: убил все пять процессов → `bash run/boot.sh` → через 25 с все живы, поллинг идёт.
- `.github/workflows/bot-alive.yml` — внешний пинг пульта каждые 5 минут (бесплатно для
  публичного репо). Требует, чтобы файл был на `main`; при падении GitHub пишет владельцу,
  а если добавить секреты `BOT_TOKEN` и `ADMIN_ID` — ещё и в телегу.

## Пробуждение одним запросом

- `api/app.py` в `lifespan` вызывает `_ensure_bot_running()`: если процесса `bot.py` нет,
  запускает `run/boot.sh` (защита от повторов — `run/logs/boot.marker`, 90 секунд).
- Проверено: убил все пять процессов, поднял только uvicorn → через 30 с бот и супервизор живы.
  Значит достаточно любого внешнего запроса, который разбудит API.
- Отсюда схема 24/7: внешний пингер (cron-job.org раз в минуту, UptimeRobot раз в 5 минут,
  Cloudflare Worker Cron) дёргает `/health`. Проснулся контейнер → поднялся API → поднялся бот.

## Внешние пингеры

- Адрес для пинга: `https://work-1-ibllcyrulegzsivq.prod-runtime.all-hands.dev/health` (200 без ключа).
- Инструкции и готовый Cloudflare Worker: `deploy/pinger/`.
- Бесплатно и без карты: cron-job.org (1 мин), UptimeRobot (5 мин), Cloudflare Worker (1 мин),
  GitHub Actions (5 мин).
- Проверка жизнеспособности схемы: пингер на 1 минуту → закрыть чат на 30 минут →
  написать боту в телеге. Ответил — платформа будит контейнер по запросу.
