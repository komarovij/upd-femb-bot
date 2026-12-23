# AGENTS.md

Telegram Mini App dungeon crawler (`webapp/`) served by the FastAPI app in `api/`.

## Layout

- `webapp/index.html` – single page Mini App, loads `js/` in order: `core.js`, `dungeons.js`, `world.js`, `art.js`, `entities.js`, `game.js`.
- `webapp/js/core.js` – namespace `Core`: math helpers, fixed-step `Loop` (60 Hz, exposes `loop.fps`), camera with shake, particle pool, WebAudio `Sfx`.
- `webapp/js/dungeons.js` – dungeon palettes (`THEMES`), hero classes (`CLASSES`), ASCII room maps (`ROOMS`), boss definitions (`BOSSES`).
- `webapp/js/world.js` – tile grid parsing, collision (`moveBody`, `solidAt`), hazards.
- `webapp/js/art.js` – all procedural rendering: backdrop/parallax, cached room canvas, hero, enemies, bosses, projectiles, HUD fragments.
- `webapp/js/entities.js` – `Player`, `Enemy`, `Boss` (pattern state machine), `Projectile`.
- `webapp/js/game.js` – wiring: screens, run state, spawn helpers, touch/keyboard input, render pass, API calls.

## Conventions

- Rooms are arrays of equal-width strings, 40x14: `#` rock, `=` platform, `^` spikes, `d`/`f`/`s` enemy spawns, `P` player spawn, `D` door, `X` boss spawn, `B` bench, `|` column, `L` lantern. Floors sit on rows 11-13, so anything at row 10 stands on the ground; pits are floor columns left empty (falling out of the room costs a mask and respawns at the last safe tile).
- Room canvas is cached per `(dungeon, code, index)`; mutate visuals inside the cache builder, not per frame.
- No build step and no bundler: plain ES2020 scripts, `node --check` each file after edits.
- `window.__dbg` (`state`, `startRun`, `loadRoom`, `finishRun`, `togglePause`, `input`) exists for automated scene tests.

## Local checks

```bash
python -m uvicorn api.app:app --host 127.0.0.1 --port 8021   # serves /dungeon + /static
```

The Mini App needs a valid Telegram `initData` header (`X-Telegram-Init-Data`), so gameplay is usually exercised through a local stub page that fakes `Telegram.WebApp` and drives `window.__dbg`.
