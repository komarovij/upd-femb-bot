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

  function paintCeilingSpikes(c, tx, ty, theme) {
    const size = TILE_PX;
    const x = tx * size;
    const y = ty * size;
    const step = size / 4;
    for (let i = 0; i < 4; i += 1) {
      const bx = x + i * step + step / 2;
      for (let row = 0; row < 3; row += 1) {
        const w = Math.max(1, step - row * 2);
        rect(c, bx - w / 2, y + row * (size / 6), w, size / 6, row === 0 ? theme.accent : theme.rim);
      }
    }
    rect(c, x, y, size, 2, withAlpha(theme.accent, 0.5));
  }

  function paintLiquid(c, tx, ty, theme, seed) {
    const size = TILE_PX;
    const x = tx * size;
    const y = ty * size;
    const top = y + 3 + Math.round(Math.sin(seed * 1.7) * 2);
    rect(c, x, top, size, size - (top - y), withAlpha(theme.rim, 0.55));
    rect(c, x, top, size, 4, withAlpha(theme.accent, 0.75));
    rect(c, x, top + 6, size, 2, withAlpha(theme.accent, 0.25));
    if (hash(seed, 7) > 0.55) {
      rect(c, x + 5, top + 9, 3, 2, withAlpha(theme.accent, 0.5));
      rect(c, x + 13, top + 14, 2, 2, withAlpha(theme.accent, 0.35));
    }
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
          // платформа уходит в цвет породы, иначе серый тайл спорит с палитрой зала
          rect(c, tx * size, ty * size, size, size, withAlpha(theme.rock[1], 0.34));
          rect(c, tx * size, ty * size, size, 2, withAlpha(theme.accent, 0.4));
          rect(c, tx * size, ty * size + size - 3, size, 3, withAlpha(theme.rock[0], 0.9));
        } else if (ch === "^") {
          paintSpikes(c, tx, ty, theme);
        } else if (ch === "v") {
          paintCeilingSpikes(c, tx, ty, theme);
        } else if (ch === "~") {
          paintLiquid(c, tx, ty, theme, tx);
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

    paintBackdrop(c, room, theme);
    paintMotif(c, room, theme);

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

  /* Мотив данжа: знамёна, корни, кристаллы, цепи, арки — в пустоте комнаты. */
  /* Дальний план: пилястры, аркада под потолком и дымка у пола.
   * Без него стены читаются как плоская заливка, и зал кажется пустым. */
  function paintBackdrop(c, room, theme) {
    const size = TILE_PX;
    const w = room.width;
    const h = room.height;
    const px = w * size;
    const py = h * size;

    // пилястры: вертикальные полосы через каждые 6 тайлов
    for (let tx = 3; tx < w - 1; tx += 6) {
      const x = tx * size;
      rect(c, x, size, size * 0.9, py - size * 2, withAlpha(theme.rock[1], 0.1));
      rect(c, x, size, 3, py - size * 2, withAlpha(theme.rim, 0.16));
      rect(c, x + size * 0.9 - 2, size, 2, py - size * 2, withAlpha(theme.accent, 0.08));
      // капитель
      rect(c, x - 2, size * 1.5, size + 4, 5, withAlpha(theme.rim, 0.2));
    }

    // аркада под потолком
    for (let tx = 1; tx < w - 3; tx += 8) {
      const x = tx * size;
      const top = size * 1.2;
      const rw = size * 2.4;
      for (let i = 0; i < 10; i += 1) {
        const a = (Math.PI * i) / 9;
        const ax = x + Math.cos(a) * rw * 0.5 + rw * 0.5;
        const ay = top + Math.sin(-a + Math.PI) * size * 0.9 + size * 0.9;
        rect(c, ax, ay, 2, 2, withAlpha(theme.rim, 0.14));
      }
      rect(c, x, top + size * 0.9, 2, size * 1.2, withAlpha(theme.rim, 0.12));
      rect(c, x + rw, top + size * 0.9, 2, size * 1.2, withAlpha(theme.rim, 0.12));
    }

    // карниз на середине стены с кронштейнами — делит пустую плоскость
    const midY = Math.round(py * 0.52);
    rect(c, 0, midY, px, 3, withAlpha(theme.rim, 0.16));
    rect(c, 0, midY + 3, px, 2, "rgba(2, 3, 7, 0.35)");
    for (let tx = 2; tx < w - 2; tx += 4) {
      rect(c, tx * size, midY + 5, 6, size * 0.5, withAlpha(theme.rock[1], 0.22));
      rect(c, tx * size, midY + 5, 2, size * 0.5, withAlpha(theme.rim, 0.12));
    }

    // ниши в стене под карнизом: глухие арки, в них каменная кладка темнее
    for (let tx = 1; tx < w - 2; tx += 5) {
      const x = tx * size + size * 0.2;
      const nw = size * 1.6;
      const nh = size * 2.6;
      const ny = midY + size * 1.1;
      rect(c, x, ny, nw, nh, "rgba(3, 4, 9, 0.45)");
      rect(c, x, ny, nw, 3, withAlpha(theme.rim, 0.14));
      rect(c, x, ny, 2, nh, withAlpha(theme.rim, 0.1));
      rect(c, x + nw - 2, ny, 2, nh, "rgba(2, 3, 7, 0.4)");
    }

    // дымка: темнее к верху и мягкая пелена у пола
    const sky = c.createLinearGradient(0, 0, 0, py);
    sky.addColorStop(0, "rgba(2, 3, 7, 0.55)");
    sky.addColorStop(0.35, "rgba(2, 3, 7, 0.12)");
    sky.addColorStop(1, "rgba(2, 3, 7, 0)");
    c.fillStyle = sky;
    c.fillRect(0, 0, px, py);
    const fog = c.createLinearGradient(0, py - size * 5, 0, py);
    fog.addColorStop(0, "rgba(2, 3, 7, 0)");
    fog.addColorStop(1, withAlpha(theme.rock[1], 0.22));
    c.fillStyle = fog;
    c.fillRect(0, py - size * 5, px, size * 5);
  }

  function paintMotif(c, room, theme) {
    const size = TILE_PX;
    const motif = theme.motif;
    const w = room.width;
    const h = room.height;
    if (!motif) return;
    for (let tx = 2; tx < w - 2; tx += 1) {
      const r = hash(tx * 7 + 3, room.index * 11 + 5);
      if (r < 0.62) continue;
      let floor = -1;
      for (let ty = 1; ty < h; ty += 1) {
        if (SOLID.has(room.grid[ty][tx]) && !SOLID.has(room.grid[ty - 1][tx])) {
          floor = ty;
          break;
        }
      }
      if (floor < 3) continue;
      const x = tx * size;
      if (motif === "banners") {
        const len = Math.round(size * (1.4 + r));
        rect(c, x + 3, 0, size - 6, len, withAlpha(theme.rim, 0.35));
        rect(c, x + 3, len - 4, size - 6, 4, withAlpha(theme.accent, 0.25));
        rect(c, x + 3, 0, 2, len, withAlpha(theme.accent, 0.18));
      } else if (motif === "roots") {
        for (let i = 0; i < 5; i += 1) {
          const y = -8 + i * size * 0.9;
          const off = Math.round(Math.sin(tx + i) * 5);
          rect(c, x + 4 + off, y, 3, size * 0.9, withAlpha(theme.rim, 0.3));
          rect(c, x + size - 8 - off, y + 4, 2, size * 0.7, withAlpha(theme.rim, 0.22));
        }
      } else if (motif === "crystals") {
        const cy = floor * size - size * (1 + r);
        for (let i = 0; i < 3; i += 1) {
          const hh = Math.round(size * (0.5 + i * 0.4));
          rect(c, x + 6 + i * 5, cy - hh, 4, hh, withAlpha(theme.accent, 0.28 - i * 0.05));
        }
      } else if (motif === "chains") {
        for (let i = 0; i < Math.floor(floor * 0.9); i += 1) {
          const y = i * size * 0.8;
          rect(c, x + 9, y, 3, size * 0.5, withAlpha(theme.rim, 0.42));
          rect(c, x + 8, y + size * 0.5, 5, 2, withAlpha(theme.accent, 0.2));
        }
      } else if (motif === "arches") {
        const ay = floor * size - size * 2.4;
        rect(c, x + 2, ay, size - 4, size * 2.4, withAlpha(theme.rock[0], 0.55));
        rect(c, x + 2, ay, size - 4, 3, withAlpha(theme.accent, 0.25));
        rect(c, x + size / 2 - 1, ay + 3, 2, size * 2.4 - 3, withAlpha(theme.rock[1], 0.6));
      }
    }
  }

  /* Амбиент: пыль, светляки, искры, пепел — поверх задника, но под комнатой. */
  function ambient(ctx, view, theme, camX, camY, time) {
    const kind = theme.ambient;
    if (!kind) return;
    const w = view.wBuf;
    const h = view.hBuf;
    const n = kind === "fireflies" ? 18 : 26;
    for (let i = 0; i < n; i += 1) {
      const seed = i * 37.7;
      const speed = kind === "embers" || kind === "ash" ? 14 : 6;
      const x = ((seed * 13.7 + time * speed * (0.4 + (i % 5) * 0.2) - camX * 0.35) % (w + 40) + w + 40) % (w + 40) - 20;
      const drift = Math.sin(time * 0.7 + i) * 8;
      const y = ((seed * 7.3 + time * (kind === "ash" ? 18 : 5) - camY * 0.2) % (h + 40) + h + 40) % (h + 40) - 20;
      const a = 0.16 + (i % 4) * 0.07;
      const size = i % 5 === 0 ? 2 : 1;
      const color = kind === "embers" ? theme.accent : kind === "fireflies" ? theme.fog : theme.rim;
      rect(ctx, x + drift, y, size, size, withAlpha(color, a));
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

  /* --------------------------------------------------- механизмы арены */
  function drawGate(ctx, gate, theme, time) {
    const w = gate.w;
    const h = gate.h;
    const x = gate.x;
    const y = gate.y;
    const pulse = 0.55 + Math.sin(time * 5) * 0.12;
    rect(ctx, x - w / 2, y - h / 2, w, h, withAlpha(theme.rock[0], 0.9));
    for (let i = 0; i < 4; i += 1) {
      rect(ctx, x - w / 2 + i * (w / 3), y - h / 2, 2, h, withAlpha(theme.accent, pulse * 0.5));
    }
    rect(ctx, x - w / 2, y - h / 2, w, 3, withAlpha(theme.accent, pulse));
    rect(ctx, x - w / 2, y + h / 2 - 3, w, 3, withAlpha(theme.accent, pulse));
  }

  function drawCrusher(ctx, c, theme, time) {
    const x = c.x;
    const y = c.y + c.h / 2;
    const warning = c.state === "warn";
    const shake = warning ? Math.round(Math.sin(time * 40) * 2) : 0;
    rect(ctx, x - c.w / 2 + shake, y - c.h, c.w, c.h, theme.rock[0]);
    rect(ctx, x - c.w / 2 + shake, y - c.h, c.w, 3, withAlpha(theme.accent, warning ? 0.9 : 0.45));
    rect(ctx, x - c.w / 2 + 3 + shake, y - 4, c.w - 6, 4, withAlpha(theme.rock[1], 0.9));
    for (let i = 0; i < 3; i += 1) {
      rect(ctx, x - c.w / 2 + 4 + i * (c.w / 3) + shake, y - 2, 4, 4, withAlpha(theme.accent, 0.5));
    }
    if (warning) {
      rect(ctx, x - c.w / 2, y + 2, c.w, 2, withAlpha(theme.accent, 0.35));
    }
  }

  function drawMover(ctx, mv, theme) {
    rect(ctx, mv.x - mv.w / 2, mv.y, mv.w, mv.h, theme.rock[0]);
    rect(ctx, mv.x - mv.w / 2, mv.y, mv.w, 2, withAlpha(theme.accent, 0.6));
    rect(ctx, mv.x - mv.w / 2, mv.y + mv.h - 2, mv.w, 2, withAlpha(theme.rim, 0.5));
    rect(ctx, mv.x - 3, mv.y + mv.h - 2, 6, 3, withAlpha(theme.accent, 0.4));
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
  const ENEMY_RAMP = {
    crawler: "crawler",
    flyer: "flyer",
    spitter: "spitter",
    charger: "charger",
    bomber: "bomber",
    weaver: "weaver",
  };
  const ENEMY_SP = { crawler: 2, flyer: 2, spitter: 3, charger: 3, bomber: 2, weaver: 3 };

  function drawEnemy(ctx, enemy, theme, time) {
    const sheet = Assets.sprite("slime", ENEMY_RAMP[enemy.kind] || "crawler");
    const moving = Math.abs(enemy.vx) > 4 || enemy.kind === "crawler";
    const state = enemy.dying ? "death" : enemy.flash > 0 ? "hurt" : moving ? "walk" : "idle";
    const row = SHEET.rows[state];
    const count = state === "hurt" ? 2 : 4;
    const frame = animFrame(time + enemy.phase, FPS[state], count, state === "death");
    const sp = ENEMY_SP[enemy.kind] || 2;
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
    drawGate,
    drawCrusher,
    drawMover,
    ambient,
    vignette,
  };
})();
