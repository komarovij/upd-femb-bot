/* world.js — комната из ASCII, коллизии по тайлам, платформы, шипы. */
(() => {
  "use strict";

  const TILE = Core.TILE;
  const SOLID = new Set(["#", "X"]);
  const PLATFORM = "=";
  // ^ шипы на полу, v шипы с потолка, ~ кислотный разлив
  const HAZARDS = new Set(["^", "v", "~"]);

  function buildRoom(code, index) {
    const rows = Dungeons.ROOMS[code][index];
    const width = rows.reduce((m, r) => Math.max(m, r.length), 0);
    const height = rows.length;
    const grid = [];
    const decor = [];
    const spawns = { enemies: [], boss: null, player: null, door: null, bench: null };
    const crushers = [];
    const movers = [];
    let gate = null;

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
        } else if ("L|TKSRU".includes(ch) && ch !== "") {
          decor.push({ x, y, kind: ch });
        } else if ("dfshbw".includes(ch) && ch !== "" && ch !== ".") {
          spawns.enemies.push({ x, y, kind: ch });
        } else if (ch === "C") {
          crushers.push({ x, y });
        } else if (ch === "M") {
          movers.push({ x, y, axis: "x" });
        } else if (ch === "V") {
          movers.push({ x, y, axis: "y" });
        } else if (ch === "G") {
          gate = { x, y };
        } else if (ch === "#" || ch === "=" || HAZARDS.has(ch)) {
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

    const KIND_BY_CHAR = {
      d: "crawler",
      f: "flyer",
      s: "spitter",
      h: "charger",
      b: "bomber",
      w: "weaver",
    };
    room.enemySpawns = spawns.enemies.map((e) => ({
      kind: KIND_BY_CHAR[e.kind] || e.kind,
      x: (e.x + 0.5) * TILE,
      y: (e.y + 1) * TILE - 1,
    }));

    room.crushers = crushers.map((c) => {
      let floor = c.y + 1;
      while (floor < height - 1 && !SOLID.has(grid[floor][c.x])) floor += 1;
      return {
        x: (c.x + 0.5) * TILE,
        w: TILE * 2,
        h: TILE * 1.4,
        topY: c.y * TILE,
        bottomY: floor * TILE,
        phase: (c.x * 0.37) % 1,
      };
    });

    room.movers = movers.map((m) => {
      const span = m.axis === "x" ? 4 : 3;
      return {
        x: (m.x + 1.5) * TILE,
        y: m.y * TILE,
        ox: (m.x + 1.5) * TILE,
        oy: m.y * TILE,
        w: TILE * 3,
        h: 10,
        axis: m.axis,
        range: TILE * span,
        speed: 48,
        t: (m.x * 0.5 + m.y * 0.25) % (Math.PI * 2),
      };
    });

    if (gate) {
      room.gate = {
        x: (gate.x + 0.5) * TILE,
        y: (gate.y + 1) * TILE,
        w: TILE * 0.8,
        h: TILE * 3,
        active: false,
      };
    }

    return room;
  }

  function tileAt(room, tx, ty) {
    if (ty < 0 || ty >= room.height) return ".";
    if (tx < 0 || tx >= room.width) return "#";
    return room.grid[ty][tx];
  }

  function solidAt(room, tx, ty) {
    if (SOLID.has(tileAt(room, tx, ty))) return true;
    // закрытые ворота арены держат и героя, и врагов
    const gate = room.gate;
    if (!gate || !gate.active) return false;
    const px = (tx + 0.5) * TILE;
    const py = (ty + 0.5) * TILE;
    return Math.abs(px - gate.x) < gate.w / 2 && Math.abs(py - gate.y) < gate.h / 2;
  }

  function hazardAt(room, tx, ty) {
    return HAZARDS.has(tileAt(room, tx, ty));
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
