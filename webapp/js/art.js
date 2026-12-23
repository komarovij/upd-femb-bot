/* art.js — пиксельная отрисовка: тайлы Stonecrypt, спрайты Cryptkin, HUD. */
(() => {
  "use strict";

  const T = Core.TILE;            // мировых единиц на тайл
  const RES = 2;                  // буферных пикселей на мировую единицу
  const ATLAS = 16;               // пикселей в тайле атласа
  const TILE_PX = T * RES;        // буферных пикселей на тайл
  const HERO_SP = 3;              // буферных пикселей на пиксель спрайта героя
  const BOSS_SP = 8;
  const FONT = '"Pixelify Sans", "Trebuchet MS", monospace';

  const SOLID = new Set(["#", "X"]);

  /* ------------------------------------------------------------ утилиты */
  function withAlpha(hex, alpha) {
    const h = hex.replace("#", "");
    const n = parseInt(h.length === 3 ? h.split("").map((c) => c + c).join("") : h, 16);
    const r = (n >> 16) & 255;
    const g = (n >> 8) & 255;
    const b = n & 255;
    return `rgba(${r}, ${g}, ${b}, ${alpha})`;
  }

  function mixHex(a, b, t) {
    const pa = parseInt(a.replace("#", ""), 16);
    const pb = parseInt(b.replace("#", ""), 16);
    const r = Math.round(((pa >> 16) & 255) * (1 - t) + ((pb >> 16) & 255) * t);
    const g = Math.round(((pa >> 8) & 255) * (1 - t) + ((pb >> 8) & 255) * t);
    const bl = Math.round((pa & 255) * (1 - t) + (pb & 255) * t);
    return `rgb(${r}, ${g}, ${bl})`;
  }

  function hash(x, y) {
    const n = Math.sin(x * 127.1 + y * 311.7) * 43758.5453;
    return n - Math.floor(n);
  }

  function rect(ctx, x, y, w, h, color) {
    ctx.fillStyle = color;
    ctx.fillRect(Math.round(x), Math.round(y), Math.max(1, Math.round(w)), Math.max(1, Math.round(h)));
  }

  /* --------------------------------------------------------- автотайлы */
  function solidAt(room, tx, ty) {
    if (!room.grid[ty]) return true;
    const ch = room.grid[ty][tx];
    if (ch === undefined) return true;
    return SOLID.has(ch);
  }

  function wallKey(room, tx, ty) {
    const flags = [
      solidAt(room, tx, ty - 1),
      solidAt(room, tx + 1, ty - 1),
      solidAt(room, tx + 1, ty),
      solidAt(room, tx + 1, ty + 1),
      solidAt(room, tx, ty + 1),
      solidAt(room, tx - 1, ty + 1),
      solidAt(room, tx - 1, ty),
      solidAt(room, tx - 1, ty - 1),
    ];
    return flags.map((v) => (v ? "1" : "0")).join("");
  }

  const roomCache = new Map();

  function blit(ctx, img, sx, sy, dx, dy, size) {
    ctx.drawImage(img, sx * ATLAS, sy * ATLAS, ATLAS, ATLAS, dx, dy, size, size);
  }

  function paintSpikes(c, tx, ty, theme) {
    const size = TILE_PX;
    const x = tx * size;
    const y = ty * size;
    const step = size / 4;
    for (let i = 0; i < 4; i += 1) {
      const bx = x + i * step + step / 2;
      for (let row = 0; row < 3; row += 1) {
        const w = Math.max(1, step - row * 2);
        rect(c, bx - w / 2, y + size - (row + 1) * (size / 6), w, size / 6,
          row === 0 ? theme.accent : theme.rim);
      }
    }
    rect(c, x, y + size - 2, size, 2, withAlpha(theme.accent, 0.5));
  }

  function paintRoom(c, room, theme) {
    const img = Assets.img.tiles;
    const size = TILE_PX;
    const width = room.width;
    const height = room.height;

    if (img) {
      const darkTiles = Tiles.EXTRA.dark || [];
      for (let ty = 0; ty < height; ty += 1) {
        for (let tx = 0; tx < width; tx += 1) {
          const ch = room.grid[ty][tx];
          if (SOLID.has(ch) || ch === "^" || !darkTiles.length) continue;
          const cell = darkTiles[hash(tx, ty) > 0.5 ? 1 % darkTiles.length : 0];
          blit(c, img, cell[0], cell[1], tx * size, ty * size, size);
          rect(c, tx * size, ty * size, size, size, "rgba(4, 6, 11, 0.38)");
          // тень под потолком: отделяет кладку от играбельной зоны
          if (ty > 0 && SOLID.has(room.grid[ty - 1][tx])) {
            rect(c, tx * size, ty * size, size, 6, "rgba(2, 3, 7, 0.6)");
            rect(c, tx * size, ty * size + 6, size, 3, "rgba(2, 3, 7, 0.3)");
          }
          if (hash(tx * 5, ty * 3) > 0.88) {
            rect(c, tx * size + size * 0.35, ty * size + size * 0.4, size * 0.12, size * 0.45, "rgba(6, 9, 15, 0.5)");
          }
        }
      }
    }

    for (let ty = 0; ty < height; ty += 1) {
      for (let tx = 0; tx < width; tx += 1) {
        const ch = room.grid[ty][tx];
        if (SOLID.has(ch) && img) {
          const cell = Tiles.WALL[wallKey(room, tx, ty)] || Tiles.WALL["11111111"] || [0, 0];
          blit(c, img, cell[0], cell[1], tx * size, ty * size, size);
        } else if (ch === "=") {
          if (img) {
            const cell = Tiles.FLOOR.flag_a;
            blit(c, img, cell[0], cell[1], tx * size, ty * size, size);
          }
          rect(c, tx * size, ty * size + size - 3, size, 3, withAlpha(theme.rock[1], 0.9));
        } else if (ch === "^") {
          paintSpikes(c, tx, ty, theme);
        }
      }
    }

    // шахты: пустые колонки пола уходят в темноту
    let floorRow = height - 1;
    for (let ty = 0; ty < height; ty += 1) {
      let solid = 0;
      for (let tx = 0; tx < width; tx += 1) {
        if (SOLID.has(room.grid[ty][tx])) solid += 1;
      }
      if (solid > width * 0.3) {
        floorRow = ty;
        break;
      }
    }
    for (let tx = 0; tx < width; tx += 1) {
      if (SOLID.has(room.grid[floorRow][tx])) continue;
      const top = floorRow * size;
      const deep = TILE_PX * (height - floorRow);
      rect(c, tx * size, top, size, deep, "#04060a");
      rect(c, tx * size, top, size, 3, withAlpha(theme.rim, 0.35));
      if (SOLID.has(room.grid[floorRow][tx - 1])) {
        rect(c, tx * size, top, 2, deep, withAlpha(theme.rim, 0.25));
      }
      if (SOLID.has(room.grid[floorRow][tx + 1])) {
        rect(c, tx * size + size - 2, top, 2, deep, withAlpha(theme.rim, 0.25));
      }
    }

    // реквизит: создаёт «обжитость» комнаты
    if (Assets.img.props) {
      const props = ["skull", "pot", "crate", "barrel"];
      for (let tx = 1; tx < width - 1; tx += 1) {
        const r = hash(tx * 3 + 1, room.index * 7 + room.code.charCodeAt(0));
        if (r > 0.14) continue;
        let row = -1;
        for (let ty = 1; ty < height; ty += 1) {
          if (SOLID.has(room.grid[ty][tx]) && !SOLID.has(room.grid[ty - 1][tx])) {
            row = ty;
            break;
          }
        }
        if (row < 0) continue;
        const cell = Tiles.PROPS[props[Math.floor(r * 57) % props.length]];
        if (!cell) continue;
        blit(c, Assets.img.props, cell[0], cell[1], tx * size, row * size - size, size);
      }
    }

    if (Assets.img.torch) {
      room.decor.forEach((d) => {
        if (d.kind !== "L") return;
        blit(c, Assets.img.torch, 0, 0, d.x * size, d.y * size, size);
      });
    }

    if (room.bench && Assets.img.props) {
      const cell = Tiles.PROPS.crate;
      const bx = room.bench.x - size / 2;
      const by = room.bench.y - size;
      blit(c, Assets.img.props, cell[0], cell[1], bx, by, size);
      rect(c, bx, by, size, 4, withAlpha(theme.accent, 0.35));
    }

    if (room.door && Assets.img.door) {
      c.drawImage(Assets.img.door, 0, 0, ATLAS, ATLAS,
        room.door.x - size / 2, room.door.y - size * 2, size, size * 2);
    }
  }

  function roomCanvas(room) {
    const key = `${room.code}:${room.index}`;
    const cached = roomCache.get(key);
    if (cached) return cached;

    const canvas = document.createElement("canvas");
    canvas.width = room.pixelW * RES;
    canvas.height = room.pixelH * RES;
    const c = canvas.getContext("2d");
    c.imageSmoothingEnabled = false;

    const theme = room.theme;
    paintRoom(c, room, theme);

    // камень перекрашивается под палитру данжа: только там, где есть пиксели
    c.globalCompositeOperation = "source-atop";
    c.fillStyle = withAlpha(theme.rim, 0.32);
    c.fillRect(0, 0, canvas.width, canvas.height);
    c.globalCompositeOperation = "source-over";

    roomCache.set(key, canvas);
    return canvas;
  }

  /* ----------------------------------------------------------- задник */
  const layerCache = new Map();

  function backdropLayer(theme, kind) {
    const key = `${theme.name}:${kind}`;
    const cached = layerCache.get(key);
    if (cached) return cached;

    const w = kind === "far" ? 120 : 96;
    const h = kind === "far" ? 160 : 120;
    const canvas = document.createElement("canvas");
    canvas.width = w;
    canvas.height = h;
    const c = canvas.getContext("2d");
    const base = kind === "far" ? theme.sky[1] : theme.rock[1];

    if (kind === "far") {
      // дальний ряд скал: силуэт с рваной кромкой
      for (let x = 0; x < w; x += 1) {
        const top = Math.round(h * 0.35 - Math.sin(x * 0.21) * 10 - hash(x, 3) * 16);
        c.fillStyle = mixHex(base, theme.rock[0], 0.5);
        c.fillRect(x, top, 1, h - top);
      }
      for (let x = 0; x < w; x += 1) {
        const top = Math.round(h * 0.62 - Math.cos(x * 0.13) * 12 - hash(x, 9) * 10);
        c.fillStyle = mixHex(base, "#000000", 0.25);
        c.fillRect(x, top, 1, h - top);
      }
    } else {
      // ближние колонны
      for (let i = 0; i < 2; i += 1) {
        const x = Math.round(10 + i * 48 + hash(i, 7) * 8);
        const top = Math.round(-14 + hash(i, 11) * 10);
        rect(c, x, top, 18, h - top, mixHex(base, "#000000", 0.42));
        rect(c, x + 2, top, 3, h - top, withAlpha(theme.rim, 0.22));
        rect(c, x + 13, top, 3, h - top, withAlpha(theme.rim, 0.14));
        rect(c, x - 5, top, 28, 6, mixHex(base, "#000000", 0.28));
        rect(c, x - 5, top + h * 0.42, 28, 6, mixHex(base, "#000000", 0.22));
        rect(c, x - 5, top + h * 0.78, 28, 6, mixHex(base, "#000000", 0.18));
      }
    }
    layerCache.set(key, canvas);
    return canvas;
  }

  function backdrop(ctx, view, theme, camX, camY, time, seed) {
    const wBuf = view.wBuf;
    const hBuf = view.hBuf;
    rect(ctx, 0, 0, wBuf, hBuf, theme.sky[0]);

    const far = backdropLayer(theme, "far");
    const mid = backdropLayer(theme, "mid");
    const scale = 2;

    ctx.imageSmoothingEnabled = false;
    const layers = [
      { img: far, px: 0.12, py: 0.18, ox: 0, oy: 0 },
      { img: mid, px: 0.3, py: 0.4, ox: seed * 13, oy: 7 },
    ];
    layers.forEach((layer) => {
      const lw = layer.img.width * scale;
      const lh = layer.img.height * scale;
      const startX = -(((camX * layer.px + layer.ox) % lw) + lw) % lw;
      const startY = -(((camY * layer.py + layer.oy) % lh) + lh) % lh;
      for (let x = startX; x < wBuf; x += lw) {
        for (let y = startY; y < hBuf; y += lh) {
          ctx.drawImage(layer.img, Math.round(x), Math.round(y), lw, lh);
        }
      }
    });

    // туман: дизеринг вместо градиента
    for (let band = 0; band < 3; band += 1) {
      const y = Math.round(hBuf * (0.35 + band * 0.17) + Math.sin(time * 0.4 + band) * 4);
      const drift = (camX * (0.06 + band * 0.03) + time * 6) % 8;
      for (let x = -8; x < wBuf; x += 4) {
        if (Math.floor((x + drift) / 4) % 2 !== 0) continue;
        rect(ctx, x, y, 4, 2, withAlpha(theme.fog, 0.06 + band * 0.02));
      }
    }
    void camY;
  }

  /* ------------------------------------------------------------ герой */
  const SHEET = { frame: 16, rows: { idle: 0, walk: 1, attack: 2, hurt: 3, death: 4 } };
  const FPS = { idle: 5, walk: 8, attack: 10, hurt: 8, death: 7 };

  function animFrame(time, fps, count, once) {
    const f = Math.floor(time * fps);
    return once ? Math.min(count - 1, f) : f % count;
  }

  function drawSheet(ctx, sheet, row, frame, x, y, sp, flip) {
    const size = SHEET.frame * sp;
    ctx.save();
    ctx.translate(Math.round(x), Math.round(y));
    if (flip) ctx.scale(-1, 1);
    ctx.imageSmoothingEnabled = false;
    ctx.drawImage(sheet, frame * SHEET.frame, row * SHEET.frame, SHEET.frame, SHEET.frame,
      -size / 2, -size, size, size);
    ctx.restore();
  }

  function heroState(player) {
    if (player.dead) return "death";
    if (player.hurtFlash > 0.18) return "hurt";
    if (player.attackTimer > 0) return "attack";
    if (Math.abs(player.vx) > 6 && player.grounded) return "walk";
    return "idle";
  }

  function drawHero(ctx, player, hero, time) {
    const sheet = Assets.sprite("knight", "hero");
    const state = heroState(player);
    const row = SHEET.rows[state];
    const count = state === "hurt" ? 2 : 4;
    const frame = animFrame(time, FPS[state], count, state === "death" || state === "hurt");
    drawSheet(ctx, sheet, row, frame, player.x, player.y + player.h / 2, HERO_SP, player.facing < 0);
    void hero;
  }

  function drawSlash(ctx, player) {
    const slash = player.slash;
    if (!slash || player.attackTimer <= 0) return;
    const t = 1 - player.attackTimer / player.attackDuration;
    ctx.globalCompositeOperation = "lighter";
    for (let i = 0; i < 6; i += 1) {
      const p = t * 1.6 - i * 0.12;
      if (p < 0 || p > 1) continue;
      const spread = (p - 0.5) * 2;
      const x = slash.x + (slash.dir === "side" ? spread * slash.w * 0.5 : 0);
      const y = slash.y + (slash.dir === "side" ? spread * slash.h * 0.18 : spread * slash.h * 0.5);
      rect(ctx, x - 1, y - 2, 2, 4, withAlpha("#eaf2ff", 0.85 - i * 0.13));
    }
    ctx.globalCompositeOperation = "source-over";
  }

  /* ------------------------------------------------------------ враги */
  const ENEMY_RAMP = { crawler: "crawler", flyer: "flyer", spitter: "spitter" };

  function drawEnemy(ctx, enemy, theme, time) {
    const sheet = Assets.sprite("slime", ENEMY_RAMP[enemy.kind] || "crawler");
    const moving = Math.abs(enemy.vx) > 4 || enemy.kind === "crawler";
    const state = enemy.dying ? "death" : enemy.flash > 0 ? "hurt" : moving ? "walk" : "idle";
    const row = SHEET.rows[state];
    const count = state === "hurt" ? 2 : 4;
    const frame = animFrame(time + enemy.phase, FPS[state], count, state === "death");
    const sp = enemy.kind === "spitter" ? 3 : 2;
    const bob = enemy.kind === "flyer" ? Math.sin(time * 4 + enemy.phase) * 2 : 0;
    drawSheet(ctx, sheet, row, frame, enemy.x, enemy.y + enemy.h / 2 + bob, sp, enemy.facing > 0);

    if (enemy.flash > 0) {
      ctx.globalCompositeOperation = "lighter";
      ctx.globalAlpha = Core.clamp(enemy.flash * 4, 0, 0.8);
      rect(ctx, enemy.x - 6, enemy.y - 6, 12, 12, "#ffffff");
      ctx.globalAlpha = 1;
      ctx.globalCompositeOperation = "source-over";
    }
    void theme;
  }

  /* ------------------------------------------------------------- босс */
  const BOSS_RAMP = { E: "bossE", D: "bossD", C: "bossC", B: "bossB", A: "bossA" };

  const CROWN_ART = [
    "#...#...#",
    "##..###..#",
    "###########",
    ".#########.",
  ];

  function drawBoss(ctx, boss, code, theme, time) {
    const enraged = boss.hp / boss.maxHp < 0.5;
    const sheet = Assets.sprite("slime", enraged ? BOSS_RAMP[code] || "boss" : "boss");
    const state = boss.dying ? "death" : boss.flash > 0 ? "hurt" : boss.state === "action" ? "attack" : "walk";
    const row = SHEET.rows[state];
    const count = state === "hurt" ? 2 : 4;
    const frame = animFrame(time, FPS[state], count, state === "death");
    const size = SHEET.frame * BOSS_SP;

    ctx.globalAlpha = 0.35;
    rect(ctx, boss.x - size * 0.3, boss.y + boss.h / 2 - 3, size * 0.6, 4, "#000000");
    ctx.globalAlpha = 1;

    drawSheet(ctx, sheet, row, frame, boss.x, boss.y + boss.h / 2, BOSS_SP, boss.facing > 0);

    const crownPx = 4;
    const crownColor = enraged ? theme.accent : withAlpha(theme.rim, 0.9);
    CROWN_ART.forEach((line, cy) => {
      for (let cx = 0; cx < line.length; cx += 1) {
        if (line[cx] === ".") continue;
        rect(ctx, boss.x - (line.length * crownPx) / 2 + cx * crownPx,
          boss.y - boss.h / 2 - 12 + cy * crownPx, crownPx, crownPx, crownColor);
      }
    });

    if (boss.telegraph > 0) {
      const r = size * 0.42;
      ctx.globalAlpha = 0.5 + Math.sin(time * 24) * 0.2;
      for (let a = 0; a < 36; a += 1) {
        const ang = (a / 36) * Math.PI * 2;
        rect(ctx, boss.x + Math.cos(ang) * r, boss.y + Math.sin(ang) * r * 0.55, 2, 2, theme.accent);
      }
      ctx.globalAlpha = 1;
    }
  }

  function drawBossBar(ctx, boss, theme, view, name) {
    const w = Math.round(view.wBuf * 0.52);
    const x = Math.round((view.wBuf - w) / 2);
    const y = view.portrait ? Math.round(view.hBuf * 0.06) : Math.round(view.hBuf * 0.08);
    const h = 8;
    rect(ctx, x - 2, y - 2, w + 4, h + 4, withAlpha("#05070c", 0.85));
    rect(ctx, x, y, w, h, withAlpha(theme.rock[1], 0.9));
    const pct = Core.clamp(boss.hp / boss.maxHp, 0, 1);
    rect(ctx, x, y, Math.round(w * pct), h, theme.accent);
    rect(ctx, x, y, Math.round(w * pct), 2, withAlpha("#ffffff", 0.35));

    ctx.font = `16px ${FONT}`;
    ctx.textAlign = "center";
    ctx.fillStyle = withAlpha(theme.fog, 0.9);
    ctx.fillText(name.toUpperCase(), view.wBuf / 2, y - 6);
    ctx.textAlign = "left";
  }

  /* --------------------------------------------------------- снаряды */
  function drawProjectile(ctx, pr, theme, time) {
    const px = Math.max(2, Math.round(pr.r * 0.5));
    const color = pr.color || "#ffffff";
    ctx.globalCompositeOperation = "lighter";
    rect(ctx, pr.x - px / 2, pr.y - px / 2, px, px, color);
    rect(ctx, pr.x - px, pr.y - px / 4, px / 2, px / 2, withAlpha(color, 0.5));
    rect(ctx, pr.x + px / 2, pr.y - px / 4, px / 2, px / 2, withAlpha(color, 0.5));
    ctx.globalCompositeOperation = "source-over";
    void theme;
    void time;
  }

  function drawParticle(ctx, p) {
    const px = Math.max(1, Math.round(p.size * 0.6));
    rect(ctx, p.x, p.y, px, px, withAlpha(p.color, Core.clamp(p.life / p.maxLife, 0, 1)));
  }

  /* ------------------------------------------------------------- HUD */
  const MASK_ART = [
    "..#####..",
    ".#######.",
    "##.....##",
    "#.##.##.#",
    "#.##.##.#",
    "##.....##",
    ".#.###.#.",
    ".#######.",
    "..#####..",
  ];

  const VESSEL_ART = [
    "..####..",
    ".#....#.",
    ".#....#.",
    "########",
    "#......#",
    "#......#",
    "#......#",
    "#......#",
    "########",
    ".#....#.",
    ".#....#.",
    "..####..",
  ];

  function drawPixels(ctx, art, x, y, px, color, hole) {
    for (let row = 0; row < art.length; row += 1) {
      const line = art[row];
      for (let col = 0; col < line.length; col += 1) {
        if (line[col] === ".") continue;
        rect(ctx, x + col * px, y + row * px, px, px, line[col] === "#" ? color : hole);
      }
    }
  }

  function drawMasks(ctx, x, y, hp, max, hero, time, theme) {
    const px = 3;
    const step = MASK_ART[0].length * px + 4;
    for (let i = 0; i < max; i += 1) {
      const mx = x + i * step;
      if (i < hp) {
        drawPixels(ctx, MASK_ART, mx, y, px, theme ? mixHex("#ffffff", theme.accent, 0.35) : "#ffffff", "#0a0e16");
        rect(ctx, mx, y, MASK_ART[0].length * px, px, withAlpha(theme ? theme.rim : "#8fa0bb", 0.5));
      } else {
        ctx.globalAlpha = 0.35;
        drawPixels(ctx, MASK_ART, mx, y, px, "#2b3446", "#111722");
        ctx.globalAlpha = 1;
      }
    }
    void hero;
    void time;
  }

  function drawSoul(ctx, x, y, soul, max, hero, time, theme) {
    const px = 3;
    const w = VESSEL_ART[0].length;
    const h = VESSEL_ART.length;
    const accent = theme ? theme.accent : "#6fd7ff";
    drawPixels(ctx, VESSEL_ART, x, y, px, withAlpha("#e8f2ff", 0.9), "#05070c");

    const pct = Core.clamp(soul / max, 0, 1);
    const innerH = Math.round((h - 4) * pct);
    for (let row = h - 3; row > h - 3 - innerH; row -= 1) {
      rect(ctx, x + 2 * px, y + row * px, (w - 4) * px, px, withAlpha(accent, 0.85));
    }
    void hero;
    void time;
  }

  /* --------------------------------------------------------- оверлеи */
  function vignette(ctx, view, theme) {
    const step = 4;
    const w = view.wBuf;
    const h = view.hBuf;
    for (let x = 0; x < w; x += step) {
      for (let y = 0; y < h; y += step) {
        const dx = Math.abs(x - w / 2) / (w / 2);
        const dy = Math.abs(y - h / 2) / (h / 2);
        const d = Math.max(dx, dy);
        if (d < 0.7) continue;
        const a = Math.min(0.5, (d - 0.7) * 1.6);
        rect(ctx, x, y, step, step, withAlpha("#03040a", a));
      }
    }
    void theme;
  }

  window.Art = {
    RES,
    TILE_PX,
    withAlpha,
    rect,
    backdrop,
    roomCanvas,
    drawHero,
    drawSlash,
    drawEnemy,
    drawBoss,
    drawBossBar,
    drawProjectile,
    drawParticle,
    drawMasks,
    drawSoul,
    vignette,
  };
})();
