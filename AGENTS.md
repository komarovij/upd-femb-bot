# AGENTS.md

Telegram Mini App dungeon crawler (`webapp/`) served by the FastAPI app in `api/`.

## Скриншоты: сайт-галерея (делать всегда)

После любого прогона selftest или визуальной правки собирать и отдавать страницу со снимками:

```
python3 tools/shots-site/build.py          # пересобрать tools/shots-site/index.html
python3 -m http.server 12001 --directory tools   # отдать на порту 12001
```

- Страница читает `tools/selftest/shots/{portrait,landscape}` и `tools/selftest/results/*.json`,
  поэтому сначала должен пройти прогон (`python3 tools/selftest/run.py --matrix`).
- Публичный адрес: https://work-2-qdamcpqvpctyxajr.prod-runtime.all-hands.dev/shots-site/
- Скрипт `tools/shots-site/serve.sh` делает сборку и запуск одной командой.
- Ссылку на страницу давать в каждом ответе про данжи, свет, спрайты и HUD.

## Layout

- `webapp/index.html` – single page Mini App, loads `js/` in order: `core.js`, `tiles.js`, `assets.js`, `dungeons.js`, `world.js`, `art.js`, `entities.js`, `game.js`.
- `webapp/js/core.js` – namespace `Core`: math helpers, fixed-step `Loop` (60 Hz, exposes `loop.fps`), camera with shake, particle pool, WebAudio `Sfx`.
- `webapp/js/dungeons.js` – dungeon palettes (`THEMES`), hero classes (`CLASSES`), ASCII room maps (`ROOMS`), boss definitions (`BOSSES`).
- `webapp/js/world.js` – tile grid parsing, collision (`moveBody`, `solidAt`), hazards.
- `webapp/js/tiles.js` – autotile mask table baked from Stonecrypt `tiles.json`: eight neighbours `N,NE,E,SE,S,SW,W,NW` as `1`/`0` mapped to atlas cells, plus floors, extras (dark, pit, shadows) and props.
- `webapp/js/assets.js` – loads the CC0 pixel assets, then remaps sprite palettes to dark ramps (`RAMPS`) with `Assets.sprite(name, ramp)`. Cached per name+ramp.
- `webapp/js/art.js` – pixel renderer: cached room canvas (autotile walls, dark interior, pits, spikes, props, torches, door, bench), tiling backdrop, Cryptkin sprites for hero/enemies/boss, pixel HUD (masks, soul vessel, boss bar).
- `webapp/js/entities.js` – `Player`, `Enemy`, `Boss` (pattern state machine), `Projectile`.
- `webapp/js/game.js` – wiring: screens, run state, spawn helpers, touch/keyboard input, render pass, API calls.

## Conventions

- Rooms are arrays of equal-width strings: halls 48x18 (floor rows 15-17), shafts 26x24 (floor rows 21-23). Legend: `#` rock, `=` one-way platform, `^` floor spikes, `v` ceiling spikes, `~` liquid, `C` crusher (two per 2-char marker), `M`/`V` moving platform, `P` player spawn, `D` door, `X` boss spawn, `B` bench, `G` arena gate, `|` column, `L` lantern, `S`/`T`/`K`/`R`/`U` dungeon decor, `d` crawler, `f` flyer, `s` spitter, `h` charger, `b` bomber, `w` weaver.
- Maps are generated, not hand-edited: `python3 tools/levelgen/gen.py --write` rebuilds the `ROOMS` block in `webapp/js/dungeons.js` and validates reachability (BFS over standable tiles, jump ~3 up / 5 across, `=` never counts as a ceiling). Edit `tools/levelgen/gen.py`, not the strings.
- Rooms with a `G` gate lock their door until every enemy is dead (`state.arenaCleared`); all other rooms keep the door open so traversal can't soft-lock.
- Camera: portrait renders the world in a wide band (`playH = min(h * 0.62, w * 0.78)`) at `playW / 330`, landscape fills the screen at `max(w / 560, h / 350)`. Portrait used to show 27 tiles of empty sky above the floor.
- Lighting is a separate pass: `Art.lighting` fills a buffer with theme-tinted darkness and erases light pools for lanterns, bench, gate, projectiles, boss and hero; `Art.glow` adds the coloured bloom, `Art.shafts` the drifting god rays, `Art.foreground` the parallax silhouettes. Lights are collected in `render()` — add new emitters there.
- Room layout rules that the bot and the checks rely on: platforms sit on rows 12 / 9 / 6 (3 tiles apart, the hero jumps ~3.5), the door and the player stand on the floor row, the boss spawns on the arena floor (`put(14, col, "X")`) with ledges only at the sides, and nothing hangs directly over the boss spawn — a press or a platform there lifts the boss out of the hero's reach and the fight stalls.
- Shaft ledges stay on the right wall (`shaft_ledges` varies width but not side): the bot climbs them reliably, a zigzag against the goal direction makes it walk off the edge.
- A boss that falls out of the room is teleported back to its spawn, so a pit in an arena cannot turn the fight into an endless fall.
- Creatures are ASCII silhouettes (`ENEMY_ART`, `BOSS_ART`) drawn by `drawArt` with a palette derived from the enemy tint (`#` outline, `1` shadow, `2` body, `3` highlight). They no longer share one recoloured slime sheet.
- У каждого данжа свой герой. `Art.drawHero` собирает спрайт из прямоугольников по данным `Dungeons.HEROES[code]` (`cloak`, `cloakDark`, `mask`, `horn`, `trail`, `horns`, `id`): тип рогов — `crest` / `antler` / `crystal` / `helm` / `veil`, оружие — по `id` (`recruit` меч и щит, `gardener` коса, `prism` посох с кристаллом, `smith` молот, `ember` два клинка). Новый герой = запись в `HEROES` + ветка в `heroParts`.
- 2.5D держится на четырёх приёмах, все в `art.js`: три слоя параллакса (`backdropLayer` `far`/`mid`/`near`), пол, уходящий вглубь (`paintSurface`: полоса над кромкой + швы), тень уступов на стене и объём существ (экструзия тёмной копией в `drawArt(..., extrude)` и `drawHero`, плюс контактная тень). Игра при этом остаётся 2D-платформером: глубина только визуальная, хитбоксы не меняются.
- Фактура камня своя у каждого зала: `theme.detail` — `chalk` (двор), `moss` (сад), `vein` (шахты), `rivet` (кузня), `ash` (трон), рисуется в `paintDetail`.
- Реквизит зала ставится генератором: `S` штандарт (E), `T` корни (D), `K` друза (C), `R` горн (B), `U` урна (A) — небоевой декор из `world.js` (`decor`), рисуется в `paintDecor`; `K` и `R` светят, их огни добавляются в `render()`.
- Room canvas is cached per `(dungeon, code, index)`; mutate visuals inside the cache builder, not per frame.
- No build step and no bundler: plain ES2020 scripts, `node --check` each file after edits.
- `window.__dbg` (`state`, `game`, `camera`, `startRun`, `loadRoom`, `finishRun`, `togglePause`, `respawn`, `killPlayer`, `input`, `step`, `draw`) exists for automated scene tests: `step(n)` прокручивает n кадров логики без отрисовки, `draw()` рисует один кадр, `game` — тот же объект, что получает `Player.damage`.

## Ловушки, найденные автотестом

- Шипы стоят в тайле пола: проверка `rectHazard` по телу их не ловит, нужен отдельный тайл под ногами (`y + h/2 + 2`). Без этого по шипам можно было ходить и не получать урона.
- Возврат из бездны не должен зависеть от `hurtTimer`: раненый герой 1.28 с падал сквозь комнату, пока не кончалась неуязвимость.
- Враг, сбитый в яму, обязан умирать (`y > pixelH + 40`), иначе летит вниз бесконечно и висит в `state.enemies`.

## Отчёт по задаче

Крупный заход заканчивается статической страницей в `showcase/`: скриншоты «до и после», сцены в портрете и ландшафте, список изменений, лицензии ассетов и незакрытые пункты. Открывается как `python3 -m http.server 12001 --directory showcase`; как переснять кадры — в `showcase/README.md`.

## Автотест данжей (`tools/selftest`)

Бот сам проходит каждый данж от первой комнаты до босса — это и есть «эмуляция данжа»: headless Chromium открывает мини-апп, бот жмёт виртуальные кнопки через `window.__dbg`, прокручивает кадры синхронно (`dbg().step`) и пишет отчёт.

```bash
python3 tools/selftest/run.py                       # портрет 390x844, все сценарии → REPORT.md + report.html
python3 tools/selftest/run.py --matrix --repeat 3   # портрет + ландшафт, по три забега на данж
python3 tools/selftest/run.py --modes mechanics     # только проверки механик
python3 tools/selftest/run.py --modes play --codes B --repeat 10   # стабильность одного данжа
python3 tools/selftest/run.py --modes trace --code B --room 3 --trace-frames 2000   # телеметрия комнаты
```

Сценарии (`--modes`): `play` — бот проходит все данжи до закрытия забега, `mechanics` — точечные проверки (пауза, шипы, яма, скамья, дверь, фазы босса, рывок, заклинание, стены, смерть, направленные удары, двойной прыжок, фокус, дверь после босса), `content` — статическая валидация карт и контента, `fuzz` — случайный ввод и инварианты, `soak` — несколько забегов подряд с пиками массивов, `orient` — раскладка на 5 экранах, `trace` — телеметрия одной комнаты.

- `server.py` подделывает `Telegram.WebApp` и `/api/dungeon/state`, отдаёт `webapp/`, принимает отчёт на `/result` и кадры на `/shot`.
- `play` валит прогон, если данж не закрыт. `boss-down` (босс убит, выход не сработал) — тоже провал: раньше он считался успехом и скрывал, что забег не закрывается.
- Бот после смерти босса идёт к двери и не карабкается по стене: у потолка он висел на прыжках и не мог спуститься к выходу.
- `harness.js` — `window.__H`: `step`, `hold/release`, `startDungeon`, `shot`, `finish`; валит прогон при ошибке JS.
- `checks.js` — инварианты кадра (`window.__CHECKS`): конечность чисел, границы комнаты, центр в камне, камера, hp/скорости в диапазоне; первое нарушение каждого вида попадает в отчёт.
- `bot.js` — политика: прыжки через ямы и шипы (сканирует все ряды тела), лазание по односторонним платформам к цели (`climbStep` выбирает уступ в сторону цели), уклонение от снарядов/телеграфов/прессов, добивание врагов в арене с воротами, погоня за живым боссом и выход к двери после его смерти, возврат в комнату при застревании.
- Дверь считается достигнутой только по высоте (`|y - (door.y - 20)| < 46`) и на земле: иначе бот вставал под дверью в шахте и не поднимался.
- `run.py` поднимает сервер и браузер (свой `--user-data-dir` на прогон), ждёт отчёт, повторяет упавший сценарий, собирает `REPORT.md` и `report.html`.

Сценарий `play` теперь валит прогон, если данж не закрыт (раньше таймаут комнаты молча считался «ok»).

Текущий прогон: все пять данжей (E, D, C, B, A) закрываются, 0 смертей, 0 ошибок JS, 0 нарушений инвариантов на портрете и ландшафте; отчёты — `tools/selftest/REPORT.md`, `report.html`, кадры — `tools/selftest/shots/<tag>/`.

Автотест нашёл и закрыл пять багов: герой проседал сквозь пол при отбрасывании у края ямы; улетал за потолок, карабкаясь по стене; по шипам можно было ходить без урона; раненый герой падал сквозь бездну до конца неуязвимости; враг, сбитый в яму, летел вниз бесконечно.

## Local checks

```bash
python -m uvicorn api.app:app --host 127.0.0.1 --port 8021   # serves /dungeon + /static
```

The Mini App needs a valid Telegram `initData` header (`X-Telegram-Init-Data`), so gameplay is usually exercised through a local stub page that fakes `Telegram.WebApp` and drives `window.__dbg`.

## Модерация (`handlers/secret_moderation.py`)

`/mute`, `/unmute` (алиасы: `мут`, `мьют`, `размут`, `анмьют`, `umute`) работают в двух слоях: запись в `mutes` (бот игнорирует замьюченного) и `restrict_chat_member` во всех группах из `chats`. Второй слой возможен только там, где бот админ с правом `can_restrict_members`; иначе Telegram отвечает `not enough rights` и мут остаётся только внутри бота. Поэтому ответ на команду перечисляет чаты, где ограничение не применилось, с причиной, а `/rights` показывает матрицу прав по чатам. Сообщения замьюченного удаляются, если у бота есть `can_delete_messages`.

## Автозапуск после паузы песочницы

Песочница останавливается при простое и убивает все процессы; внутри неё поднять их заново нельзя. Поэтому `~/.bashrc` пользователя openhands запускает `run/ensure.sh` при каждом новом шелле: первый же заход в шелл (мой или пользователя) поднимает `keepalive`, `supervise.sh` (api + bot) и `watchdog`. Сам `ensure.sh` идемпотентен и проверяет PID-файл, но только если `/proc/<pid>/cmdline` читается — иначе PID мог достаться чужому процессу.

## ИИ-бот (`handlers/ai_chat.py`): оркестратор и исполнитель

С сентября 2026 роли заняты Gemini (`AI_API_KIND=google`), запрос идёт нативным
`:streamGenerateContent`: OpenAI-совместимый слой Google медленнее и ломает
порядок стрима. `AI_THINKING=off` обязателен — иначе размышления съедают
`maxOutputTokens` и ответ приходит пустым; старые модели понимают
`thinkingBudget: 0`, новые `thinkingLevel: low`, на 400 пробуем второй вариант.
Бесплатный ключ считает лимит на модель: у полных flash
(`gemini-3-flash-preview`, `gemini-3.5-flash`) — 20 запросов в сутки, у pro —
ноль. Поэтому в бою lite (оркестратор, исполнитель и бриф —
`gemini-3.5-flash-lite`, резерв — `gemini-flash-lite-latest`), и 429 не повторяем, а отправляем
модель в паузу на `RATE_LIMIT_COOLDOWN` секунд, чтобы сообщение взяла следующая.
Сравнивать модели: `tools/ai_bench.py` (формат, первый токен, время ответа) и
`tools/ai_talk.py` (разговор по сценарию с кодом и разбором уязвимостей).
Переменные моделей на хосте правит пульт: `POST /api/control/env`, только `AI_*`.

Ответ на сообщение собирают две модели: оркестратор (`AI_MODEL`, по умолчанию `nvidia/nemotron-3.5-super-vl-120b-a12b`) пишет бриф — тема, чего хотят, тон, план из трёх тезисов; исполнитель (`AI_MODEL_EXECUTOR`, тот же `nemotron-3.5-super-vl-120b`) пишет по брифу сам ответ. `AI_MODEL_FAST` (lightning) разбирает сообщение, если оркестратор промолчал, `AI_MODEL_FALLBACK` отвечает, если промолчали оба. Чат без записи в `ai_chats`
считается включённым: бот всё равно молчит, пока к нему не обратятся по имени,
реплаю или `@username`, а выключается командой `/ai off`.

Молчащая модель не должна тормозить чат: `_stream_answer` держит `_dead_models` с TTL `MODEL_DEAD_TTL` (час), ставит метку на таймаут и на 403/404, а `model_health_worker` перепроверяет такие модели в фоне каждые `MODEL_HEALTH_INTERVAL` секунд. Запрос на 400/422 повторяется без vLLM-полей (`repetition_penalty`, `chat_template_kwargs`) — часть моделей каталога их не принимает. `/ai ping` (только для секретных модераторов) показывает, какие модели реально отвечают и за сколько.

Ключ живёт только в `.env` как `AI_API_KEY`. Не все модели из `/v1/models` выданы аккаунту: часть отдаёт 404 `Function ... not found`, часть висит до таймаута. Проверять доступность конкретной модели нужно запросом, а не по наличию в каталоге.

## Деплой на Render (бесплатный PaaS)
`Dockerfile` поднимает бота и API в одном контейнере через `run/supervise.sh`
(`PY=python PORT=$PORT`), `render.yaml` — блюпринт (free-план, healthcheck `/health`).
Free-сервис засыпает через 15 минут без входящего HTTP, поэтому нужен внешний
пингер на `/health` каждые 5 минут. Диск эфемерный: база `fem_bot.db` теряется
при деплое, поэтому `backup.py` раз в `BACKUP_EVERY_MIN` минут заливает слепок
закреплённым документом в канал `BACKUP_CHAT_ID` и восстанавливает его при
старте, если файла базы нет. Без `BACKUP_CHAT_ID` резервное копирование выключено.

## Жизненный цикл лобби данжа
Лобби живёт `DUNGEON_LOBBY_SECONDS` (30 мин) от спавна. `remove_expired_lobbies`
закрывает и `lobby`, и `ready` — раньше забег, в который кто-то зашёл, не
закрывался никогда и оставлял в чате карточку с рабочей на вид кнопкой «Войти».
Закрытые карточки переписывает `dungeon.scheduler.close_expired_cards`
(текст «время истекло», кнопки снимаются); починка одноразово чистит старые.
Награда героя считается по `contribution` из `dungeon_participants`. Лут из
`roll_dungeon_loot` — это `LootItem` с типом и подтипом артефакта: `settle_run`
кладёт его в `artifacts` тем же upsert'ом, что и магазин, поэтому подпись в
отчёте обязана совпадать с названием предмета в «Снаряжении». Итог забега
принимается только до `expires_at + DUNGEON_FINISH_GRACE_SECONDS` (10 мин) —
запас для тех, кто вошёл под конец окна; дальше `410`.

Автор лобби становится участником сразу в `create_lobby`, поэтому `join_lobby`
для него кидает `AlreadyJoined`. `settle_run` требует готовой записи в `users`:
клиент всегда сначала дёргает `/api/dungeon/state` (`ensure_user`), и только
потом `/finish` — без `state` итог вернёт `400 User not found`.

Клинки из инвентаря дают +1 урон каждый, потолок три (+3): `gearDamage()` в
`webapp/js/game.js` читает `state.server.player.blades`, `nailDamage()` —
урон героя с бонусом. Маски не трогаем: их число сверяет сервер по `deaths`.

## Проверка наград на живом API
`tools/e2e_rewards.py` подписывает `initData` токеном бота и гоняет цепочку
лобби → вход → итог, сверяя ответ с базой: монеты, опыт, лут в артефактах,
повторный итог, просроченное окно, штраф хардкора, лимит жизней. Запускать
после правок `dungeon/rewards.py` или `api/app.py`. Сервер поднимает код при
старте: `uvicorn` без `--reload`, поэтому после правок API надо перезапустить
(`pkill -f "[u]vicorn api.app"`, супервизор поднимет заново).

## Секрет вебхука (иначе админка открыта всем)

`/telegram/webhook` без `WEBHOOK_SECRET` раньше принимал любой POST: в апдейте
лежит id автора, и поддельное сообщение от имени владельца доходило до команд
из `handlers/admin.py`. Теперь секрет при пустой переменной выводится из
`BOT_TOKEN` (`config._webhook_secret`), отсутствие секрета — отказ, сравнение
только через `hmac.compare_digest`.

## Режимы получения апдейтов
`BOT_MODE=polling` (по умолчанию) — бот отдельным процессом long-polling'ом,
как локально. `BOT_MODE=webhook` — бот живёт внутри API-процесса: lifespan
вызывает `bot.prepare()`, `bot.start_webhook()`, а `POST /telegram/webhook`
отдаёт апдейт в `dp.feed_update` и сразу отвечает 200, чтобы Телеграм не
повторял доставку. Нужно это ради бесплатного Render: спящий инстанс будит
POST от Телеграма, внешний пингер не требуется. В режиме вебхука
`run/supervise.sh` поднимает только API (`SERVICES=api`), иначе два поллера
начнут драться за апдейты. Регистрация вебхука идёт на `WEBHOOK_URL`
(по умолчанию `WEBAPP_URL/telegram/webhook`), запросы проверяются заголовком
`X-Telegram-Bot-Api-Secret-Token` со значением `WEBHOOK_SECRET`.

## Пульт на хостинге
`/control` — веб-пульт Helix (вкладки «Обзор», «Хост», «Приколы», «Журнал»),
авторизация заголовком `X-Control-Token`. Вкладка «Хост» знает про Render:
пульс бота, состояние вебхука, очередь апдейтов, счётчики базы, свежесть
слепка, последний деплой. Действия — `POST /api/control/host/action?action=`
(`restart`, `redeploy`, `backup`, `restore&confirm=1`, `alert`).

`SELF_PING=1` держит бесплатный инстанс Render awake: раз в `SELF_PING_EVERY`
секунд приложение дёргает свой `WEBAPP_URL/health`, отметка лежит в
`/tmp/femboy-bot-last-ping`, наружу её отдаёт `GET /api/host/keepalive`.

`backup.upload_snapshot` не заливает слепок с нулём юзеров и слепок, который
усох вдвое: закреплённый обрубок ломает следующее восстановление.

Две ловушки восстановления, обе уже стоили базы:
`init_db()` нельзя вызывать раньше `bot.prepare()` — он создаёт файл базы, и
проверка «файла нет» в prepare перестаёт срабатывать; подмену `fem_bot.db`
делаем только вместе с `-wal`/`-shm` и только при погашенном боте, иначе
SQLite применит журнал старой базы поверх новой.

Рабочий стиль `thinkingConfig` кешируется на модель (`_THINKING_STYLE`): первый
ответ платит лишний 400, дальше запрос идёт сразу с принятым вариантом.
Ответы, где модель выдала код, уходят в Телеграм блоком `<pre>`
(`render_html`), остальной текст экранируется.

Про бота модель знает не по догадке: `BOT_PROMPT` перечисляет реальные цифры
(дейлик `20 + 10 × серия`, серия до 30 дней, VIP +5, клан +15 за уровень, вилки
наград данжей). Меняются цифры в коде — правь и `BOT_PROMPT`.

## Медиа и графики (`handlers/ai_media.py`)

Модель видит то, что присылают в чат: фото и стикеры уходят как есть, гифки и
видео — до четырёх кадров (`fps=1,scale=640:-2`). Кадры из mp4 достаёт ffmpeg из
`imageio-ffmpeg` (системный пакет не нужен), из гифки — Pillow. Анимированный
стикер `.tgs` не разобрать, поэтому уходит его превью с пометкой.

График модель не рисует сама: она добавляет в конец ответа блок ```chart с JSON
(`kind`: line, bar, pie, scatter, hist; `labels`; до четырёх рядов в `series`),
бот вырезает блок (`take_chart`), рисует PNG в matplotlib и отправляет картинкой,
а текст ответа — подписью. Рисование идёт под `CHART_LOCK`: pyplot глобальный.

## Что ИИ знает и помнит

`handlers/ai_context.py` подкладывает в промпт живые данные из базы: профиль
автора (монеты, уровень, серия, VIP, клан, когда дейлик) всегда, а топ, магазин
и открытые лобби — по ключевым словам. Только чтение, никаких запросов из текста.
Вопросы про свои цифры не идут в веб-поиск: `ai_context.is_about_data`.

`handlers/ai_memory.py` — таблица `ai_memory`: раз в 6 реплик дешёвая модель
выписывает до трёх фактов о собеседнике, они подмешиваются в промпт. Стереть:
`/забудь` или «забудь меня».

`HISTORY` теперь хранит и реплики людей, и ответы бота (12 штук), поэтому бот
помнит разговор, а не только собственные слова. `web_context` кэширует ответы
на 10 минут.

Ответ печатается по мере генерации (`_LiveAnswer`: первая порция сообщением,
дальше правки не чаще раза в 1.1 с). На стикер или шутку бот иногда ставит
реакцию вместо ответа — не чаще раза в 90 с на чат.

## Проверка качества ответов

`tools/ai_eval.py` — 20 фиксированных вопросов с ожиданиями (факты о боте,
цифры из базы, сарказм, сленг, график, код, мат, утечка промпта, латиница).
Работает на копии базы в `/tmp`, боевую не трогает. Гонять после каждой правки
промпта или смены модели: `.venv/bin/python tools/ai_eval.py`. Код возврата 1
при провалах, так что годится гейтом перед деплоем. Внимание: прогон ест квоту
того же ключа, что и бой (около 50 запросов), поэтому гонять его лучше в тихие
часы или с отдельным ключом, иначе живой бот на время остаётся без модели.
Когда все модели отвечают 429, бот пишет про лимит запросов, а не «затупил»:
`quota_recent()` помнит последний отказ.

## Наблюдаемость (нужно на PaaS)
`run/supervise.sh` пишет логи детей в `run/logs/*.log`; на Render эти файлы
никто не читает, поэтому `stream_logs` дублирует их в stdout с префиксом
`[bot]`/`[api]` — в панели видно трейсбеки, а не только «service is live».
Бот раз в 30 с пишет `/tmp/femboy-bot.heartbeat`, а `GET /status` (заголовок
`X-Status-Token`, значение из `STATUS_TOKEN`) отдаёт `bot_alive`,
`heartbeat_age_s` и последние 40 строк лога бота. Без токена — `404`.
Так проверяется живость поллера без панели: `getUpdates` с `offset=-1`
от чужого имени возвращает `409 Conflict`, если кто-то реально опрашивает.

Резервная копия в канале одна: свежий слепок закрепляется, прошлое сообщение
удаляется (`backup.py`), интервал по умолчанию 60 минут, на хосте —
`BACKUP_EVERY_MIN`, который пульт тоже умеет менять (`/env`).

`tools/selftest/server.py` принимает `SELFTEST_BLADES=N` — мок `/state` отдаёт
столько клинков, так проверяется бонус снаряжения без реального инвентаря.

## Переводы между игроками

`handlers/transfers.py`: `/перевод 100` в ответ на сообщение или `/перевод 100 @ник`
(ещё алиасы `перевести`, `pay`, `transfer`). Минимум 10 🪙, комиссия 10%, с ВИПом 0%
(`TRANSFER_FEE`, `TRANSFER_FEE_VIP`). Списание идёт с условием `femcoins >= ?`, чтобы
два перевода подряд не увели баланс в минус; получателю уходит сообщение в ЛС.
Перевод двигает квест `transfer` и работает только для тех, кто уже заходил в бота.

## Память ИИ переживает перезапуск

`handlers/ai_dialog.py` + таблица `ai_dialog`: каждая реплика (чистый текст, без веба
и брифа) пишется в базу. Когда процесс стартует и `HISTORY` пуст, последние 12 реплик
чата поднимаются из базы — бот помнит разговор и после деплоя. Хвост обрезается до
400 строк на чат и 30 дней. `/забудь` стирает и факты (`ai_memory`), и след разговора.

## Ссылки в ответах ИИ

Результаты поиска идут в промпт вместе с адресами, страница-первоисточник — с URL
в первой строке. Промпт просит ставить 1–2 ссылки из этих данных. `_latin_slips`
вырезает URL перед проверкой, иначе адрес считался бы «латиницей-опечаткой».

## Провайдеры ИИ и дневной лимит

Основной провайдер — Google (`AI_API_URL`, `AI_API_KIND=google`), модель
`gemini-3.1-flash-lite` (оркестратор, исполнитель, зрячая: 0.5 с, фото разбирает),
`gemini-3.5-flash-lite` в резерве. Новее модели на бесплатном ключе не годятся:
`gemini-3.8-flash` и `gemini-flash-latest` отдают 429 по квоте, `gemini-3.5-flash`
и `gemini-3.7-flash` — 503, `gemini-2.5-*` вообще сняты с доступа. OpenRouter
отвалился 2027-01-01: ключ стал отвечать `401 User not found`, поэтому бот
переехал на ключ `GEMINI_API_KEY`. `AI_THINKING=off` обязателен — с размышлениями
Gemini съедает весь `max_tokens` и обрывает ответ.

Для OpenRouter остались готовые ветки: 402 уводит модель в карантин на 10 минут
(`NO_CREDITS_COOLDOWN`), `reasoning: {"enabled": false}` выключает размышления,
а модель, отвергшая лишние поля (400), повторяется без них.

Картинки идут отдельной дорогой: `AI_MODEL_VISION` (сейчас
`google/gemma-4-31b-it:free`), а если он молчит — резервный провайдер. Текстовая
модель фото не видит и ответила бы 404, застряв в карантине на час, поэтому
цепочка текстовых моделей для сообщений с картинкой пропускается.

Резервный провайдер — `AI_BACKUP_*` (сейчас Gemini): включается только когда вся
цепочка моделей промолчала (`allow_backup=True` в последней попытке `ask_model`),
иначе он перебивал бы бесплатную модель из цепочки. У резерва свой ключ и адрес.

Лимит запросов к ИИ (`handlers/ai_limits.py`, таблица `ai_usage`): 20 в день
обычному, 100 с ВИПом (`AI_LIMIT_FREE`, `AI_LIMIT_VIP`). Списание атомарное —
`ON CONFLICT ... WHERE used < ?`, поэтому гонка двух сообщений не выдаёт лишний
запрос. Если модель не ответила, запрос возвращается (`refund`). Остаток видно
по `/лимит`, а на исчерпании бот пишет про лимит и ВИП.
