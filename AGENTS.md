# AGENTS.md

Telegram Mini App dungeon crawler (`webapp/`) served by the FastAPI app in `api/`.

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

- Rooms are arrays of equal-width strings, 40x14: `#` rock, `=` platform, `^` spikes, `d`/`f`/`s` enemy spawns, `P` player spawn, `D` door, `X` boss spawn, `B` bench, `|` column, `L` lantern. Floors sit on rows 11-13, so anything at row 10 stands on the ground; pits are floor columns left empty (falling out of the room costs a mask and respawns at the last safe tile).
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
- `harness.js` — `window.__H`: `step`, `hold/release`, `startDungeon`, `shot`, `finish`; валит прогон при ошибке JS.
- `checks.js` — инварианты кадра (`window.__CHECKS`): конечность чисел, границы комнаты, центр в камне, камера, hp/скорости в диапазоне; первое нарушение каждого вида попадает в отчёт.
- `bot.js` — политика: прыжки через ямы и шипы (сканирует все ряды тела), воздушный рывок, атака/заклинание, фокус-хил, погоня за живым боссом и выход к двери после смерти босса, возврат в комнату при застревании.
- `run.py` поднимает сервер и браузер (свой `--user-data-dir` на прогон), ждёт отчёт, повторяет упавший сценарий, собирает `REPORT.md` и `report.html`.

Текущий прогон: все пять данжей (E, D, C, B, A) закрываются, 0 смертей, 0 ошибок JS, 0 нарушений инвариантов на портрете и ландшафте; отчёты — `tools/selftest/REPORT.md`, `report.html`, кадры — `tools/selftest/shots/<tag>/`.

Автотест нашёл и закрыл пять багов: герой проседал сквозь пол при отбрасывании у края ямы; улетал за потолок, карабкаясь по стене; по шипам можно было ходить без урона; раненый герой падал сквозь бездну до конца неуязвимости; враг, сбитый в яму, летел вниз бесконечно.

## Local checks

```bash
python -m uvicorn api.app:app --host 127.0.0.1 --port 8021   # serves /dungeon + /static
```

The Mini App needs a valid Telegram `initData` header (`X-Telegram-Init-Data`), so gameplay is usually exercised through a local stub page that fakes `Telegram.WebApp` and drives `window.__dbg`.
