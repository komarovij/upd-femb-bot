# Внешние пингеры: держим песочницу тёплой

Все сервисы ниже бесплатные и **не требуют карты**. Нужна только почта.

Адрес для пинга (отвечает 200 без ключа, ничего не нагружает):

```
https://work-1-ibllcyrulegzsivq.prod-runtime.all-hands.dev/health
```

Проверено изнутри и снаружи: 200 за 50 мс.

## 1. cron-job.org — главный, раз в минуту

1. Регистрация на https://cron-job.org по почте, карта не нужна.
2. Create cronjob:
   - Title: `fembot`
   - URL: адрес выше
   - Schedule: **Every 1 minute**
   - Request method: GET
   - Включить `Save responses` не нужно.
3. Вкладка Notifications: включить `Notify me when the job fails` на свою почту.
4. Save. В списке появится `Last execution: success`.

Бесплатный тариф: 50 заданий, интервал от 1 минуты, история выполнений.

## 2. UptimeRobot — второй, раз в 5 минут, алерты в телегу

1. https://uptimerobot.com → Register (почта, без карты).
2. Add New Monitor:
   - Type: **HTTP(s)**
   - Friendly name: `fembot`
   - URL: адрес выше
   - Monitoring interval: **5 minutes**
3. Alert contacts: почта + Telegram (UptimeRobot даёт своего бота, нужно нажать
   Start и подключить аккаунт).
4. Create monitor.

Бесплатно: 50 мониторов, 5 минут, алерты почтой и в телегу.

## 3. Cloudflare Worker — раз в минуту, без чужой панели

Готовый код: `worker.js` и `wrangler.toml` в этой папке.

Через дашборд:

1. https://dash.cloudflare.com → Workers & Pages → Create → Worker.
2. Вставить содержимое `worker.js`, Deploy.
3. Settings → Triggers → Cron Triggers → Add: `* * * * *` (каждую минуту).

Через консоль:

```bash
npm i -g wrangler && wrangler login
cd deploy/pinger && wrangler deploy
```

Бесплатно: 100 000 запусков в день, карта не нужна.

## 4. GitHub Actions — если не хочется новых аккаунтов

Файл `deploy/github-workflows/bot-alive.yml` положить в `.github/workflows/`
через веб (Add file → Create new file). Работает раз в 5 минут, при падении
GitHub пришлёт письмо. Карта не нужна, аккаунт уже есть.

## Что это даёт и чего не даёт

Даёт: контейнер получает входящий запрос каждую минуту, не считается
простаивающим, а если платформа поднимает контейнер по запросу — бот
просыпается сам (API при старте поднимает `run/boot.sh`).

Не даёт: если платформа держит контейнер остановленным до нового диалога,
пинг вернёт 502 и ничего не запустит. Проверка занимает полчаса:

1. Поставить cron-job.org на 1 минуту.
2. Закрыть чат с агентом и не открывать 30 минут.
3. Написать боту в телеге `/start`.
4. Ответил — схема работает. Молчит — нужен сервер (см. `deploy/README.md`).

## Если адрес сменится

Хост `work-1-...prod-runtime.all-hands.dev` привязан к рабочему пространству.
Если он поменяется, обновить URL в пингерах — это единственное место, где он записан.
