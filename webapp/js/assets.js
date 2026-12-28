/* assets.js — загрузка пиксельных ассетов и перекраска под палитры данжей. */
(() => {
  "use strict";

  const BASE = "/static/assets";
  const SRC = {
    tiles: `${BASE}/tiles/tiles_stone.png`,
    props: `${BASE}/tiles/props.png`,
    torch: `${BASE}/tiles/anim_torch.png`,
    door: `${BASE}/tiles/anim_door_v_stone.png`,
    knight: `${BASE}/sprites/knight.png`,
    slime: `${BASE}/sprites/slime.png`,
  };

  /* Спрайты из пака цветные (синий рыцарь, зелёный слизень), а игре нужен
     мрачный монохром: каждый пиксель уходит в ближайшую ступень рампы. */
  const RAMPS = {
    hero: ["#080b11", "#161d2a", "#2d3749", "#5d6b85", "#a9b7cd", "#eef4ff"],
    crawler: ["#080b0c", "#141f1c", "#2a3d33", "#4d6653", "#8aa785", "#e2efdd"],
    flyer: ["#0a0912", "#1d1a2c", "#3a3452", "#665d86", "#a99fc4", "#f0ecff"],
    spitter: ["#0c0a08", "#231a12", "#453224", "#6f5540", "#ab8a68", "#f2e2ca"],
    charger: ["#140806", "#2e120c", "#5a2318", "#8c3a24", "#c86a4a", "#ffd6c2"],
    bomber: ["#141005", "#2e2308", "#57430f", "#8a6b18", "#c9a227", "#fff0b0"],
    weaver: ["#0b0912", "#1c1730", "#362c58", "#584a8a", "#9b8cff", "#efecff"],
    boss: ["#0b0709", "#241216", "#4b2029", "#7d3543", "#bd6472", "#ffe1e4"],
    bossD: ["#080b09", "#13251c", "#264736", "#3f7357", "#79b391", "#dcf7e6"],
    bossC: ["#090a12", "#171a2c", "#2c3154", "#4a5182", "#8790c9", "#e4e8ff"],
    bossB: ["#0d0906", "#26160c", "#4a2a12", "#7a451c", "#bd7a34", "#ffe0a8"],
    bossA: ["#0f0709", "#2a0f14", "#521d25", "#833039", "#c4555f", "#ffdfe1"],
    bossE: ["#07090c", "#121c26", "#243849", "#3f5d75", "#7ea5bd", "#e6f6ff"],
  };

  const ranges = Object.create(null);
  const masks = Object.create(null);
  const images = Object.create(null);
  const recolored = new Map();
  let ready = null;

  function lum(r, g, b) {
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  }

  function rampStops(colors) {
    return colors.map((hex, i) => {
      const r = parseInt(hex.slice(1, 3), 16);
      const g = parseInt(hex.slice(3, 5), 16);
      const b = parseInt(hex.slice(5, 7), 16);
      return { r, g, b, l: lum(r, g, b), i };
    });
  }

  /* Светлый спрайт (слизень) при подстановке по абсолютной яркости целиком
     упирается в верхнюю ступень рампы и читается белым пятном. Поэтому яркость
     нормируем по самому спрайту: крайние пиксели уходят в крайние ступени. */
  function spriteRange(name) {
    if (ranges[name]) return ranges[name];
    const img = images[name];
    const canvas = document.createElement("canvas");
    canvas.width = img.width;
    canvas.height = img.height;
    const c = canvas.getContext("2d");
    c.drawImage(img, 0, 0);
    const px = c.getImageData(0, 0, canvas.width, canvas.height).data;
    let min = Infinity;
    let max = -Infinity;
    for (let i = 0; i < px.length; i += 4) {
      if (px[i + 3] === 0) continue;
      const l = lum(px[i], px[i + 1], px[i + 2]);
      if (l < min) min = l;
      if (l > max) max = l;
    }
    ranges[name] = { min: Number.isFinite(min) ? min : 0, max: Number.isFinite(max) ? max : 1 };
    return ranges[name];
  }

  function recolor(name, rampName) {
    const key = `${name}:${rampName}`;
    const cached = recolored.get(key);
    if (cached) return cached;

    const img = images[name];
    const stops = rampStops(RAMPS[rampName] || RAMPS.hero);
    const range = spriteRange(name);
    const span = Math.max(1e-3, range.max - range.min);
    const canvas = document.createElement("canvas");
    canvas.width = img.width;
    canvas.height = img.height;
    const c = canvas.getContext("2d");
    c.imageSmoothingEnabled = false;
    c.drawImage(img, 0, 0);
    const data = c.getImageData(0, 0, canvas.width, canvas.height);
    const px = data.data;
    for (let i = 0; i < px.length; i += 4) {
      if (px[i + 3] === 0) continue;
      const t = (lum(px[i], px[i + 1], px[i + 2]) - range.min) / span;
      const best = stops[Math.max(0, Math.min(stops.length - 1, Math.round(t * (stops.length - 1))))];
      px[i] = best.r;
      px[i + 1] = best.g;
      px[i + 2] = best.b;
    }
    c.putImageData(data, 0, 0);
    recolored.set(key, canvas);
    return canvas;
  }

  function load() {
    if (ready) return ready;
    const names = Object.keys(SRC);
    ready = Promise.all(names.map((name) => new Promise((resolve, reject) => {
      const img = new Image();
      img.onload = () => {
        images[name] = img;
        resolve();
      };
      img.onerror = () => reject(new Error(`не загрузился ассет ${name}`));
      img.src = SRC[name];
    }))).then(() => {
      masks.tiles = document.createElement("canvas");
      masks.tiles.width = images.tiles.width;
      masks.tiles.height = images.tiles.height;
      const c = masks.tiles.getContext("2d");
      c.imageSmoothingEnabled = false;
      c.drawImage(images.tiles, 0, 0);
      return true;
    });
    // Сбой сети не должен навсегда ломать кнопку «Повторить»: без сброса
    // готового промиса повторная попытка сразу падала бы тем же отказом.
    ready.catch(() => {
      ready = null;
    });
    return ready;
  }

  window.Assets = {
    load,
    get ready() {
      return ready;
    },
    img: images,
    sheet: masks,
    sprite: recolor,
    RAMPS,
  };
})();
