/* world.js — комната из ASCII, коллизии по тайлам, платформы, шипы. */
(() => {
  "use strict";

  const TILE = Core.TILE;
  const SOLID = new Set(["#", "X"]);
  const PLATFORM = "=";
  const HAZARD = "^";

  function buildRoom(code, index) {
    const rows = Dungeons.ROOMS[code][index];
    const width = rows.reduce((m, r) => Math.max(m, r.length), 0);
    const height = rows.length;
    const grid = [];
    const decor = [];
    const spawns = { enemies: [], boss: null, player: null, door: null, bench: null };

    for (let y = 0; y < height; y += 1) {
      const row = new Array(width).fill(".");
      const src = rows[y] || "";
      for (let x = 0; x < width; x += 1) {
        const ch = src[x] || ".";
        if (ch === "P") spawns.player = { x, y };
        else if (ch === "D") spawns.door = { x, y };
        else if (ch === "B") spawns.bench = { x, y };
        else if (ch === "X") {
          spawns.boss = { x, y };
          row[x] = ".";
        } else if (ch === "L" || ch === "|") {
          decor.push({ x, y, kind: ch });
        } else if (ch === "d" || ch === "f" || ch === "s") {
          spawns.enemies.push({ x, y, kind: ch });
        } else if (ch === "#" || ch === "=" || ch === "^") {
          row[x] = ch;
        }
      }
      grid.push(row);
    }

    // Края комнаты — стены, чтобы нельзя было выйти за карту.
    for (let y = 0; y < height; y += 1) {
      grid[y][0] = "#";
      grid[y][width - 1] = "#";
    }

    const room = {
      code,
      index,
      grid,
      width,
      height,
      pixelW: width * TILE,
      pixelH: height * TILE,
      tile: TILE,
      decor,
      theme: Dungeons.THEMES[code],
      boss: null,
    };

    if (spawns.player) {
      room.playerSpawn = {
        x: (spawns.player.x + 0.5) * TILE,
        y: (spawns.player.y + 1) * TILE - 1,
      };
    } else {
      room.playerSpawn = { x: 2 * TILE, y: (height - 1) * TILE - 1 };
    }

    if (spawns.bench) {
      room.bench = {
        x: (spawns.bench.x + 0.5) * TILE,
        y: (spawns.bench.y + 1) * TILE,
      };
    }

    if (spawns.door) {
      room.door = {
        x: (spawns.door.x + 0.5) * TILE,
        y: (spawns.door.y + 1) * TILE,
        w: TILE * 0.9,
        h: TILE * 1.8,
      };
    }

    if (spawns.boss) {
      room.bossSpawn = {
        x: (spawns.boss.x + 0.5) * TILE,
        y: (spawns.boss.y + 1) * TILE - 1,
      };
    }

    const KIND_BY_CHAR = { d: "crawler", f: "flyer", s: "spitter" };
    room.enemySpawns = spawns.enemies.map((e) => ({
      kind: KIND_BY_CHAR[e.kind] || e.kind,
      x: (e.x + 0.5) * TILE,
      y: (e.y + 1) * TILE - 1,
    }));

    return room;
  }

  function tileAt(room, tx, ty) {
    if (ty < 0 || ty >= room.height) return ".";
    if (tx < 0 || tx >= room.width) return "#";
    return room.grid[ty][tx];
  }

  function solidAt(room, tx, ty) {
    return SOLID.has(tileAt(room, tx, ty));
  }

  function hazardAt(room, tx, ty) {
    return tileAt(room, tx, ty) === HAZARD;
  }

  function rectSolid(room, x, y, w, h) {
    const t = TILE;
    const x0 = Math.floor((x - w / 2) / t);
    const x1 = Math.floor((x + w / 2 - 0.001) / t);
    const y0 = Math.floor((y - h / 2) / t);
    const y1 = Math.floor((y + h / 2 - 0.001) / t);
    for (let ty = y0; ty <= y1; ty += 1) {
      for (let tx = x0; tx <= x1; tx += 1) {
        if (solidAt(room, tx, ty)) return true;
      }
    }
    return false;
  }

  function rectHazard(room, x, y, w, h) {
    const t = TILE;
    const x0 = Math.floor((x - w / 2) / t);
    const x1 = Math.floor((x + w / 2 - 0.001) / t);
    const y0 = Math.floor((y - h / 2) / t);
    const y1 = Math.floor((y + h / 2 - 0.001) / t);
    for (let ty = y0; ty <= y1; ty += 1) {
      for (let tx = x0; tx <= x1; tx += 1) {
        if (hazardAt(room, tx, ty)) return true;
      }
    }
    return false;
  }

  // Двигаем тело по осям отдельно и возвращаем, обо что стукнулись.
  function moveBody(room, body, dx, dy) {
    const hit = { left: false, right: false, up: false, down: false, platform: false };
    const t = TILE;

    if (dx !== 0) {
      body.x += dx;
      if (rectSolid(room, body.x, body.y, body.w, body.h)) {
        const step = dx > 0 ? 1 : -1;
        let guard = 0;
        while (rectSolid(room, body.x, body.y, body.w, body.h) && guard < 48) {
          body.x -= step;
          guard += 1;
        }
        hit[dx > 0 ? "right" : "left"] = true;
      }
    }

    if (dy !== 0) {
      const prevBottom = body.y + body.h / 2;
      body.y += dy;
      if (rectSolid(room, body.x, body.y, body.w, body.h)) {
        const step = dy > 0 ? 1 : -1;
        let guard = 0;
        while (rectSolid(room, body.x, body.y, body.w, body.h) && guard < 48) {
          body.y -= step;
          guard += 1;
        }
        hit[dy > 0 ? "down" : "up"] = true;
      } else if (dy > 0 && !body.dropThrough) {
        // Односторонние платформы: встаём на них, только падая сверху.
        const x0 = Math.floor((body.x - body.w / 2) / t);
        const x1 = Math.floor((body.x + body.w / 2 - 0.001) / t);
        const ty = Math.floor((body.y + body.h / 2) / t);
        for (let tx = x0; tx <= x1; tx += 1) {
          if (tileAt(room, tx, ty) === PLATFORM) {
            const top = ty * t;
            if (prevBottom <= top + 4) {
              body.y = top - body.h / 2;
              body.vy = 0;
              hit.down = true;
              hit.platform = true;
              break;
            }
          }
        }
      }
    }

    return hit;
  }

  function pointSolid(room, x, y) {
    return solidAt(room, Math.floor(x / TILE), Math.floor(y / TILE));
  }

  window.World = { buildRoom, tileAt, solidAt, hazardAt, rectSolid, rectHazard, moveBody, pointSolid, TILE };
})();
