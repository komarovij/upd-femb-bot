/* art.js — пиксельная отрисовка: тайлы Stonecrypt, спрайты Cryptkin, HUD. */
(() => {
  "use strict";

  const T = Core.TILE;            // мировых единиц на тайл
  const RES = 2;                  // буферных пикселей на мировую единицу
  const ATLAS = 16;               // пикселей в тайле атласа
  const TILE_PX = T * RES;        // буферных пикселей на тайл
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

  /* Поверхность пола в 2.5D: светлая кромка, полоса «вглубь» и шов между
   * плитами — плоскость читается как площадка, а не как разрез стены. */
  function paintSurface(c, tx, ty, size, theme) {
    const x = tx * size;
    const y = ty * size;
    const back = Math.round(size * 0.55);
    // плоскость уходит вглубь: полоса над кромкой + швы между плитами
    rect(c, x, y - back, size, back, withAlpha(theme.rock[0], 0.5));
    rect(c, x, y - back, size, 1, withAlpha(theme.rim, 0.22));
    rect(c, x + Math.round(size / 2) - 1, y - back, 1, back, "rgba(3, 5, 9, 0.22)");
    rect(c, x, y - 1, size, 1, "rgba(3, 5, 9, 0.3)");
    rect(c, x, y + 2, size, 6, withAlpha(theme.accent, 0.09));
    rect(c, x, y + 2, size, 1, withAlpha(theme.rim, 0.35));
    rect(c, x + Math.round(size / 2) - 1, y + 3, 1, 5, "rgba(3, 5, 9, 0.32)");
    rect(c, x, y + 8, size, 1, "rgba(3, 5, 9, 0.18)");
  }

  /* Своя фактура камня на каждый данж: мел, мох, жилы, заклёпки, пепел. */
  function paintDetail(c, tx, ty, size, theme) {
    const detail = theme.detail;
    if (!detail) return;
    const x = tx * size;
    const y = ty * size;
    const r = hash(tx * 13 + 5, ty * 17 + 3);
    if (detail === "chalk") {
      if (r < 0.18) rect(c, x + size * 0.2, y + size * 0.55, size * 0.35, 1, "rgba(207, 227, 255, 0.22)");
      if (r > 0.92) rect(c, x + size * 0.6, y + size * 0.3, 1, size * 0.3, "rgba(207, 227, 255, 0.16)");
    } else if (detail === "moss") {
      if (r < 0.3) {
        rect(c, x, y + size - 3, size, 2, withAlpha(theme.accent, 0.12));
        rect(c, x + size * 0.3, y + size - 1, 2, 3, withAlpha(theme.accent, 0.1));
      }
      if (r > 0.9) rect(c, x + size * 0.45, y + size * 0.2, 2, 2, withAlpha(theme.accent, 0.2));
    } else if (detail === "vein") {
      if (r < 0.22) {
        for (let i = 0; i < 4; i += 1) {
          rect(c, x + size * 0.2 + i * 2, y + size * 0.3 + i * 2, 2, 2, withAlpha(theme.accent, 0.24));
        }
      }
    } else if (detail === "rivet") {
      rect(c, x, y + size * 0.5, size, 1, "rgba(3, 5, 9, 0.35)");
      if (r < 0.5) {
        rect(c, x + 2, y + 2, 2, 2, withAlpha(theme.accent, 0.3));
        rect(c, x + size - 4, y + 2, 2, 2, withAlpha(theme.accent, 0.3));
      }
    } else if (detail === "ash") {
      if (r < 0.25) rect(c, x + size * 0.25, y + size * 0.35, size * 0.4, 1, "rgba(3, 5, 9, 0.5)");
      if (r > 0.94) rect(c, x + size * 0.5, y + size * 0.6, 2, 2, withAlpha(theme.accent, 0.3));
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
          // контактный свет и тень: без них камень читается плоской заливкой
          const up = room.grid[ty - 1] && room.grid[ty - 1][tx];
          const down = room.grid[ty + 1] && room.grid[ty + 1][tx];
          const left = room.grid[ty][tx - 1];
          const right = room.grid[ty][tx + 1];
          if (!up || !SOLID.has(up)) {
            rect(c, tx * size, ty * size, size, 2, withAlpha(theme.rim, 0.5));
            rect(c, tx * size, ty * size + 2, size, 3, withAlpha(theme.rim, 0.16));
          }
          if (!down || !SOLID.has(down)) {
            rect(c, tx * size, ty * size + size - 3, size, 3, "rgba(2, 3, 7, 0.45)");
            rect(c, tx * size, ty * size + size, size, 4, "rgba(2, 3, 7, 0.22)");
          }
          if (!left || !SOLID.has(left)) rect(c, tx * size, ty * size, 2, size, withAlpha(theme.rim, 0.2));
          if (!right || !SOLID.has(right)) rect(c, tx * size + size - 2, ty * size, 2, size, "rgba(2, 3, 7, 0.3)");
          if (!up || !SOLID.has(up)) paintSurface(c, tx, ty, size, theme);
          paintDetail(c, tx, ty, size, theme);
        } else if (ch === "=") {
          if (img) {
            const cell = Tiles.FLOOR.flag_a;
            blit(c, img, cell[0], cell[1], tx * size, ty * size, size);
          }
          // платформа уходит в цвет породы, иначе серый тайл спорит с палитрой зала
          rect(c, tx * size, ty * size, size, size, withAlpha(theme.rock[1], 0.34));
          rect(c, tx * size, ty * size, size, 2, withAlpha(theme.accent, 0.75));
          rect(c, tx * size, ty * size + 2, size, 2, withAlpha(theme.accent, 0.18));
          rect(c, tx * size, ty * size + size - 3, size, 3, withAlpha(theme.rock[0], 0.9));
          rect(c, tx * size, ty * size + size, size, 3, "rgba(2, 3, 7, 0.5)");
          // тень платформы на стене: уступ висит впереди, а не приклеен
          rect(c, tx * size, ty * size + size + 3, size, 4, "rgba(2, 3, 7, 0.3)");
          rect(c, tx * size, ty * size + size + 7, size, 5, "rgba(2, 3, 7, 0.16)");
          rect(c, tx * size, ty * size + size + 12, size, 6, "rgba(2, 3, 7, 0.08)");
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

    // наброс камня по кромке пола: ровная линия пола выдаёт сетку
    const floorY = (() => {
      let row = room.height - 1;
      for (let ty = 1; ty < room.height; ty += 1) {
        let solid = 0;
        for (let tx = 0; tx < width; tx += 1) if (SOLID.has(room.grid[ty][tx])) solid += 1;
        if (solid > width * 0.3) { row = ty; break; }
      }
      return row * size;
    })();
    for (let tx = 0; tx < width; tx += 1) {
      if (!SOLID.has(room.grid[floorY / size][tx])) continue;
      const r = hash(tx * 13, room.index * 5 + 1);
      if (r < 0.55) continue;
      const bw = size * (0.3 + r * 0.5);
      const bh = 3 + r * 7;
      const bx = tx * size + size * 0.2;
      rect(c, bx, floorY - bh, bw, bh, withAlpha(theme.rock[0], 0.95));
      rect(c, bx, floorY - bh, bw, 2, withAlpha(theme.rim, 0.35));
      rect(c, bx + bw - 2, floorY - bh + 2, 2, bh - 2, "rgba(2, 3, 7, 0.4)");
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

    room.decor.forEach((d) => {
      if (d.kind === "L" || d.kind === "|") return;
      paintDecor(c, d, size, theme);
    });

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

  /* Свой реквизит на каждый данж: штандарт, корни, друза, горн, урна.
   * Ставится генератором карт, поэтому залы отличаются не только палитрой. */
  function paintDecor(c, d, size, theme) {
    const x = d.x * size;
    const y = (d.y + 1) * size;
    const w = size;
    const h = size;
    if (d.kind === "S") {
      rect(c, x + w * 0.46, y - h * 1.9, 3, h * 1.9, withAlpha(theme.rock[0], 0.9));
      rect(c, x + w * 0.2, y - h * 1.85, w * 0.62, h * 0.95, withAlpha(theme.rim, 0.7));
      rect(c, x + w * 0.2, y - h * 1.85, w * 0.62, 3, withAlpha(theme.accent, 0.5));
      for (let i = 0; i < 3; i += 1) {
        rect(c, x + w * 0.3 + i * 4, y - h * 1.6, 2, h * 0.5, withAlpha(theme.accent, 0.18));
      }
      rect(c, x + w * 0.12, y - h * 1.02, w * 0.76, 3, withAlpha(theme.accent, 0.4));
    } else if (d.kind === "T") {
      rect(c, x + w * 0.42, y - h * 1.5, w * 0.16, h * 1.5, withAlpha(theme.rock[0], 0.95));
      for (let i = 0; i < 4; i += 1) {
        const side = i % 2 === 0 ? -1 : 1;
        const bx = x + w * 0.5 + side * (4 + i * 3);
        rect(c, bx, y - h * (1.1 + i * 0.15), 2, h * 0.45, withAlpha(theme.rim, 0.55));
        rect(c, bx + (side > 0 ? 2 : -3), y - h * (1.45 + i * 0.15), 3, 2, withAlpha(theme.accent, 0.3));
      }
      rect(c, x + w * 0.3, y - 3, w * 0.4, 3, withAlpha(theme.rim, 0.4));
    } else if (d.kind === "K") {
      for (let i = 0; i < 3; i += 1) {
        const cw = 5 - i;
        const ch = h * (0.55 + i * 0.35);
        const cx = x + w * 0.5 + (i - 1) * 6;
        rect(c, cx, y - ch, cw, ch, withAlpha(theme.accent, 0.42 - i * 0.08));
        rect(c, cx, y - ch, 2, ch * 0.6, withAlpha("#ffffff", 0.16));
      }
      rect(c, x + w * 0.2, y - 3, w * 0.6, 3, withAlpha(theme.accent, 0.25));
    } else if (d.kind === "R") {
      rect(c, x + w * 0.2, y - h * 0.45, w * 0.6, h * 0.45, withAlpha(theme.rock[0], 0.95));
      rect(c, x + w * 0.12, y - h * 0.5, w * 0.76, 4, withAlpha(theme.rock[1], 1));
      rect(c, x + w * 0.3, y - h * 0.62, w * 0.4, 3, withAlpha(theme.accent, 0.55));
      rect(c, x + w * 0.42, y - h * 0.72, 3, 5, withAlpha(theme.accent, 0.3));
    } else if (d.kind === "U") {
      rect(c, x + w * 0.28, y - h * 0.7, w * 0.44, h * 0.7, withAlpha(theme.rock[0], 0.95));
      rect(c, x + w * 0.22, y - h * 0.78, w * 0.56, 4, withAlpha(theme.rim, 0.6));
      rect(c, x + w * 0.34, y - h * 0.95, w * 0.3, 5, withAlpha(theme.accent, 0.22));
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

    const w = kind === "far" ? 120 : kind === "near" ? 64 : 96;
    const h = kind === "far" ? 160 : kind === "near" ? 64 : 120;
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
    } else if (kind === "near") {
      // третий слой: крупные тёмные массы, движение почти как у комнаты
      const motif = theme.motif || "arches";
      if (motif === "arches" || motif === "chains") {
        rect(c, 4, 6, 10, h, mixHex(base, "#000000", 0.6));
        rect(c, 46, 0, 12, h, mixHex(base, "#000000", 0.55));
        for (let i = 0; i < 6; i += 1) {
          rect(c, 18 + i * 5, 0, 1, 22 + hash(i, 2) * 30, mixHex(base, "#000000", 0.5));
        }
      } else if (motif === "roots") {
        for (let i = 0; i < 7; i += 1) {
          const x = 4 + i * 9;
          const len = 20 + hash(i, 5) * 40;
          rect(c, x, 0, 3, len, mixHex(base, "#000000", 0.6));
          rect(c, x + 2, len - 4, 2, 8, mixHex(base, "#000000", 0.5));
        }
      } else if (motif === "crystals") {
        for (let i = 0; i < 4; i += 1) {
          const x = 6 + i * 15;
          const top = 10 + hash(i, 8) * 20;
          rect(c, x, top, 7, h - top, mixHex(base, "#000000", 0.6));
          rect(c, x + 2, top - 8, 3, 8, mixHex(base, "#000000", 0.5));
        }
      } else {
        for (let i = 0; i < 5; i += 1) {
          const x = i * 13 + 3;
          rect(c, x, 0, 4, h * (0.5 + hash(i, 4) * 0.4), mixHex(base, "#000000", 0.55));
        }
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
    const near = backdropLayer(theme, "near");
    const scale = 2;

    ctx.imageSmoothingEnabled = false;
    const layers = [
      { img: far, px: 0.12, py: 0.18, ox: 0, oy: 0 },
      { img: mid, px: 0.3, py: 0.4, ox: seed * 13, oy: 7 },
      { img: near, px: 0.62, py: 0.75, ox: seed * 29, oy: 13 },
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
  /* У каждого данжа свой герой. Силуэт, плащ, рога и оружие берутся из
   * Dungeons.HEROES, поэтому один «рыцарь» больше не гуляет по всем залам.
   * Спрайт рисуется из прямоугольников: 20 пикселей в высоту, начало
   * координат — центр ступней, поэтому корпус уходит в минус. */
  const HERO_U = 1.5;              // мировых единиц на пиксель спрайта

  function heroPalette(hero) {
    const cloak = hero.cloak || "#2b3448";
    const mask = hero.mask || "#dfe8f6";
    const accent = hero.horn || "#cfe3ff";
    return {
      cloak,
      shade: hero.cloakDark || mixHex(cloak, "#04060b", 0.5),
      mask,
      accent,
      metal: mixHex(mask, "#93a3bb", 0.45),
      glow: hero.trail || accent,
      dark: "#0a0e16",
      white: "#ffffff",
    };
  }

  function heroState(player) {
    if (player.dead) return "death";
    if (player.hurtFlash > 0.18) return "hurt";
    if (player.attackTimer > 0) return "attack";
    if (Math.abs(player.vx) > 6 && player.grounded) return "walk";
    return "idle";
  }

  function heroPose(state, time) {
    const pose = { bob: 0, legA: 0, legB: 0, arm: 0, lean: 0, weapon: 0 };
    if (state === "walk") {
      const s = Math.sin(time * 11);
      pose.legA = Math.round(s * 2);
      pose.legB = -pose.legA;
      pose.arm = Math.round(s);
      pose.bob = Math.abs(s) > 0.6 ? -1 : 0;
    } else if (state === "idle") {
      const s = Math.sin(time * 2.4);
      pose.bob = s > 0.4 ? -1 : 0;
      pose.arm = Math.round(s * 0.6);
    } else if (state === "attack") {
      pose.lean = 1;
      pose.weapon = 2;
      pose.arm = 2;
    } else if (state === "hurt") {
      pose.lean = -2;
      pose.bob = 1;
    } else if (state === "death") {
      pose.lean = -1;
      pose.bob = 2;
    }
    return pose;
  }

  function heroParts(hero, pose) {
    const pal = heroPalette(hero);
    const parts = [];
    const put = (x, y, w, h, key) => parts.push([x, y + pose.bob, w, h, pal[key] || key]);
    const lean = pose.lean;

    put(-5 + lean, -13, 2, 9, "shade");
    if (hero.horns === "veil") put(-6 + lean, -12, 2, 10, "glow");

    put(-4 + lean, -5 + pose.legA, 3, 5 - pose.legA, "shade");
    put(1 + lean, -5 + pose.legB, 3, 5 - pose.legB, "shade");
    put(-4 + lean, -1 + pose.legA, 4, 1, "dark");
    put(1 + lean, -1 + pose.legB, 4, 1, "dark");

    put(-4 + lean, -13, 8, 7, "cloak");
    put(-3 + lean, -12, 6, 4, "shade");
    put(-4 + lean, -6, 8, 1, "accent");
    if (hero.id === "smith") put(-4 + lean, -11, 8, 5, "shade");

    put(-3 + lean, -17, 6, 4, "mask");
    put(-3 + lean, -15, 6, 1, "dark");
    put(lean + 1, -15, 2, 1, "glow");

    const horns = hero.horns;
    if (horns === "crest") {
      put(-2 + lean, -19, 4, 2, "accent");
      put(-1 + lean, -20, 2, 2, "accent");
    } else if (horns === "antler") {
      put(-4 + lean, -19, 1, 3, "accent");
      put(-5 + lean, -21, 1, 2, "accent");
      put(2 + lean, -19, 1, 3, "accent");
      put(3 + lean, -21, 1, 2, "accent");
    } else if (horns === "crystal") {
      put(-3 + lean, -20, 1, 3, "accent");
      put(lean, -22, 2, 4, "accent");
      put(2 + lean, -20, 1, 3, "accent");
      put(lean, -22, 1, 1, "white");
    } else if (horns === "helm") {
      put(-5 + lean, -18, 10, 2, "accent");
      put(-2 + lean, -20, 4, 2, "accent");
      put(-2 + lean, -20, 4, 1, "glow");
    } else if (horns === "veil") {
      put(-4 + lean, -18, 8, 2, "shade");
      put(-5 + lean, -17, 1, 7, "glow");
    }

    const wx = lean + pose.weapon;
    const wy = -pose.arm;
    if (hero.id === "gardener") {
      put(4 + wx, -14 + wy, 1, 14, "#6b4a2f");
      put(4 + wx, -15 + wy, 5, 1, "metal");
      put(8 + wx, -14 + wy, 1, 3, "metal");
      put(-5 + lean, -13, 1, 3, "accent");
    } else if (hero.id === "prism") {
      put(4 + wx, -13 + wy, 1, 11, "metal");
      put(3 + wx, -16 + wy, 3, 3, "accent");
      put(4 + wx, -17 + wy, 1, 1, "white");
      put(-6 + lean, -14, 1, 2, "accent");
      put(-7 + lean, -12, 1, 3, "accent");
    } else if (hero.id === "smith") {
      put(4 + wx, -10 + wy, 1, 9, "#5a3a22");
      put(3 + wx, -14 + wy, 5, 3, "metal");
      put(3 + wx, -14 + wy, 5, 1, "glow");
    } else if (hero.id === "ember") {
      put(4 + wx, -11 + wy, 1, 5, "metal");
      put(-5 + lean, -11 + wy, 1, 5, "metal");
      put(-6 + lean, -14, 1, 5, "glow");
    } else {
      put(-6, -11, 2, 6, "shade");
      put(-6, -11, 2, 1, "accent");
      put(4 + wx, -12 + wy, 1, 8, "metal");
      put(3 + wx, -5 + wy, 3, 1, "accent");
      put(4 + wx, -4 + wy, 1, 2, "dark");
    }
    return parts;
  }

  function drawHero(ctx, player, hero, time) {
    const cfg = hero || Dungeons.HEROES.E;
    const state = heroState(player);
    const pose = heroPose(state, time);
    const parts = heroParts(cfg, pose);
    const facing = player.facing < 0 ? -1 : 1;
    const cx = Math.round(player.x);
    const bottom = Math.round(player.y + player.h / 2);
    const u = HERO_U;
    const squash = state === "death" ? 0.5 : 1;
    const alpha = state === "death" ? Core.clamp(player.deathTimer / 1, 0, 1) : 1;

    // 2.5D: сдвинутая назад тёмная копия даёт объём без честного 3D
    ctx.globalAlpha = 0.5 * alpha;
    parts.forEach(([x, y, w, h]) => {
      const sx = facing > 0 ? cx + x * u : cx - (x + w) * u;
      rect(ctx, sx + 1.5 * u, bottom + y * u * squash + 1.2 * u,
        Math.ceil(w * u), Math.ceil(h * u * squash), "#05070c");
    });

    ctx.globalAlpha = alpha;
    parts.forEach(([x, y, w, h, color]) => {
      const sx = facing > 0 ? cx + x * u : cx - (x + w) * u;
      rect(ctx, sx, bottom + y * u * squash, Math.ceil(w * u), Math.ceil(h * u * squash),
        player.hurtFlash > 0.18 ? "#ffffff" : color);
    });
    ctx.globalAlpha = 1;

    // контактная тень: держит героя на полу
    const air = Core.clamp(1 - (player.grounded ? 1 : 0.55), 0, 1);
    ctx.globalAlpha = 0.32 * air * alpha;
    rect(ctx, cx - 7, bottom - 1, 14, 3, "#000000");
    rect(ctx, cx - 4, bottom + 1, 8, 1, "#000000");
    ctx.globalAlpha = 1;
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


  /* --------------------------------------------------- существа (арт) */
  /* Каждый враг рисуется своим силуэтом: раньше все шесть были одним
   * слаймом в разной палитре, и зал выглядел как набор одинаковых клякс.
   * Символы: # контур, 1 тень, 2 тело, 3 блик, . прозрачно. */
  const ENEMY_ART = {
    crawler: [
      [
        "...#####...",
        "..#33333#..",
        ".#3333333#.",
        "#3311111133#",
        "#3311111133#",
        "#311111111#",
        ".#3333333#.",
        ".#.#...#.#.",
      ],
      [
        "...#####...",
        "..#33333#..",
        ".#3333333#.",
        "#3311111133#",
        "#3311111133#",
        "#311111111#",
        ".#3333333#.",
        "#..#...#..#",
      ],
    ],
    flyer: [
      [
        "#.........#",
        "##...#...##",
        "#3#..#..#3#",
        "#33#333#33#",
        ".#3311133#.",
        "..#31113#..",
        "...#####...",
      ],
      [
        "...........",
        "..#.....#..",
        ".###...###.",
        "#33#333#33#",
        ".#3311133#.",
        "..#31113#..",
        "...#####...",
      ],
    ],
    spitter: [
      [
        "....###....",
        "....#.#....",
        "..#######..",
        ".#3333333#.",
        "#331111113#",
        "#3#11111#3#",
        ".#3333333#.",
        "..#.#.#.#..",
      ],
      [
        "....###....",
        "...#.#.#...",
        "..#######..",
        ".#3333333#.",
        "#331111113#",
        "#3#11111#3#",
        ".#3333333#.",
        "..#.#.#.#..",
      ],
    ],
    charger: [
      [
        "#.........#",
        "##.......##",
        "#3#.....#3#",
        ".#3333333#.",
        "#3311111133#",
        "#3311111133#",
        ".#3333333#.",
        "..#.#.#.#..",
      ],
      [
        "#.........#",
        "##.......##",
        "#3#.....#3#",
        ".#3333333#.",
        "#3311111133#",
        "#3311111133#",
        ".#3333333#.",
        ".#..#.#..#.",
      ],
    ],
    bomber: [
      [
        "......##...",
        ".....#33#..",
        "..#####....",
        ".#3333333#.",
        "#331111113#",
        "#331111113#",
        "#331111113#",
        ".#3333333#.",
        "..#######..",
      ],
      [
        "......##...",
        ".....#33#..",
        "..#####....",
        ".#3333333#.",
        "#331111113#",
        "#331111113#",
        "#331111113#",
        ".#3333333#.",
        "..#######..",
      ],
    ],
    weaver: [
      [
        "....#....",
        "....#....",
        "..#####..",
        ".#33333#.",
        "#331111133#",
        "#331111133#",
        ".#33333#.",
        "#.#.#.#.#",
      ],
      [
        "....#....",
        "....#....",
        "..#####..",
        ".#33333#.",
        "#331111133#",
        "#331111133#",
        ".#33333#.",
        ".#.#.#.#.",
      ],
    ],
  };

  const BOSS_ART = {
    A: [
      "...#..#..#...",
      "..##.###.##..",
      "..#########..",
      "...#######...",
      "..##33333##..",
      ".#331111133#.",
      "#33111111133#",
      "#33111111133#",
      "#33111111133#",
      "#33111111133#",
      "#33333333333#",
      ".#333333333#.",
      "..#3333333#..",
      "..#3333333#..",
      "..##33333##..",
      "..#.#...#.#..",
    ],
    B: [
      "...........#..",
      ".........###..",
      "....#####.##..",
      "..##33333###..",
      ".#33333333##..",
      "#3311111133#..",
      "#3311111133#..",
      "#3311111133#..",
      "#3311111133#..",
      "#33333333333#.",
      ".#333333333#..",
      "..#3333333#...",
      "..#3333333#...",
      "..##33333##...",
      "...#.#.#.#....",
    ],
    C: [
      "#..........#",
      "##........##",
      "#3#......#3#",
      ".#3#....#3#.",
      "..#3####3#..",
      "..#33333#...",
      ".#3311113#..",
      "#331111113#.",
      "#331111113##",
      "#331111113##",
      ".#333333333#",
      "..#333333#..",
      "..#333333#..",
      "...#3##3#...",
      "...#3##3#...",
      "..#.#..#.#..",
    ],
    D: [
      ".....#.#.....",
      "....#####....",
      "..##33333##..",
      ".#333333333#.",
      "#33111111133#",
      "#33111111133#",
      "#33111111133#",
      "#33333333333#",
      ".#333333333#.",
      "..#3333333#..",
      "..#3333333#..",
      "..##33333##..",
      "...#.#.#.#...",
    ],
    E: [
      "#..#...#..#",
      "##.##.###.##",
      ".##########.",
      "..#333333#..",
      ".#33111133#.",
      "#3311111133#",
      "#3311111133#",
      "#3311111133#",
      "#3333333333#",
      ".#33333333#.",
      "..#333333#..",
      "..#333333#..",
      "..##3333##..",
      "..#.#..#.#..",
    ],
  };

  const artCache = new Map();
  function artRows(frames) {
    if (artCache.has(frames)) return artCache.get(frames);
    const width = Math.max(...frames.map((f) => Math.max(...f.map((r) => r.length))));
    const norm = frames.map((f) => f.map((r) => r.padEnd(width, ".")));
    artCache.set(frames, norm);
    return norm;
  }

  function palette(tint) {
    return {
      "#": mixHex(tint, "#04060b", 0.88),
      "1": mixHex(tint, "#04060b", 0.55),
      "2": tint,
      "3": mixHex(tint, "#ffffff", 0.55),
    };
  }

  function drawArt(ctx, frames, frame, cx, bottom, px, flip, tint, alpha, extrude) {
    const rows = artRows(frames)[frame % frames.length];
    const pal = palette(tint);
    const w = rows[0].length * px;
    const h = rows.length * px;
    const left = cx - w / 2;
    const top = bottom - h;
    // 2.5D: тёмная копия со сдвигом вглубь — существо перестаёт быть наклейкой
    if (extrude) {
      ctx.globalAlpha = 0.4 * (alpha === undefined ? 1 : alpha);
      const ex = px * 0.5;
      const ey = px * 0.5;
      for (let y = 0; y < rows.length; y += 1) {
        const row = rows[y];
        for (let x = 0; x < row.length; x += 1) {
          const ch = row[flip ? row.length - 1 - x : x];
          if (ch === "." || !pal[ch]) continue;
          rect(ctx, Math.round(left + x * px + ex), Math.round(top + y * px + ey),
            Math.ceil(px), Math.ceil(px), "#05070c");
        }
      }
    }
    ctx.globalAlpha = alpha === undefined ? 1 : alpha;
    for (let y = 0; y < rows.length; y += 1) {
      const row = rows[y];
      for (let x = 0; x < row.length; x += 1) {
        const ch = row[flip ? row.length - 1 - x : x];
        if (ch === "." || !pal[ch]) continue;
        rect(ctx, Math.round(left + x * px), Math.round(top + y * px), Math.ceil(px), Math.ceil(px), pal[ch]);
      }
    }
    ctx.globalAlpha = 1;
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
    const frames = ENEMY_ART[enemy.kind] || ENEMY_ART.crawler;
    const rows = artRows(frames)[0];
    const px = (enemy.w * 1.15) / rows[0].length;
    const frame = Math.floor((time + enemy.phase) * 7) % frames.length;
    const bob = enemy.kind === "flyer" ? Math.sin(time * 4 + enemy.phase) * 2 : 0;
    const bottom = enemy.y + enemy.h / 2 + bob + (enemy.kind === "flyer" ? 0 : 1);
    const fade = enemy.dying ? Core.clamp(enemy.deathTimer / 0.45, 0, 1) : 1;
    drawArt(ctx, frames, frame, enemy.x, bottom, px, enemy.facing > 0, enemy.tint, fade, true);
    // тень под ногами: без неё враг висит в воздухе
    if (enemy.kind !== "flyer" && enemy.kind !== "weaver") {
      ctx.globalAlpha = 0.3 * fade;
      rect(ctx, enemy.x - enemy.w * 0.5, enemy.y + enemy.h / 2 - 1, enemy.w, 3, "#000000");
      ctx.globalAlpha = 1;
    }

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
    const size = boss.h * 1.25;
    const frames = [BOSS_ART[code] || BOSS_ART.A];
    const rows = artRows(frames)[0];
    const px = (boss.h * 1.25) / rows.length;
    const breathe = Math.sin(time * 2.2) * px * 0.35;
    const lunge = boss.state === "action" ? boss.facing * px * 1.2 : 0;

    ctx.globalAlpha = 0.35;
    rect(ctx, boss.x - boss.w * 0.45, boss.y + boss.h / 2 - 2, boss.w * 0.9, 4, "#000000");
    ctx.globalAlpha = 1;

    const fade = boss.dying ? Core.clamp(boss.deathTimer / 1.2, 0, 1) : 1;
    drawArt(
      ctx, frames, 0,
      boss.x + lunge, boss.y + boss.h / 2 + breathe, px,
      boss.facing > 0, boss.cfg.tint, fade, true,
    );

    // корона только у короля: остальным боссам она бы шла как шапка клоуна
    if (code === "A") {
      const crownPx = 4;
      const crownColor = enraged ? theme.accent : withAlpha(theme.rim, 0.9);
      CROWN_ART.forEach((line, cy) => {
        for (let cx = 0; cx < line.length; cx += 1) {
          if (line[cx] === ".") continue;
          rect(ctx, boss.x - (line.length * crownPx) / 2 + cx * crownPx,
            boss.y - boss.h / 2 - 14 + cy * crownPx, crownPx, crownPx, crownColor);
        }
      });
    }
    // во второй фазе босс «дышит» светом по контуру, а не заливкой
    if (enraged) {
      ctx.globalAlpha = 0.25 + Math.sin(time * 6) * 0.12;
      rect(ctx, boss.x - size * 0.34, boss.y - size * 0.52, size * 0.68, 2, theme.accent);
      rect(ctx, boss.x - size * 0.34, boss.y + size * 0.46, size * 0.68, 2, theme.accent);
      ctx.globalAlpha = 1;
    }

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
    // в портрете полоска уходит под ряд масок, иначе они наезжают друг на друга
    const y = view.portrait ? Math.round(view.hBuf * 0.13) : Math.round(view.hBuf * 0.1);
    const h = 8;
    rect(ctx, x - 2, y - 2, w + 4, h + 4, withAlpha("#05070c", 0.85));
    rect(ctx, x, y, w, h, withAlpha(theme.rock[1], 0.9));
    const pct = Core.clamp(boss.hp / boss.maxHp, 0, 1);
    rect(ctx, x, y, Math.round(w * pct), h, theme.accent);
    rect(ctx, x, y, Math.round(w * pct), 2, withAlpha("#ffffff", 0.35));

    ctx.font = `16px ${FONT}`;
    ctx.textAlign = "center";
    ctx.fillStyle = withAlpha(theme.fog, 0.9);
    ctx.fillText(name.toUpperCase(), view.wBuf / 2, y - 8);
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
  /* Слой тьмы: буфер заливается темнотой, в нём «прорезаны» пятна света.
   * Без этого зал выглядит равномерно освещённым и плоским. */
  let lightBuf = null;
  function lighting(ctx, view, lights, darkness, camX, camY, tint) {
    if (!lightBuf) lightBuf = document.createElement("canvas");
    if (lightBuf.width !== view.wBuf || lightBuf.height !== view.hBuf) {
      lightBuf.width = view.wBuf;
      lightBuf.height = view.hBuf;
    }
    const c = lightBuf.getContext("2d");
    c.setTransform(1, 0, 0, 1, 0, 0);
    c.globalCompositeOperation = "source-over";
    c.clearRect(0, 0, lightBuf.width, lightBuf.height);
    c.fillStyle = withAlpha(tint || "#03040a", darkness);
    c.fillRect(0, 0, lightBuf.width, lightBuf.height);

    c.globalCompositeOperation = "destination-out";
    c.setTransform(RES, 0, 0, RES, -camX * RES, -camY * RES);
    lights.forEach((l) => {
      if (!(l.r > 0) || !(l.a > 0)) return;
      const g = c.createRadialGradient(l.x, l.y, 0, l.x, l.y, l.r);
      g.addColorStop(0, `rgba(0, 0, 0, ${Math.min(1, l.a)})`);
      g.addColorStop(0.45, `rgba(0, 0, 0, ${Math.min(1, l.a) * 0.62})`);
      g.addColorStop(0.78, `rgba(0, 0, 0, ${Math.min(1, l.a) * 0.22})`);
      g.addColorStop(1, "rgba(0, 0, 0, 0)");
      c.fillStyle = g;
      c.beginPath();
      c.arc(l.x, l.y, l.r, 0, Math.PI * 2);
      c.fill();
    });
    c.globalCompositeOperation = "source-over";
    c.setTransform(1, 0, 0, 1, 0, 0);

    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.drawImage(lightBuf, 0, 0);
  }

  /* Цветной свет поверх тьмы: тёплые пятна от фонарей и холодный ореол души. */
  function glow(ctx, lights) {
    ctx.globalCompositeOperation = "lighter";
    lights.forEach((l) => {
      if (!(l.r > 0)) return;
      const g = ctx.createRadialGradient(l.x, l.y, 0, l.x, l.y, l.r);
      g.addColorStop(0, withAlpha(l.color, (l.glow || 0.16)));
      g.addColorStop(0.4, withAlpha(l.color, (l.glow || 0.16) * 0.45));
      g.addColorStop(1, withAlpha(l.color, 0));
      ctx.fillStyle = g;
      ctx.beginPath();
      ctx.arc(l.x, l.y, l.r, 0, Math.PI * 2);
      ctx.fill();
    });
    ctx.globalCompositeOperation = "source-over";
  }

  /* Косые лучи сверху: дают объём и движение даже в пустом зале. */
  function shafts(ctx, view, theme, camX, camY, time, seed) {
    const top = camY - 20;
    const h = view.h / view.scale * 1.1;
    ctx.globalCompositeOperation = "lighter";
    for (let i = 0; i < 3; i += 1) {
      const period = view.w / view.scale * 0.9;
      const base = (camX * 0.8 + i * period * 0.7 + seed * 53) % (period * 2) - period * 0.5;
      const x = camX - view.w / view.scale / 2 + base + Math.sin(time * 0.25 + i) * 12;
      const wTop = 26 + i * 9;
      const wBottom = wTop * 2.6;
      const lean = 40 + i * 14;
      const g = ctx.createLinearGradient(x, top, x + lean, top + h);
      g.addColorStop(0, withAlpha(theme.fog, 0.1));
      g.addColorStop(0.55, withAlpha(theme.fog, 0.05));
      g.addColorStop(1, withAlpha(theme.fog, 0));
      ctx.fillStyle = g;
      ctx.beginPath();
      ctx.moveTo(x - wTop / 2, top);
      ctx.lineTo(x + wTop / 2, top);
      ctx.lineTo(x + lean + wBottom / 2, top + h);
      ctx.lineTo(x + lean - wBottom / 2, top + h);
      ctx.closePath();
      ctx.fill();
    }
    ctx.globalCompositeOperation = "source-over";
  }

  /* Передний план: силуэты сталактитов и цепей поверх сцены, параллакс чуть быстрее. */
  function foreground(ctx, view, theme, camX, camY, seed) {
    // всё в буферных пикселях: контекст здесь без мировой трансформации
    const pxw = view.wBuf;
    const pxh = view.hBuf;
    const ox = camX * RES * 1.18;
    const oy = camY * RES * 1.18;
    const dark = mixHex(theme.rock[0], "#000000", 0.6);

    const topBand = Math.max(6, pxh * 0.05);
    rect(ctx, 0, 0, pxw, topBand, withAlpha(dark, 0.95));
    const motif = theme.motif || "arches";
    for (let i = 0; i < 9; i += 1) {
      const step = pxw / 6;
      const seedX = Math.floor((ox + i * step + seed * 37) / step) * step;
      const x = seedX - ox;
      const len = 16 + hash(i, seed) * 52;
      const w = 5 + hash(i + 3, seed) * 9;
      if (motif === "banners") {
        const bw = w + 6;
        rect(ctx, x, topBand - 2, bw, len, withAlpha(dark, 0.9));
        rect(ctx, x + bw * 0.3, topBand + len - 2, bw * 0.4, 5, withAlpha(dark, 0.75));
        rect(ctx, x, topBand + len * 0.55, bw, 2, withAlpha(theme.accent, 0.06));
      } else if (motif === "crystals") {
        rect(ctx, x, topBand - 2, w * 0.5, len * 0.7, withAlpha(dark, 0.9));
        for (let k = 0; k < 4; k += 1) {
          const kw = (4 - k) * 1.5;
          rect(ctx, x + w * 0.25 - kw / 2, topBand + len * 0.7 + k * 6, kw, 6, withAlpha(dark, 0.85));
        }
      } else if (motif === "chains") {
        for (let k = 0; k < len / 7; k += 1) {
          const lw = k % 2 === 0 ? 4 : 2;
          rect(ctx, x + 2, topBand + k * 7, lw, 5, withAlpha(dark, 0.9));
        }
      } else if (motif === "roots") {
        rect(ctx, x, topBand - 2, 3, len, withAlpha(dark, 0.9));
        rect(ctx, x + 3, topBand + len * 0.4, 2, len * 0.5, withAlpha(dark, 0.8));
        rect(ctx, x - 2, topBand + len * 0.7, 3, len * 0.35, withAlpha(dark, 0.75));
      } else {
        rect(ctx, x, topBand - 2, w, len, withAlpha(dark, 0.92));
        rect(ctx, x + w * 0.35, topBand + len - 3, 2, 6, withAlpha(dark, 0.8));
      }
    }
    for (let i = 0; i < 3; i += 1) {
      const step = pxw / 2;
      const seedX = Math.floor((ox + i * step + 90 + seed * 71) / step) * step;
      const x = seedX - ox;
      const len = Math.min(pxh * 0.5, 90 + hash(i + 9, seed) * 110);
      rect(ctx, x, 0, 2, len, withAlpha(dark, 0.5));
      for (let k = 0; k < len / 10; k += 1) {
        rect(ctx, x - 1, k * 10, 4, 3, withAlpha(dark, 0.45));
      }
    }
    const bottom = pxh * 0.972;
    rect(ctx, 0, bottom, pxw, pxh - bottom, withAlpha(dark, 0.92));
    for (let i = 0; i < 40; i += 1) {
      const step = pxw / 14;
      const seedX = Math.floor((ox + i * step + seed * 17) / step) * step;
      const x = seedX - ox;
      const h = 4 + hash(i, seed + 5) * 14;
      rect(ctx, x, bottom - h + 3, 3, h, withAlpha(dark, 0.8));
    }
    void oy;
  }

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
    shafts,
    lighting,
    glow,
    foreground,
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
