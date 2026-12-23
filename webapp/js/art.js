/* art.js — вся графика рисуется кодом: параллакс, камень, герои, враги, HUD. */
(() => {
  "use strict";

  const Art = {};
  const T = Core.TILE;

  function roundRect(ctx, x, y, w, h, r) {
    const rr = Math.min(r, w / 2, h / 2);
    ctx.beginPath();
    ctx.moveTo(x + rr, y);
    ctx.lineTo(x + w - rr, y);
    ctx.quadraticCurveTo(x + w, y, x + w, y + rr);
    ctx.lineTo(x + w, y + h - rr);
    ctx.quadraticCurveTo(x + w, y + h, x + w - rr, y + h);
    ctx.lineTo(x + rr, y + h);
    ctx.quadraticCurveTo(x, y + h, x, y + h - rr);
    ctx.lineTo(x, y + rr);
    ctx.quadraticCurveTo(x, y, x + rr, y);
    ctx.closePath();
  }

  function poly(ctx, points) {
    ctx.beginPath();
    ctx.moveTo(points[0][0], points[0][1]);
    for (let i = 1; i < points.length; i += 1) ctx.lineTo(points[i][0], points[i][1]);
    ctx.closePath();
  }

  function taperedStroke(ctx, x1, y1, x2, y2, w1, w2, color) {
    const a = Math.atan2(y2 - y1, x2 - x1);
    const nx = Math.cos(a + Math.PI / 2);
    const ny = Math.sin(a + Math.PI / 2);
    poly(ctx, [
      [x1 + nx * w1, y1 + ny * w1],
      [x2 + nx * w2, y2 + ny * w2],
      [x2 - nx * w2, y2 - ny * w2],
      [x1 - nx * w1, y1 - ny * w1],
    ]);
    ctx.fillStyle = color;
    ctx.fill();
  }

  // ------------------------------------------------------------- фон
  function backdrop(ctx, view, theme, camX, camY, time, seed) {
    const g = ctx.createLinearGradient(0, 0, 0, view.h);
    g.addColorStop(0, theme.sky[0]);
    g.addColorStop(0.55, theme.sky[1]);
    g.addColorStop(1, theme.sky[2]);
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, view.w, view.h);

    drawMotif(ctx, view, theme, camX, camY, time, seed, 0.1, 0.3, 0.45);
    drawMotif(ctx, view, theme, camX, camY, time, seed + 41, 0.2, 0.46, 0.4);
    drawWall(ctx, view, theme, camX, camY);
    drawFog(ctx, view, theme, camX, time, 0.3);
    drawFog(ctx, view, theme, camX, time, 0.5);
  }

  // Стена пещеры: кладка и тёмные пятна, чтобы за платформами был объём.
  function drawWall(ctx, view, theme, camX, camY) {
    const p = 0.55;
    const ox = -camX * p * view.scale;
    const oy = -camY * p * view.scale;
    const cellW = 104;
    const cellH = 66;
    const cols = Math.ceil(view.w / cellW) + 4;
    const rows = Math.ceil(view.h / cellH) + 4;
    const i0 = Math.floor(-ox / cellW) - 2;
    const j0 = Math.floor(-oy / cellH) - 2;

    ctx.save();
    ctx.translate(ox, oy);
    for (let j = j0; j < j0 + rows; j += 1) {
      for (let i = i0; i < i0 + cols; i += 1) {
        const n = Core.hash2(i, j);
        const x = i * cellW + (Math.abs(j) % 2 ? cellW / 2 : 0);
        const y = j * cellH;
        ctx.fillStyle = withAlpha(theme.rock[1], 0.26 + n * 0.16);
        ctx.fillRect(x + 2, y + 2, cellW - 4, cellH - 4);
        ctx.strokeStyle = withAlpha(theme.rim, 0.06);
        ctx.lineWidth = 1;
        ctx.strokeRect(x + 2.5, y + 2.5, cellW - 5, cellH - 5);
        if (n > 0.82) {
          const blob = ctx.createRadialGradient(
            x + cellW / 2, y + cellH / 2, 2,
            x + cellW / 2, y + cellH / 2, cellW * 0.45,
          );
          blob.addColorStop(0, withAlpha("#000000", 0.3));
          blob.addColorStop(1, withAlpha("#000000", 0));
          ctx.fillStyle = blob;
          ctx.fillRect(x, y, cellW, cellH);
        }
      }
    }
    ctx.restore();

    ctx.fillStyle = withAlpha("#000000", 0.24);
    ctx.fillRect(0, 0, view.w, view.h);

    // тень у потолка и по краям кадра
    const top = ctx.createLinearGradient(0, 0, 0, view.h * 0.3);
    top.addColorStop(0, withAlpha("#000000", 0.5));
    top.addColorStop(1, withAlpha("#000000", 0));
    ctx.fillStyle = top;
    ctx.fillRect(0, 0, view.w, view.h * 0.3);
  }

  function foreground(ctx, view, theme, camX, camY, time, seed) {
    const scale = view.scale;
    const offX = -camX * 1.3 * scale;
    const offY = -camY * 0.2 * scale;
    ctx.save();
    ctx.translate(offX, offY);
    ctx.fillStyle = withAlpha("#03040a", 0.7);

    const step = 260;
    const span = Math.ceil((view.w / scale) / step) + 4;
    const start = Math.floor((-offX / scale) / step) - 1;
    for (let i = start; i < start + span; i += 1) {
      const n = Core.hash2(i * 3.7 + seed, seed);
      const x = i * step + n * 90;
      const hh = 18 + n * 54;
      poly(ctx, [
        [x, view.h + 20],
        [x + 26, view.h - hh * 0.5],
        [x + 58, view.h - hh],
        [x + 96, view.h - hh * 0.35],
        [x + 130, view.h + 20],
      ]);
      ctx.fill();
      if (n > 0.6) {
        const sway = Math.sin(time * 0.4 + i) * 4;
        ctx.beginPath();
        ctx.moveTo(x + 150, -20);
        ctx.quadraticCurveTo(x + 150 + sway, 60, x + 150 + sway * 1.6, 120 + n * 80);
        ctx.lineWidth = 4 + n * 5;
        ctx.lineCap = "round";
        ctx.strokeStyle = withAlpha("#03040a", 0.7);
        ctx.stroke();
      }
    }
    ctx.restore();
  }

  function drawMotif(ctx, view, theme, camX, camY, time, seed, parallax, tone, alpha) {
    const scale = view.scale;
    const offX = -camX * parallax * scale;
    const offY = -camY * parallax * scale * 0.45;
    const baseY = view.h * 0.94 + offY;
    const kind = theme.motif;

    ctx.save();
    ctx.translate(offX, 0);
    ctx.globalAlpha = alpha;

    const step = kind === "chains" ? 150 : kind === "arches" ? 210 : 170;
    const span = Math.ceil((view.w / scale) / step) + 4;
    const startIndex = Math.floor((-offX / scale) / step) - 1;

    for (let i = startIndex; i < startIndex + span; i += 1) {
      const n = Core.hash(i * 13.37 + seed);
      const x = i * step + n * 40;
      const tall = kind === "crystals" ? 0.14 : kind === "arches" ? 0.5 : 0.55;
      const spread = kind === "crystals" ? 0.2 : 0.75;
      const h = (tall + Core.hash(i * 7.1 + seed) * spread) * view.h;

      if (kind === "arches") {
        const w = 130 + n * 70;
        ctx.fillStyle = mixColor(theme.sky[2], theme.rock[0], tone);
        ctx.beginPath();
        ctx.moveTo(x, baseY);
        ctx.lineTo(x, baseY - h * 0.55);
        ctx.quadraticCurveTo(x + w / 2, baseY - h * 0.95, x + w, baseY - h * 0.55);
        ctx.lineTo(x + w, baseY);
        ctx.closePath();
        ctx.fill();
        ctx.strokeStyle = withAlpha(theme.rim, 0.5);
        ctx.lineWidth = 1.2;
        ctx.stroke();
      } else if (kind === "roots") {
        ctx.strokeStyle = mixColor(theme.sky[2], theme.rock[0], tone);
        ctx.lineCap = "round";
        const sway = Math.sin(time * 0.5 + i) * 6;
        ctx.lineWidth = 7 + n * 8;
        ctx.beginPath();
        ctx.moveTo(x, -20);
        ctx.bezierCurveTo(x + 30 + sway, h * 0.3, x - 40 + sway, h * 0.55, x + 10, baseY - h * 0.25);
        ctx.stroke();
        ctx.lineWidth = Math.max(1, 2.4 + n * 2);
        ctx.beginPath();
        ctx.moveTo(x + 18, -10);
        ctx.bezierCurveTo(x + 70, h * 0.25, x + 10, h * 0.5, x + 54 + sway, baseY - h * 0.4);
        ctx.stroke();
      } else if (kind === "crystals") {
        const shards = 2 + Math.floor(n * 2);
        for (let k = 0; k < shards; k += 1) {
          const kn = Core.hash(i * 17.1 + k * 5.9 + seed);
          const sw = 26 + kn * 40;
          const sh = h * (0.22 + kn * 0.45) * (k === 1 ? 1.35 : 1);
          const sx = x + k * (sw * 0.85) - shards * 5;
          ctx.fillStyle = mixColor(theme.sky[2], theme.rock[0], Math.min(1, tone + (1 - kn) * 0.12));
          poly(ctx, [
            [sx, baseY],
            [sx + sw * 0.22, baseY - sh * 0.82],
            [sx + sw * 0.46, baseY - sh],
            [sx + sw * 0.78, baseY - sh * 0.6],
            [sx + sw, baseY],
          ]);
          ctx.fill();
          ctx.strokeStyle = withAlpha(theme.accent, 0.22 + kn * 0.2);
          ctx.lineWidth = 1;
          ctx.stroke();
          ctx.globalCompositeOperation = "lighter";
          const gk = ctx.createLinearGradient(sx, baseY - sh, sx, baseY);
          gk.addColorStop(0, withAlpha(theme.accent, 0.16));
          gk.addColorStop(1, withAlpha(theme.accent, 0));
          ctx.fillStyle = gk;
          ctx.fill();
          ctx.globalCompositeOperation = "source-over";
        }
      } else if (kind === "chains") {
        ctx.strokeStyle = mixColor(theme.sky[2], theme.rock[0], tone);
        ctx.lineWidth = 2.5;
        const sway = Math.sin(time * 0.6 + i * 0.7) * 5;
        ctx.beginPath();
        ctx.moveTo(x, -20);
        ctx.quadraticCurveTo(x + sway, view.h * 0.4, x + sway * 0.6, baseY - h * 0.1);
        ctx.stroke();
        ctx.fillStyle = ctx.strokeStyle;
        for (let k = 0; k < 9; k += 1) {
          const yy = -10 + k * (view.h / 9);
          const xx = x + sway * (k / 9);
          ctx.beginPath();
          ctx.ellipse(xx, yy, 4.5, 7, 0, 0, Math.PI * 2);
          ctx.fill();
        }
      } else {
        // banners
        const w = 54 + n * 26;
        ctx.fillStyle = mixColor(theme.sky[2], theme.rock[0], tone);
        const sway = Math.sin(time * 0.8 + i) * 3;
        poly(ctx, [
          [x, -10],
          [x + w, -10],
          [x + w + sway, h * 0.42],
          [x + w / 2 + sway, h * 0.5],
          [x + sway, h * 0.42],
        ]);
        ctx.fill();
      }
    }
    ctx.restore();
  }

  function drawFog(ctx, view, theme, camX, time, strength) {
    const bandH = view.h * 0.22;
    for (let i = 0; i < 2; i += 1) {
      const y = view.h * (0.45 + i * 0.22) + Math.sin(time * 0.3 + i) * 8;
      const g = ctx.createLinearGradient(0, y - bandH / 2, 0, y + bandH / 2);
      g.addColorStop(0, withAlpha(theme.fog, 0));
      g.addColorStop(0.5, withAlpha(theme.fog, 0.05 * strength));
      g.addColorStop(1, withAlpha(theme.fog, 0));
      ctx.fillStyle = g;
      const drift = ((camX * 0.08 + time * 12 + i * 300) % (view.w + 400)) - 200;
      ctx.fillRect(-200, y - bandH / 2, view.w + 400, bandH);
      ctx.globalAlpha = 1;
      void drift;
    }
  }

  // ------------------------------------------------------------- камень
  const roomCache = new Map();

  function roomCanvas(room) {
    const key = `${room.code}:${room.index}`;
    let cached = roomCache.get(key);
    if (cached) return cached;

    const canvas = document.createElement("canvas");
    canvas.width = room.pixelW;
    canvas.height = room.pixelH;
    const c = canvas.getContext("2d");
    const theme = room.theme;

    for (let ty = 0; ty < room.height; ty += 1) {
      for (let tx = 0; tx < room.width; tx += 1) {
        const ch = room.grid[ty][tx];
        const px = tx * T;
        const py = ty * T;

        if (ch === "#") {
          const above = ty > 0 ? room.grid[ty - 1][tx] : "#";
          const left = room.grid[ty][tx - 1];
          const right = room.grid[ty][tx + 1];
          const n = Core.hash2(tx, ty);
          const belowCh = ty + 1 < room.height ? room.grid[ty + 1][tx] : "#";
          const openTop = above !== "#";
          const openBottom = belowCh !== "#" && belowCh !== "=";
          const openLeft = left !== "#";
          const openRight = right !== "#";

          const base = c.createLinearGradient(px, py, px, py + T);
          base.addColorStop(0, n > 0.5 ? theme.rock[0] : theme.rock[1]);
          base.addColorStop(0.62, n > 0.5 ? theme.rock[1] : theme.rock[0]);
          base.addColorStop(1, "#080b12");
          c.fillStyle = base;
          c.fillRect(px, py, T, T);

          if (above !== "#") {
            c.fillStyle = withAlpha("#ffffff", 0.05);
            c.fillRect(px, py, T, 3);
          }
          if (openBottom) {
            const shade = c.createLinearGradient(px, py + T * 0.55, px, py + T);
            shade.addColorStop(0, withAlpha("#000000", 0));
            shade.addColorStop(1, withAlpha("#000000", 0.42));
            c.fillStyle = shade;
            c.fillRect(px, py + T * 0.55, T, T * 0.45);
          }

          c.fillStyle = withAlpha(theme.rim, 0.13);
          for (let k = 0; k < 4; k += 1) {
            const hx = Core.hash2(tx * 3 + k, ty * 7 + k);
            const hy = Core.hash2(tx * 5 + k, ty * 11 + k);
            c.fillRect(px + 2 + hx * (T - 7), py + 3 + hy * (T - 9), 1.6, 1.6);
          }
          if (n > 0.78) {
            c.strokeStyle = withAlpha("#000000", 0.4);
            c.lineWidth = 1;
            c.beginPath();
            c.moveTo(px + T * 0.18, py + T * 0.2);
            c.lineTo(px + T * 0.52, py + T * 0.5);
            c.lineTo(px + T * 0.4, py + T * 0.9);
            c.stroke();
          }

          if (openTop) {
            c.fillStyle = withAlpha(theme.rim, 0.75);
            c.fillRect(px, py, T, 2.4);
            c.fillStyle = withAlpha(theme.accent, 0.2);
            c.fillRect(px, py + 2.4, T, 1.2);
            if (openLeft && room.grid[ty][tx - 1] !== undefined) {
              c.fillStyle = withAlpha(theme.rim, 0.6);
              c.beginPath();
              c.moveTo(px, py);
              c.lineTo(px + 5, py + 5);
              c.lineTo(px, py + 5);
              c.closePath();
              c.fill();
            }
            if (openRight && room.grid[ty][tx + 1] !== undefined) {
              c.fillStyle = withAlpha(theme.rim, 0.6);
              c.beginPath();
              c.moveTo(px + T, py);
              c.lineTo(px + T - 5, py + 5);
              c.lineTo(px + T, py + 5);
              c.closePath();
              c.fill();
            }
            if (theme.motif === "roots") {
              c.fillStyle = withAlpha(theme.accent, 0.4);
              for (let k = 0; k < 3; k += 1) {
                const gx = px + 3 + Core.hash2(tx + k * 9, ty) * (T - 6);
                c.fillRect(gx, py - 4 - Core.hash2(tx, ty + k) * 3, 1.6, 5);
              }
            } else if (theme.motif === "crystals" && n > 0.86) {
              c.fillStyle = withAlpha(theme.accent, 0.5);
              c.beginPath();
              c.moveTo(px + T * 0.4, py);
              c.lineTo(px + T * 0.5, py - 7);
              c.lineTo(px + T * 0.6, py);
              c.closePath();
              c.fill();
            }
          }
          if (openLeft) {
            c.fillStyle = withAlpha("#05070c", 0.55);
            const bite = 2 + Core.hash2(tx, ty * 2) * 5;
            poly(c, [[px, py], [px + bite, py + T * 0.35], [px + bite * 0.5, py + T * 0.7], [px + bite * 1.4, py + T]]);
            c.fill();
            c.fillStyle = withAlpha(theme.rim, 0.28);
            c.fillRect(px + bite * 0.5, py + 4, 1.4, T - 10);
          }
          if (openRight) {
            c.fillStyle = withAlpha("#05070c", 0.55);
            const bite = 2 + Core.hash2(tx * 5, ty * 3) * 5;
            poly(c, [[px + T, py], [px + T - bite, py + T * 0.4], [px + T - bite * 1.3, py + T * 0.75], [px + T - bite * 0.6, py + T]]);
            c.fill();
            c.fillStyle = withAlpha(theme.rim, 0.28);
            c.fillRect(px + T - bite * 0.8, py + 4, 1.4, T - 10);
          }
        } else if (ch === "=") {
          const slab = c.createLinearGradient(px, py, px, py + 11);
          slab.addColorStop(0, theme.rock[0]);
          slab.addColorStop(1, "#0b0e16");
          c.fillStyle = slab;
          c.fillRect(px, py + 2, T, 8);
          c.fillStyle = withAlpha(theme.rim, 0.8);
          c.fillRect(px, py + 2, T, 1.8);
          c.fillStyle = withAlpha(theme.accent, 0.16);
          c.fillRect(px, py + 3.8, T, 1);
          c.fillStyle = withAlpha("#000000", 0.35);
          c.fillRect(px, py + 9, T, 1.6);
          if (Core.hash2(tx, ty) > 0.55) {
            c.strokeStyle = withAlpha(theme.accent, 0.28);
            c.lineWidth = 1;
            c.beginPath();
            c.moveTo(px + T * 0.5, py + 10);
            c.lineTo(px + T * 0.5 + 2, py + 19);
            c.stroke();
          }
        } else if (ch === "^") {
          // шипы: тёмное тело с яркой кромкой, чтобы читались как опасность
          for (let k = 0; k < 3; k += 1) {
            const sx = px + 2 + k * 8;
            poly(c, [[sx, py + T], [sx + 4, py + T - 14], [sx + 8, py + T]]);
            c.fillStyle = "#0b0d14";
            c.fill();
            c.strokeStyle = withAlpha(theme.accent, 0.85);
            c.lineWidth = 1.2;
            c.stroke();
          }
          c.fillStyle = withAlpha(theme.accent, 0.5);
          for (let k = 0; k < 3; k += 1) {
            const sx = px + 2 + k * 8;
            poly(c, [[sx + 3.2, py + T - 1], [sx + 4, py + T - 12], [sx + 4.8, py + T - 1]]);
            c.fill();
          }
        }
      }
    }

    // провалы: без затенения шахты выглядят как окна в фон
    let floorRow = room.height - 1;
    for (let ty = 0; ty < room.height; ty += 1) {
      let solid = 0;
      for (let tx = 0; tx < room.width; tx += 1) {
        if (room.grid[ty][tx] === "#") solid += 1;
      }
      if (solid > room.width * 0.3) {
        floorRow = ty;
        break;
      }
    }
    for (let tx = 0; tx < room.width; tx += 1) {
      if (room.grid[floorRow][tx] === "#") continue;
      const top = floorRow * T;
      const shaft = c.createLinearGradient(0, top, 0, room.pixelH);
      shaft.addColorStop(0, withAlpha("#020306", 0.7));
      shaft.addColorStop(1, withAlpha("#020306", 0.95));
      c.fillStyle = shaft;
      c.fillRect(tx * T, top, T, room.pixelH - top);
      c.fillStyle = withAlpha("#05070c", 0.92);
      c.fillRect(tx * T, top, T, 2);
      c.fillStyle = withAlpha(theme.rim, 0.3);
      if (room.grid[floorRow][tx - 1] === "#") c.fillRect(tx * T, top, 1.4, room.pixelH - top);
      if (room.grid[floorRow][tx + 1] === "#") c.fillRect(tx * T + T - 1.4, top, 1.4, room.pixelH - top);
    }

    decorateRoom(c, room, theme);

    // скамья
    if (room.bench) {
      const bx = room.bench.x;
      const by = room.bench.y;
      c.fillStyle = "#0c0f16";
      c.fillRect(bx - 17, by - 9, 34, 5);
      c.fillStyle = theme.rock[0];
      c.fillRect(bx - 15, by - 4, 4, 8);
      c.fillRect(bx + 11, by - 4, 4, 8);
      c.strokeStyle = withAlpha(theme.accent, 0.75);
      c.lineWidth = 1.2;
      c.beginPath();
      c.moveTo(bx - 17, by - 9);
      c.lineTo(bx + 17, by - 9);
      c.stroke();
    }

    // колонны и фонари
    room.decor.forEach((d) => {
      const px = d.x * T;
      const py = d.y * T;
      if (d.kind === "|") {
        c.fillStyle = withAlpha(theme.rock[0], 0.85);
        c.fillRect(px + 6, py, T - 12, room.pixelH - py);
        c.fillStyle = withAlpha(theme.rim, 0.2);
        c.fillRect(px + 6, py, 2, room.pixelH - py);
      } else if (d.kind === "L") {
        c.strokeStyle = withAlpha(theme.rim, 0.7);
        c.lineWidth = 1.5;
        c.beginPath();
        c.moveTo(px + T / 2, py);
        c.lineTo(px + T / 2, py + 10);
        c.stroke();
        c.fillStyle = "#12161f";
        poly(c, [
          [px + T / 2 - 6, py + 10],
          [px + T / 2 + 6, py + 10],
          [px + T / 2 + 4, py + 20],
          [px + T / 2 - 4, py + 20],
        ]);
        c.fill();
        c.fillStyle = withAlpha(theme.accent, 0.8);
        c.fillRect(px + T / 2 - 3, py + 13, 6, 5);
      }
    });

    // дверь
    if (room.door) {
      const dx = room.door.x;
      const dy = room.door.y;
      c.fillStyle = "#05070c";
      roundRect(c, dx - 13, dy - 40, 26, 40, 12);
      c.fill();
      c.strokeStyle = withAlpha(theme.accent, 0.65);
      c.lineWidth = 1.6;
      roundRect(c, dx - 13, dy - 40, 26, 40, 12);
      c.stroke();
      c.fillStyle = withAlpha(theme.accent, 0.14);
      roundRect(c, dx - 9, dy - 36, 18, 36, 9);
      c.fill();
    }

    cached = canvas;
    roomCache.set(key, cached);
    return cached;
  }

  // Сталактиты под нависающим камнем и щебень на платформах — комнаты перестают
  // выглядеть пустыми коробками.
  function decorateRoom(c, room, theme) {
    const T = Core.TILE;
    for (let ty = 0; ty < room.height; ty += 1) {
      for (let tx = 0; tx < room.width; tx += 1) {
        const ch = room.grid[ty][tx];
        const px = tx * T;
        const py = ty * T;
        const below = ty + 1 < room.height ? room.grid[ty + 1][tx] : "#";
        const n = Core.hash2(tx * 3.1 + 7, ty * 5.7 + 3);

        if (ch === "#" && below !== "#" && below !== "=" && n > 0.52) {
          const len = 7 + n * 14;
          c.fillStyle = withAlpha(theme.rock[0], 0.95);
          poly(c, [[px + 3, py + T - 1], [px + T * 0.5, py + T + len], [px + T - 3, py + T - 1]]);
          c.fill();
          c.fillStyle = withAlpha(theme.rim, 0.22);
          c.fillRect(px + T * 0.5 - 0.7, py + T - 1, 1.4, len * 0.72);
        } else if (ch === "=" && n > 0.6) {
          c.fillStyle = withAlpha(theme.rock[0], 0.9);
          const rx = px + 4 + n * (T - 12);
          poly(c, [[rx, py + 2], [rx + 4, py - 3 - n * 2], [rx + 8, py + 2]]);
          c.fill();
        } else if (ch === "." && ty + 1 < room.height
          && (room.grid[ty + 1][tx] === "#" || room.grid[ty + 1][tx] === "=") && n > 0.78) {
          c.fillStyle = withAlpha(theme.rim, 0.18);
          c.fillRect(px + 3 + n * (T - 9), py + T - 4, 5, 3);
        }
      }
    }
  }

  // ------------------------------------------------------------- герой
  function drawHero(ctx, p, hero, time) {
    const s = 1;
    ctx.save();
    ctx.translate(p.x, p.y);

    // тень
    ctx.globalAlpha = 0.35;
    ctx.fillStyle = "#000";
    ctx.beginPath();
    ctx.ellipse(0, 15 * s, 11, 3.2, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.globalAlpha = 1;

    if (p.dead) ctx.globalAlpha = Math.max(0, p.deathTimer / 0.8);

    ctx.scale(p.facing < 0 ? -1 : 1, 1);

    if (p.hurtFlash > 0 && Math.floor(p.hurtFlash * 40) % 2 === 0) {
      ctx.globalAlpha *= 0.55;
    }

    const run = p.grounded ? Math.abs(p.vx) / hero.speed : 0;
    const bob = Math.sin(time * 12) * run * 1.6;
    const sway = Math.sin(time * 3.2) * 1.5 + Core.clamp(p.vx / hero.speed, -1, 1) * 2.4;
    const airborne = !p.grounded;
    const dashLean = p.dashing ? 4 : 0;

    ctx.translate(dashLean * 0.4, bob);

    // плащ
    const hem = airborne ? 16 : 15;
    const flare = p.dashing ? 7 : 3 + run * 3;
    ctx.fillStyle = hero.cloak;
    poly(ctx, [
      [-8, -12],
      [-6.5 + sway * 0.4, -2],
      [-9 - flare, hem * 0.72 + sway],
      [-4, hem + sway * 1.2],
      [0.5, hem * 0.86 + sway],
      [5, hem + sway * 1.4],
      [8 + flare, hem * 0.66 + sway],
      [6.5, -2],
      [8, -12],
    ]);
    ctx.fill();
    ctx.strokeStyle = withAlpha(hero.horn, 0.42);
    ctx.lineWidth = 1.1;
    ctx.stroke();

    ctx.fillStyle = withAlpha("#000000", 0.28);
    poly(ctx, [
      [7, -12],
      [6.5, -2],
      [8 + flare, hem * 0.66 + sway],
      [4, hem * 0.9 + sway],
      [5.4, -4],
    ]);
    ctx.fill();

    // туловище
    ctx.fillStyle = hero.cloakDark;
    roundRect(ctx, -6.4, -13, 12.8, 12, 5);
    ctx.fill();

    // наплечники
    ctx.fillStyle = hero.horn;
    ctx.globalAlpha *= 0.9;
    ctx.beginPath();
    ctx.ellipse(-5.4, -11.6, 3.2, 2.4, -0.3, 0, Math.PI * 2);
    ctx.fill();
    ctx.beginPath();
    ctx.ellipse(5.4, -11.6, 3.2, 2.4, 0.3, 0, Math.PI * 2);
    ctx.fill();
    ctx.globalAlpha = p.dead ? Math.max(0, p.deathTimer / 0.8) : 1;

    // голова
    ctx.fillStyle = hero.mask;
    ctx.beginPath();
    ctx.ellipse(0.6, -19, 7.4, 7.8, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.strokeStyle = withAlpha(hero.horn, 0.55);
    ctx.lineWidth = 0.9;
    ctx.stroke();
    ctx.fillStyle = withAlpha(hero.horn, 0.16);
    ctx.beginPath();
    ctx.ellipse(0.6, -19, 10.5, 10.5, 0, 0, Math.PI * 2);
    ctx.fill();

    // рога
    ctx.fillStyle = hero.horn;
    ctx.strokeStyle = hero.horn;
    ctx.lineWidth = 2;
    ctx.lineCap = "round";
    if (hero.horns === "crest") {
      poly(ctx, [[-6, -24], [-2, -33], [1, -25]]);
      ctx.fill();
      poly(ctx, [[6, -24], [3, -33], [0, -25]]);
      ctx.fill();
    } else if (hero.horns === "antler") {
      ctx.beginPath();
      ctx.moveTo(-5, -24);
      ctx.quadraticCurveTo(-11, -31, -7, -35);
      ctx.moveTo(-8, -29);
      ctx.lineTo(-12, -31);
      ctx.moveTo(5, -24);
      ctx.quadraticCurveTo(11, -31, 7, -35);
      ctx.moveTo(8, -29);
      ctx.lineTo(12, -31);
      ctx.stroke();
    } else if (hero.horns === "crystal") {
      poly(ctx, [[-6, -23], [-9, -34], [-2, -25]]);
      ctx.fill();
      poly(ctx, [[6, -23], [9, -34], [2, -25]]);
      ctx.fill();
      poly(ctx, [[0, -25], [2, -37], [4, -25]]);
      ctx.fill();
    } else if (hero.horns === "helm") {
      ctx.fillRect(-7, -25, 14, 3);
      poly(ctx, [[-7, -25], [-8, -31], [-3, -27]]);
      ctx.fill();
      poly(ctx, [[7, -25], [8, -31], [3, -27]]);
      ctx.fill();
    } else {
      ctx.beginPath();
      ctx.moveTo(-7, -22);
      ctx.quadraticCurveTo(-12, -16, -8, -8);
      ctx.moveTo(7, -22);
      ctx.quadraticCurveTo(12, -16, 8, -8);
      ctx.stroke();
      poly(ctx, [[-4, -25], [0, -34], [4, -25]]);
      ctx.fill();
    }

    // глаза
    ctx.fillStyle = "#0a0d14";
    ctx.beginPath();
    ctx.ellipse(-2.4, -19.2, 1.5, 2.4, 0.18, 0, Math.PI * 2);
    ctx.ellipse(3.4, -19.2, 1.5, 2.4, -0.18, 0, Math.PI * 2);
    ctx.fill();

    // гвоздь
    if (p.attackTimer > 0 || p.attackRecover > 0) {
      const prog = 1 - Core.clamp(p.attackTimer / p.attackDuration, 0, 1);
      const dir = p.attackDir;
      ctx.save();
      const cx = dir === "up" ? 2 : dir === "down" ? 2 : 9;
      const cy = dir === "up" ? -24 : dir === "down" ? 6 : -8;
      ctx.translate(cx, cy);
      let ang = dir === "up" ? -1.35 : dir === "down" ? 1.35 : 0;
      ang += (0.6 - prog * 1.5) * (dir === "up" || dir === "down" ? 0.5 : 1);
      ctx.rotate(ang);
      ctx.fillStyle = "#d8e4f5";
      poly(ctx, [[0, -1.6], [30, -1.2], [34, 0], [30, 1.2], [0, 1.6]]);
      ctx.fill();
      ctx.fillStyle = withAlpha(hero.horn, 0.9);
      ctx.fillRect(-6, -2, 7, 4);
      ctx.restore();
    } else {
      // клинок за спиной
      ctx.save();
      ctx.translate(-3, -4);
      ctx.rotate(-0.9);
      ctx.fillStyle = withAlpha("#c9d6ea", 0.65);
      ctx.fillRect(-1.4, -14, 2.8, 22);
      ctx.restore();
    }

    // руки
    ctx.strokeStyle = hero.cloakDark;
    ctx.lineWidth = 3;
    ctx.beginPath();
    const armSwing = Math.sin(time * 12) * run * 3;
    ctx.moveTo(-5, -10);
    ctx.lineTo(-7 - armSwing * 0.3, -3);
    ctx.moveTo(5, -10);
    ctx.lineTo(7 + armSwing * 0.5, -4);
    ctx.stroke();

    // ноги
    if (!airborne) {
      ctx.strokeStyle = "#141a25";
      ctx.lineWidth = 3.2;
      const swing = Math.sin(time * 13) * run * 5;
      ctx.beginPath();
      ctx.moveTo(-3, 2);
      ctx.lineTo(-3 + swing, 13);
      ctx.moveTo(3, 2);
      ctx.lineTo(3 - swing, 13);
      ctx.stroke();
    } else {
      ctx.strokeStyle = "#141a25";
      ctx.lineWidth = 3.2;
      ctx.beginPath();
      ctx.moveTo(-3, 2);
      ctx.lineTo(-6, 9);
      ctx.moveTo(3, 2);
      ctx.lineTo(6, 8);
      ctx.stroke();
    }

    // фокус: лечимся, вокруг собирается душа
    if (p.focusing) {
      const t = Core.clamp(p.focusTimer / p.focusNeed, 0, 1);
      ctx.globalCompositeOperation = "lighter";
      for (let i = 0; i < 8; i += 1) {
        const a = time * 2.6 + (i / 8) * Math.PI * 2;
        const r = 26 - t * 18;
        ctx.fillStyle = withAlpha(hero.trail, 0.5 * t + 0.12);
        ctx.beginPath();
        ctx.arc(Math.cos(a) * r, Math.sin(a) * r * 0.9 - 6, 2 + t * 1.6, 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.globalCompositeOperation = "source-over";
    }

    ctx.restore();
  }

  // ------------------------------------------------------------- враги
  function drawEnemy(ctx, e, theme, time) {
    ctx.save();
    ctx.translate(e.x, e.y);
    const flash = e.flash > 0;
    ctx.scale(e.facing < 0 ? -1 : 1, 1);

    if (e.dying) ctx.globalAlpha = Math.max(0, e.deathTimer / 0.45);

    if (e.kind === "crawler") {
      ctx.globalAlpha *= 0.4;
      ctx.fillStyle = "#000";
      ctx.beginPath();
      ctx.ellipse(0, 8, 12, 3, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.globalAlpha = e.dying ? Math.max(0, e.deathTimer / 0.45) : 1;

      ctx.strokeStyle = flash ? "#fff" : theme.rim;
      ctx.lineWidth = 2;
      for (let i = -1; i <= 1; i += 2) {
        for (let k = 0; k < 3; k += 1) {
          const ph = Math.sin(time * 9 + k * 1.6 + i);
          ctx.beginPath();
          ctx.moveTo(i * 5 + k * 3 * i - 4 * i, 2);
          ctx.lineTo(i * (8 + k * 2) + ph * 2, 9);
          ctx.stroke();
        }
      }

      ctx.fillStyle = flash ? "#fff" : "#1a1622";
      ctx.beginPath();
      ctx.ellipse(0, -2, 12, 8, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.strokeStyle = flash ? "#fff" : withAlpha(theme.rim, 0.9);
      ctx.lineWidth = 1.4;
      ctx.stroke();
      ctx.fillStyle = withAlpha(theme.accent, 0.9);
      ctx.beginPath();
      ctx.ellipse(-4, -5, 1.8, 2.2, 0, 0, Math.PI * 2);
      ctx.ellipse(3, -5, 1.8, 2.2, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = withAlpha(theme.accent, 0.35);
      ctx.beginPath();
      ctx.ellipse(0, -8, 6, 2.2, 0, 0, Math.PI * 2);
      ctx.fill();
    } else if (e.kind === "flyer") {
      const flap = Math.sin(time * 16) * 0.5;
      ctx.globalAlpha *= 0.85;
      ctx.fillStyle = withAlpha(theme.accent, 0.22);
      ctx.beginPath();
      ctx.ellipse(-14, -12, 3, 1.6, -0.4, 0, Math.PI * 2);
      ctx.ellipse(10, -16, 3, 1.6, 0.4, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = withAlpha(theme.accent, 0.12);
      ctx.beginPath();
      ctx.ellipse(-22, -8, 2.4, 1.4, -0.4, 0, Math.PI * 2);
      ctx.fill();
      ctx.globalAlpha = e.dying ? Math.max(0, e.deathTimer / 0.45) : 1;

      ctx.fillStyle = flash ? "#fff" : "#191423";
      ctx.save();
      ctx.rotate(flap * 0.2);
      ctx.beginPath();
      ctx.ellipse(0, -4, 9, 6, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.restore();
      ctx.strokeStyle = flash ? "#fff" : withAlpha(theme.rim, 0.9);
      ctx.lineWidth = 1.2;
      ctx.beginPath();
      ctx.ellipse(0, -4, 9, 6, 0, 0, Math.PI * 2);
      ctx.stroke();

      // крылья
      ctx.fillStyle = withAlpha(theme.accent, 0.5);
      for (let i = -1; i <= 1; i += 2) {
        ctx.save();
        ctx.rotate(i * (0.5 + flap));
        ctx.beginPath();
        ctx.ellipse(i * 8, -10, 9, 3.4, i * 0.4, 0, Math.PI * 2);
        ctx.fill();
        ctx.restore();
      }
      ctx.fillStyle = withAlpha(theme.accent, 0.95);
      ctx.beginPath();
      ctx.arc(-3, -6, 1.5, 0, Math.PI * 2);
      ctx.arc(3, -6, 1.5, 0, Math.PI * 2);
      ctx.fill();
    } else {
      // spitter
      ctx.globalAlpha *= 0.4;
      ctx.fillStyle = "#000";
      ctx.beginPath();
      ctx.ellipse(0, 7, 9, 3, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.globalAlpha = e.dying ? Math.max(0, e.deathTimer / 0.45) : 1;

      ctx.strokeStyle = withAlpha(theme.rim, 0.8);
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.moveTo(-6, 7);
      ctx.quadraticCurveTo(-9, 0, -4, -4);
      ctx.moveTo(6, 7);
      ctx.quadraticCurveTo(9, 0, 4, -4);
      ctx.stroke();

      const open = e.charge > 0 ? Core.clamp(1 - e.charge / e.chargeTime, 0, 1) : 0;
      ctx.fillStyle = flash ? "#fff" : "#1b1626";
      ctx.beginPath();
      ctx.ellipse(0, -5, 8, 9, 0, 0, Math.PI * 2);
      ctx.fill();

      for (let i = 0; i < 5; i += 1) {
        const a = -Math.PI / 2 + (i - 2) * (0.34 + open * 0.3);
        ctx.save();
        ctx.translate(0, -5);
        ctx.rotate(a + Math.PI / 2);
        ctx.fillStyle = withAlpha(theme.rim, 0.85);
        poly(ctx, [[-2.4, -9], [2.4, -9], [0, -15 - open * 3]]);
        ctx.fill();
        ctx.restore();
      }

      ctx.fillStyle = withAlpha(theme.accent, 0.9);
      ctx.beginPath();
      ctx.arc(0, -4, 2.2 + open * 2.4, 0, Math.PI * 2);
      ctx.fill();
    }

    // полоска здоровья над тем, кто уже получил удар
    if (e.hp < e.maxHp && !e.dying) {
      const w = 22;
      ctx.fillStyle = withAlpha("#000", 0.55);
      ctx.fillRect(-w / 2, -20, w, 2.6);
      ctx.fillStyle = withAlpha(theme.accent, 0.95);
      ctx.fillRect(-w / 2, -20, w * (e.hp / e.maxHp), 2.6);
    }

    ctx.restore();
  }

  // ------------------------------------------------------------- босс
  // Фигура босса нарисована ростом ART_H от ступней; масштабируем её под хитбокс,
  // иначе спрайт висит над полом, а удары попадают в пустоту.
  const BOSS_ART_H = 86;

  function drawBoss(ctx, b, code, theme, time) {
    const flash = b.flash > 0;
    const k = b.h / BOSS_ART_H;
    ctx.save();
    ctx.translate(b.x, b.y + b.h / 2);
    ctx.scale((b.facing < 0 ? -1 : 1) * k, k);
    if (b.dying) ctx.globalAlpha = Math.max(0, b.deathTimer / 1.4);

    ctx.globalAlpha *= 0.4;
    ctx.fillStyle = "#000";
    ctx.beginPath();
    ctx.ellipse(0, 0, 34, 6, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.globalAlpha = b.dying ? Math.max(0, b.deathTimer / 1.4) : 1;

    const breathe = Math.sin(time * 2.2) * 1.6;
    const enraged = b.phase >= 2;

    // аура: мягкое свечение, у телеграфа — пульсирующее кольцо
    const auraColor = code === "A" ? "#ff4d5e" : theme.accent;
    const pulse = 0.92 + Math.sin(time * 1.7) * 0.08;
    ctx.globalCompositeOperation = "lighter";
    const aura = ctx.createRadialGradient(0, -34, 6, 0, -34, 56 * pulse);
    aura.addColorStop(0, withAlpha(auraColor, b.telegraph > 0 ? 0.3 : 0.14));
    aura.addColorStop(0.65, withAlpha(auraColor, b.telegraph > 0 ? 0.12 : 0.05));
    aura.addColorStop(1, withAlpha(auraColor, 0));
    ctx.fillStyle = aura;
    ctx.beginPath();
    ctx.ellipse(0, -34, 56 * pulse, 60 * pulse, 0, 0, Math.PI * 2);
    ctx.fill();
    if (b.telegraph > 0) {
      const blink = 0.35 + 0.45 * Math.abs(Math.sin(time * 14));
      ctx.strokeStyle = withAlpha(auraColor, blink);
      ctx.lineWidth = 2.5;
      ctx.lineCap = "round";
      const spin = time * 2.4;
      for (let k = 0; k < 3; k += 1) {
        const start = spin + k * (Math.PI * 2 / 3);
        ctx.beginPath();
        ctx.arc(0, -32, 46 + Math.sin(time * 12) * 2, start, start + 1.15);
        ctx.stroke();
      }
    }
    ctx.globalCompositeOperation = "source-over";

    // плащ: рваный подол + контровой свет, чтобы силуэт читался на камне
    const cloak = [
      [-20, -46 + breathe * 0.3],
      [-26, -6],
      [-21, 2],
      [-16, -3],
      [-12, 7],
      [-7, 0],
      [-2, 9],
      [3, 1],
      [8, 8],
      [13, -2],
      [18, 6],
      [22, -3],
      [26, -8],
      [20, -46 + breathe * 0.3],
    ];
    ctx.fillStyle = flash ? "#fff" : "#181022";
    poly(ctx, cloak);
    ctx.fill();
    ctx.strokeStyle = withAlpha(theme.rim, 0.4);
    ctx.lineWidth = 1.6;
    ctx.stroke();

    // мантия
    ctx.fillStyle = flash ? "#fff" : "#241a33";
    poly(ctx, [
      [-22, -44 + breathe * 0.3],
      [-10, -50 + breathe],
      [10, -50 + breathe],
      [22, -44 + breathe * 0.3],
      [16, -32 + breathe],
      [-16, -32 + breathe],
    ]);
    ctx.fill();
    ctx.strokeStyle = withAlpha(theme.rim, 0.3);
    ctx.lineWidth = 1.2;
    ctx.stroke();

    // ядро в груди
    ctx.globalCompositeOperation = "lighter";
    const core = ctx.createRadialGradient(0, -30 + breathe, 1, 0, -30 + breathe, 14);
    core.addColorStop(0, withAlpha(auraColor, 0.5));
    core.addColorStop(1, withAlpha(auraColor, 0));
    ctx.fillStyle = core;
    ctx.beginPath();
    ctx.arc(0, -30 + breathe, 14, 0, Math.PI * 2);
    ctx.fill();
    ctx.globalCompositeOperation = "source-over";

    // корпус
    ctx.fillStyle = flash ? "#fff" : "#1b1526";
    roundRect(ctx, -16, -52 + breathe, 32, 34, 12);
    ctx.fill();

    // голова и корона
    ctx.fillStyle = flash ? "#fff" : "#0e0a15";
    ctx.beginPath();
    ctx.ellipse(0, -58 + breathe, 12, 12.5, 0, 0, Math.PI * 2);
    ctx.fill();

    ctx.fillStyle = withAlpha(theme.rim, 0.95);
    ctx.strokeStyle = withAlpha("#05070c", 0.7);
    ctx.lineWidth = 1.2;
    if (code === "E") {
      poly(ctx, [[-11, -66], [-6, -76], [0, -68], [6, -76], [11, -66]]);
      ctx.fill();
    } else if (code === "D") {
      ctx.beginPath();
      ctx.moveTo(-13, -64);
      ctx.quadraticCurveTo(0, -84, 13, -64);
      ctx.lineTo(13, -60);
      ctx.quadraticCurveTo(0, -72, -13, -60);
      ctx.closePath();
      ctx.fill();
    } else if (code === "C") {
      poly(ctx, [[-4, -68], [-9, -84], [0, -74], [9, -84], [4, -68]]);
      ctx.fill();
    } else if (code === "B") {
      ctx.fillRect(-13, -70, 26, 6);
      poly(ctx, [[-13, -70], [-17, -82], [-8, -74]]);
      ctx.fill();
      poly(ctx, [[13, -70], [17, -82], [8, -74]]);
      ctx.fill();
    } else {
      poly(ctx, [[-13, -66], [-9, -80], [-3, -70], [0, -84], [3, -70], [9, -80], [13, -66]]);
      ctx.fill();
    }

    // глаза
    ctx.fillStyle = withAlpha(theme.accent, enraged ? 1 : 0.85);
    ctx.beginPath();
    ctx.ellipse(-4.5, -58 + breathe, 2.2, 2.8, 0.2, 0, Math.PI * 2);
    ctx.ellipse(4.5, -58 + breathe, 2.2, 2.8, -0.2, 0, Math.PI * 2);
    ctx.fill();
    if (enraged) {
      ctx.globalCompositeOperation = "lighter";
      ctx.fillStyle = withAlpha(theme.accent, 0.35);
      ctx.beginPath();
      ctx.arc(-4.5, -58 + breathe, 7, 0, Math.PI * 2);
      ctx.arc(4.5, -58 + breathe, 7, 0, Math.PI * 2);
      ctx.fill();
      ctx.globalCompositeOperation = "source-over";
    }

    // оружие
    ctx.save();
    ctx.translate(18, -34);
    const swing = b.attackAnim || 0;
    ctx.rotate(-0.6 + Math.sin(swing * Math.PI) * 1.6);
    ctx.fillStyle = withAlpha("#c8d4e8", 0.9);
    if (code === "E") {
      ctx.fillRect(-2, -40, 4, 42);
      ctx.fillStyle = withAlpha(theme.rim, 0.9);
      ctx.fillRect(-9, 0, 18, 5);
    } else if (code === "D" || code === "A") {
      ctx.beginPath();
      ctx.moveTo(0, 4);
      ctx.quadraticCurveTo(24, -12, 12, -42);
      ctx.quadraticCurveTo(10, -14, -2, 2);
      ctx.closePath();
      ctx.fill();
    } else if (code === "C") {
      poly(ctx, [[0, 4], [10, -42], [4, -4]]);
      ctx.fill();
    } else {
      ctx.fillStyle = withAlpha("#8a9099", 0.95);
      ctx.fillRect(-4, -34, 8, 36);
      ctx.fillRect(-14, -40, 28, 12);
    }
    ctx.restore();

    // трещины во второй фазе
    if (enraged) {
      ctx.strokeStyle = withAlpha(theme.accent, 0.6);
      ctx.lineWidth = 1.2;
      ctx.beginPath();
      ctx.moveTo(-8, -50);
      ctx.lineTo(-2, -40);
      ctx.lineTo(-7, -30);
      ctx.moveTo(9, -46);
      ctx.lineTo(4, -36);
      ctx.stroke();
    }

    ctx.restore();
  }

  // ------------------------------------------------------------- эффекты
  function drawSlash(ctx, p, hero) {
    if (p.attackTimer <= 0) return;
    const prog = 1 - Core.clamp(p.attackTimer / p.attackDuration, 0, 1);
    const alpha = Math.sin(prog * Math.PI) * 0.9;
    ctx.save();
    ctx.translate(p.x, p.y);
    ctx.scale(p.facing < 0 ? -1 : 1, 1);
    ctx.globalCompositeOperation = "lighter";
    ctx.rotate(p.attackDir === "up" ? -Math.PI / 2 : p.attackDir === "down" ? Math.PI / 2 : 0);
    ctx.strokeStyle = withAlpha(hero.trail, alpha);
    ctx.lineWidth = 3.4;
    ctx.beginPath();
    const r = 30;
    const start = -0.85 + prog * 0.5;
    ctx.arc(6, -6, r, start, start + 1.5);
    ctx.stroke();
    ctx.strokeStyle = withAlpha("#ffffff", alpha * 0.7);
    ctx.lineWidth = 1.4;
    ctx.beginPath();
    ctx.arc(6, -6, r + 3, start, start + 1.5);
    ctx.stroke();
    ctx.globalCompositeOperation = "source-over";
    ctx.restore();
  }

  function drawProjectile(ctx, pr, theme, time) {
    const color = pr.color || theme.accent;
    ctx.save();
    ctx.translate(pr.x, pr.y);
    const speed = Math.hypot(pr.vx, pr.vy) || 1;
    const dirX = pr.vx / speed;
    const dirY = pr.vy / speed;
    const tail = Core.clamp(speed * 0.12, 8, 34);

    ctx.globalCompositeOperation = "lighter";
    const trail = ctx.createLinearGradient(0, 0, -dirX * tail, -dirY * tail);
    trail.addColorStop(0, withAlpha(color, 0.55));
    trail.addColorStop(1, withAlpha(color, 0));
    ctx.strokeStyle = trail;
    ctx.lineWidth = pr.r * 1.5;
    ctx.lineCap = "round";
    ctx.beginPath();
    ctx.moveTo(0, 0);
    ctx.lineTo(-dirX * tail, -dirY * tail);
    ctx.stroke();

    const glow = ctx.createRadialGradient(0, 0, 0, 0, 0, pr.r * 2.6);
    glow.addColorStop(0, withAlpha(color, 0.85));
    glow.addColorStop(0.45, withAlpha(color, 0.3));
    glow.addColorStop(1, withAlpha(color, 0));
    ctx.fillStyle = glow;
    ctx.beginPath();
    ctx.arc(0, 0, pr.r * 2.6, 0, Math.PI * 2);
    ctx.fill();

    const a = 0.75 + Math.sin(time * 18) * 0.2;
    ctx.fillStyle = withAlpha("#f4f8ff", a);
    ctx.beginPath();
    ctx.arc(0, 0, pr.r * 0.62, 0, Math.PI * 2);
    ctx.fill();
    ctx.globalCompositeOperation = "source-over";
    ctx.restore();
  }

  function drawParticle(ctx, p) {
    const a = Core.clamp(p.life / p.maxLife, 0, 1);
    ctx.globalAlpha = a;
    ctx.fillStyle = p.color;
    if (p.kind === "spark") {
      ctx.save();
      ctx.translate(p.x, p.y);
      ctx.rotate(p.angle);
      ctx.fillRect(-p.size * 1.6, -p.size * 0.4, p.size * 3.2, p.size * 0.8);
      ctx.restore();
    } else if (p.kind === "ring") {
      ctx.strokeStyle = p.color;
      ctx.lineWidth = Math.max(0.6, 2 * a);
      ctx.beginPath();
      ctx.arc(p.x, p.y, p.size * (2.4 - a * 1.4), 0, Math.PI * 2);
      ctx.stroke();
    } else if (p.kind === "soul") {
      ctx.globalCompositeOperation = "lighter";
      ctx.beginPath();
      ctx.arc(p.x, p.y, p.size, 0, Math.PI * 2);
      ctx.fill();
      ctx.globalCompositeOperation = "source-over";
    } else {
      ctx.beginPath();
      ctx.arc(p.x, p.y, p.size * a, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.globalAlpha = 1;
  }

  // ------------------------------------------------------------- HUD
  function drawMasks(ctx, x, y, hp, max, hero, time, theme) {
    for (let i = 0; i < max; i += 1) {
      const cx = x + i * 22;
      const alive = i < hp;
      ctx.save();
      ctx.translate(cx, y);
      if (alive) {
        ctx.fillStyle = hero.mask;
        ctx.beginPath();
        ctx.ellipse(0, 0, 8, 9, 0, 0, Math.PI * 2);
        ctx.fill();
        ctx.strokeStyle = withAlpha("#0a0e16", 0.85);
        ctx.lineWidth = 1.4;
        ctx.stroke();
        ctx.fillStyle = withAlpha("#0a0e16", 0.8);
        ctx.beginPath();
        ctx.ellipse(-2.6, -1, 1.3, 2, 0.15, 0, Math.PI * 2);
        ctx.ellipse(2.6, -1, 1.3, 2, -0.15, 0, Math.PI * 2);
        ctx.fill();
        ctx.fillStyle = withAlpha(hero.horn, 0.5);
        ctx.beginPath();
        ctx.ellipse(0, 6, 3, 1.2, 0, 0, Math.PI * 2);
        ctx.fill();
        if (theme) {
          ctx.strokeStyle = withAlpha(theme.rim, 0.4);
          ctx.lineWidth = 1;
          ctx.beginPath();
          ctx.ellipse(0, 0, 10.5, 11.5, 0, 0, Math.PI * 2);
          ctx.stroke();
        }
      } else {
        ctx.strokeStyle = withAlpha(hero.mask, 0.28);
        ctx.lineWidth = 1.3;
        ctx.beginPath();
        ctx.ellipse(0, 0, 8, 9, 0, 0, Math.PI * 2);
        ctx.stroke();
        if (Math.sin(time * 3 + i) > 0.75) {
          ctx.strokeStyle = withAlpha(hero.trail, 0.35);
          ctx.beginPath();
          ctx.moveTo(-4, -6);
          ctx.lineTo(4, 6);
          ctx.stroke();
        }
      }
      ctx.restore();
    }
  }

  function drawSoul(ctx, x, y, soul, max, hero, time, theme) {
    ctx.save();
    ctx.translate(x, y);
    const pct = Core.clamp(soul / max, 0, 1);
    ctx.fillStyle = withAlpha("#05070c", 0.75);
    ctx.beginPath();
    ctx.arc(0, 0, 19, 0, Math.PI * 2);
    ctx.fill();
    ctx.strokeStyle = withAlpha(theme ? theme.rim : hero.mask, 0.55);
    ctx.lineWidth = 1.6;
    ctx.beginPath();
    ctx.arc(0, 0, 19, 0, Math.PI * 2);
    ctx.stroke();

    if (pct > 0) {
      ctx.save();
      ctx.beginPath();
      ctx.arc(0, 0, 16.4, 0, Math.PI * 2);
      ctx.clip();
      ctx.globalCompositeOperation = "lighter";
      const level = -16 + pct * 32;
      const wob = Math.sin(time * 4) * 1.6;
      ctx.fillStyle = withAlpha(theme ? theme.accent : hero.trail, 0.55);
      ctx.beginPath();
      ctx.moveTo(-18, level + wob);
      for (let i = -18; i <= 18; i += 3) {
        ctx.lineTo(i, level + Math.sin(time * 5 + i * 0.5) * 2.2);
      }
      ctx.lineTo(18, 20);
      ctx.lineTo(-18, 20);
      ctx.closePath();
      ctx.fill();
      ctx.fillStyle = withAlpha("#ffffff", 0.25 * pct);
      ctx.beginPath();
      ctx.arc(0, 0, 12, 0, Math.PI * 2);
      ctx.fill();
      ctx.restore();
    }
    ctx.restore();
  }

  function drawBossBar(ctx, boss, theme, view, name) {
    const w = Math.min(320, view.w * 0.62);
    const x = (view.w - w) / 2;
    const y = view.portrait ? 112 : 62;
    ctx.save();
    ctx.globalAlpha = 0.9;
    ctx.fillStyle = withAlpha("#05070c", 0.7);
    ctx.fillRect(x, y, w, 5);
    ctx.fillStyle = withAlpha(theme.accent, 0.9);
    ctx.fillRect(x, y, w * Core.clamp(boss.hp / boss.maxHp, 0, 1), 5);
    ctx.strokeStyle = withAlpha(theme.rim, 0.6);
    ctx.lineWidth = 1;
    ctx.strokeRect(x, y, w, 5);
    ctx.fillStyle = withAlpha(theme.fog, 0.5);
    ctx.font = "italic 11px Georgia, 'Times New Roman', serif";
    ctx.textAlign = "center";
    ctx.fillText(name, view.w / 2, y - 8);
    ctx.restore();
  }

  function vignette(ctx, view, theme) {
    const g = ctx.createRadialGradient(
      view.w / 2, view.h / 2, view.h * 0.35,
      view.w / 2, view.h / 2, view.h * 0.92,
    );
    g.addColorStop(0, withAlpha("#000", 0));
    g.addColorStop(1, withAlpha("#000", 0.55));
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, view.w, view.h);
    ctx.fillStyle = withAlpha(theme.fog, 0.02);
    ctx.fillRect(0, 0, view.w, view.h);
  }

  // ------------------------------------------------------------- утилиты
  function withAlpha(hex, alpha) {
    let h = hex.replace("#", "");
    if (h.length === 3) h = h[0] + h[0] + h[1] + h[1] + h[2] + h[2];
    const r = parseInt(h.slice(0, 2), 16);
    const g = parseInt(h.slice(2, 4), 16);
    const b = parseInt(h.slice(4, 6), 16);
    return `rgba(${r},${g},${b},${alpha})`;
  }

  function mixColor(a, b, t) {
    const pa = a.replace("#", "");
    const pb = b.replace("#", "");
    const out = [0, 2, 4].map((i) => {
      const va = parseInt(pa.slice(i, i + 2), 16);
      const vb = parseInt(pb.slice(i, i + 2), 16);
      return Math.round(Core.lerp(va, vb, t));
    });
    return `rgb(${out[0]},${out[1]},${out[2]})`;
  }

  Object.assign(Art, {
    backdrop,
    roomCanvas,
    drawHero,
    drawEnemy,
    drawBoss,
    drawSlash,
    drawProjectile,
    drawParticle,
    drawMasks,
    drawSoul,
    drawBossBar,
    vignette,
    withAlpha,
    roundRect,
  });

  window.Art = Art;
})();
