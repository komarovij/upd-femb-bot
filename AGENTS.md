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
- `window.__dbg` (`state`, `startRun`, `loadRoom`, `finishRun`, `togglePause`, `respawn`, `input`, `step`, `draw`) exists for automated scene tests: `step(n)` прокручивает n кадров логики без отрисовки, `draw()` рисует один кадр.

## Отчёт по задаче

Крупный заход заканчивается статической страницей в `showcase/`: скриншоты «до и после», сцены в портрете и ландшафте, список изменений, лицензии ассетов и незакрытые пункты. Открывается как `python3 -m http.server 12001 --directory showcase`; как переснять кадры — в `showcase/README.md`.

## Автотест данжей (`tools/selftest`)

Бот сам проходит каждый данж от первой комнаты до босса — это и есть «эмуляция данжа»: headless Chromium открывает мини-апп, бот жмёт виртуальные кнопки через `window.__dbg`, прокручивает кадры синхронно (`dbg().step`) и пишет отчёт.

```bash
python3 tools/selftest/run.py                                        # портрет 390x844 → tools/selftest/REPORT.md
python3 tools/selftest/run.py --size 1440x900 --tag pc --report REPORT-pc.md   # ПК-раскладка
```

- `server.py` подделывает `Telegram.WebApp` и `/api/dungeon/state`, отдаёт `webapp/`, принимает отчёт на `/result` и кадры на `/shot`.
- `bot.js` — сам бот: прыжки через ямы, воздушный рывок, атаки/заклинания, фокус-хил, погоня за боссом, возврат в комнату, если застрял.
- `run.py` поднимает сервер и браузер, ждёт `results/latest.json`, собирает `REPORT.md`.
- `?diag=pit|stuck|boss|walk|seq` в `bot.js` — точечные пробы физики и боя для отладки, `diag=<A-E>` — прогон одной сцены.

Текущий прогон: все пять данжей (E, D, C, B, A) проходятся до босса и босс убивается, 0 смертей, 0 ошибок JS. Отчёты — `tools/selftest/REPORT.md` и `REPORT-pc.md`, кадры комнат — `tools/selftest/shots/`.

Автотест нашёл и закрыл два бага физики (см. `webapp/js/entities.js`): герой проседал сквозь пол, если его вбивало в тайлы отбрасыванием у края ямы, и улетал за потолок комнаты, карабкаясь по стене, после чего дверь уже не срабатывала.

## Local checks

```bash
python -m uvicorn api.app:app --host 127.0.0.1 --port 8021   # serves /dungeon + /static
```

The Mini App needs a valid Telegram `initData` header (`X-Telegram-Init-Data`), so gameplay is usually exercised through a local stub page that fakes `Telegram.WebApp` and drives `window.__dbg`.
