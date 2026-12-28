/* game.js — экраны, забег, HUD, тач-управление, отправка результата. */
(() => {
  "use strict";

  const tg = window.Telegram && window.Telegram.WebApp ? window.Telegram.WebApp : null;
  if (tg) {
    tg.ready();
    tg.expand();
    try {
      tg.setHeaderColor("#0a0d14");
      tg.setBackgroundColor("#0a0d14");
    } catch (err) {
      /* старые клиенты Telegram не знают этих методов */
    }
  }

  window.Sfx = new Core.Sfx();
  const input = new Core.Input();
  const camera = new Core.Camera();
  const particles = new Core.Particles();

  const params = new URLSearchParams(window.location.search);
  const dungeonId = (params.get("dungeon_id") || "").trim();
  const initData = tg ? tg.initData : "";

  const el = (id) => document.getElementById(id);

  const ui = {
    loading: el("screen-loading"),
    prep: el("screen-prep"),
    game: el("screen-game"),
    result: el("screen-result"),
    loadingTitle: el("loading-title"),
    loadingDesc: el("loading-desc"),
    retry: el("btn-retry-load"),
    prepCode: el("prep-code"),
    prepTitle: el("prep-title"),
    prepNote: el("prep-note"),
    heroName: el("hero-name"),
    heroBio: el("hero-bio"),
    heroMasks: el("hero-masks"),
    heroNail: el("hero-nail"),
    heroBlades: el("hero-blades"),
    heroDash: el("hero-dash"),
    heroCanvas: el("hero-canvas"),
    playerName: el("prep-player-name"),
    playerStats: el("prep-player-stats"),
    start: el("btn-start-run"),
    canvas: el("game-canvas"),
    pauseBtn: el("btn-pause"),
    pause: el("pause-overlay"),
    resume: el("btn-resume"),
    leave: el("btn-leave"),
    mute: el("btn-mute"),
    touch: el("touch-controls"),
    stickBase: el("stick-base"),
    stickKnob: el("stick-knob"),
    resIcon: el("result-icon"),
    resTitle: el("result-title"),
    resSub: el("result-subtitle"),
    resTime: el("res-time"),
    resDealt: el("res-dmg-dealt"),
    resTaken: el("res-dmg-taken"),
    resCoins: el("res-coins"),
    resLootBox: el("res-loot-box"),
    resLoot: el("res-loot-list"),
    closeApp: el("btn-close-app"),
  };

  const ctx = ui.canvas.getContext("2d", { alpha: false });
  const T = Core.TILE;
  const state = {
    server: null,
    code: "C",
    hero: null,
    diff: null,
    room: null,
    roomIndex: 0,
    roomsTotal: 4,
    player: null,
    boss: null,
    enemies: [],
    projectiles: [],
    effects: [],
    running: false,
    paused: false,
    finished: false,
    runTime: 0,
    respawns: 0,
    respawnsLeft: 0,
    freezeTimer: 0,
    flashTimer: 0,
    shakeFlash: 0,
    roomTitle: 0,
    doorOpen: false,
    arenaCleared: true,
    arenaHazard: null,
    arenaTimer: 0,
    deaths: 0,
    roomsCleared: 0,
    view: { w: 0, h: 0, scale: 1 },
    camX: 0,
    camY: 0,
    lastHudPulse: 0,
  };

  const loop = new Core.Loop(update, render);

  // ------------------------------------------------------------- утилиты
  function show(screen) {
    [ui.loading, ui.prep, ui.game, ui.result].forEach((s) => s.classList.remove("active"));
    screen.classList.add("active");
  }

  function formatTime(sec) {
    const m = Math.floor(sec / 60);
    const s = Math.floor(sec % 60).toString().padStart(2, "0");
    return `${m}:${s}`;
  }

  async function api(path, options = {}) {
    // Без таймаута зависший запрос оставляет экран загрузки навсегда:
    // в мини-аппе это выглядит как пустая страница.
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 20000);
    let res;
    try {
      res = await fetch(path, {
        ...options,
        signal: controller.signal,
        headers: {
          "Content-Type": "application/json",
          "X-Telegram-Init-Data": initData,
          ...(options.headers || {}),
        },
      });
    } catch (err) {
      if (err.name === "AbortError") {
        throw new Error("Сервер не ответил за 20 секунд — проверь связь и нажми «Повторить»");
      }
      throw err;
    } finally {
      clearTimeout(timer);
    }
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.detail || `Ошибка сервера (${res.status})`);
    return data;
  }

  function withTimeout(promise, ms, message) {
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => reject(new Error(message)), ms);
      promise.then(
        (value) => {
          clearTimeout(timer);
          resolve(value);
        },
        (err) => {
          clearTimeout(timer);
          reject(err);
        },
      );
    });
  }

  // ------------------------------------------------------------- загрузка
  async function boot() {
    if (!dungeonId) {
      ui.loadingTitle.textContent = "Нет ID подземелья";
      ui.loadingDesc.textContent = "Открой Mini App через карточку данжа в чате.";
      return;
    }
    try {
      await withTimeout(
        Promise.all([Assets.load(), document.fonts ? document.fonts.ready : Promise.resolve()]),
        25000,
        "Ассеты не догрузились за 25 секунд — проверь связь и нажми «Повторить»",
      );
      const data = await api(`/api/dungeon/state?dungeon_id=${encodeURIComponent(dungeonId)}`);
      state.server = data;
      state.code = data.dungeon.code in Dungeons.THEMES ? data.dungeon.code : "C";
      state.hero = Dungeons.HEROES[state.code];
      state.diff = Dungeons.DIFFICULTY[state.code];
      state.roomsTotal = Dungeons.ROOMS[state.code].length;
      renderPrep();
      show(ui.prep);
    } catch (err) {
      const expired = /не найдено|не найден/i.test(err.message || "");
      ui.loadingTitle.textContent = "Не удалось войти";
      ui.loadingDesc.textContent = expired
        ? "Лобби живёт 30 минут — открой свежую карточку данжа в чате."
        : err.message;
      ui.retry.classList.remove("hidden");
    }
  }

  // Клинки из инвентаря дают +1 урон каждый, потолок в три клинка:
  // дальше данж перестаёт быть испытанием. Щиты и броня остаются в
  // инвентаре для крафта и витрины, маски не трогаем — их сверяет сервер.
  function gearDamage() {
    const player = state.server && state.server.player;
    const blades = player ? Number(player.blades) || 0 : 0;
    return Math.max(0, Math.min(3, Math.floor(blades)));
  }

  function nailDamage() {
    const bonus = state.player ? state.player.damageBonus || 0 : 0;
    return state.hero.nail + bonus;
  }

  function renderPrep() {
    const server = state.server;
    const theme = Dungeons.THEMES[state.code];
    const hero = state.hero;

    ui.prepCode.textContent = `данж ${state.code}`;
    ui.prepTitle.textContent = theme.name;
    ui.prepNote.textContent = server.dungeon.training
      ? "Обучение: смерть не отнимает фемкоины."
      : state.code === "A"
        ? "Хардкор: возрождений нет, поражение спишет штраф."
        : `Возрождений в запасе: ${Math.max(0, server.dungeon.lives - 1)}`;
    ui.heroName.textContent = hero.name;
    ui.heroBio.textContent = hero.bio;
    ui.heroMasks.textContent = String(hero.masks);
    ui.heroNail.textContent = String(hero.nail + gearDamage());
    if (ui.heroBlades) {
      const bonus = gearDamage();
      ui.heroBlades.textContent = bonus > 0 ? `+${bonus}` : "—";
      ui.heroBlades.title = "клинки из инвентаря добавляют урон, максимум 3";
    }
    ui.heroDash.textContent = hero.dashCooldown.toFixed(2);
    ui.playerName.textContent = server.player.username || "Герой";
    ui.playerStats.textContent = `Ур. ${server.player.level} · ${server.player.femcoins} 🪙`;

    drawHeroPortrait();
  }

  function drawHeroPortrait() {
    const canvas = ui.heroCanvas;
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    const w = canvas.clientWidth || 160;
    const h = canvas.clientHeight || 170;
    canvas.width = w * dpr;
    canvas.height = h * dpr;
    const c = canvas.getContext("2d");
    c.setTransform(dpr, 0, 0, dpr, 0, 0);
    c.clearRect(0, 0, w, h);

    const theme = Dungeons.THEMES[state.code];
    const g = c.createRadialGradient(w / 2, h * 0.55, 8, w / 2, h * 0.6, w * 0.7);
    g.addColorStop(0, Art.withAlpha(theme.accent, 0.16));
    g.addColorStop(1, Art.withAlpha(theme.accent, 0));
    c.fillStyle = g;
    c.fillRect(0, 0, w, h);

    c.save();
    c.translate(w / 2, h * 0.74);
    c.scale(3.0, 3.0);
    const ghost = {
      x: 0,
      y: 0,
      w: 14,
      h: 30,
      facing: 1,
      vx: 0,
      grounded: true,
      dashing: false,
      dead: false,
      deathTimer: 0,
      hurtFlash: 0,
      attackTimer: 0,
      attackRecover: 0,
      attackDuration: 0.17,
      attackDir: "side",
      focusing: false,
      focusTimer: 0,
      focusNeed: 1,
    };
    Art.drawHero(c, ghost, state.hero, performance.now() / 1000);
    c.restore();
  }

  // ------------------------------------------------------------- забег
  function startArenaHazard(kind) {
    state.arenaHazard = kind;
    state.arenaTimer = 0.9;
  }

  function startRun() {
    state.running = true;
    state.finished = false;
    state.paused = false;
    state.runTime = 0;
    state.deaths = 0;
    state.roomsCleared = 0;
    state.enemies = [];
    state.projectiles = [];
    state.effects = [];
    particles.items.length = 0;
    state.player = new Entities.Player(state.hero, { x: 0, y: 0 });
    state.player.damageBonus = gearDamage();

    const lives = state.server.dungeon.lives;
    state.respawnsLeft = lives <= 0 ? Infinity : Math.max(0, lives - 1);

    state.roomIndex = 0;
    loadRoom(0);
    show(ui.game);
    resize();
    ui.touch.classList.toggle("hidden", !input.touchMode);
    Sfx.ensure();
    loop.start();
    if (tg) {
      try {
        tg.requestFullscreen && tg.requestFullscreen();
      } catch (err) {
        /* необязательно */
      }
    }
  }

  function loadRoom(index) {
    const room = World.buildRoom(state.code, index);
    state.room = room;
    state.roomIndex = index;
    state.enemies = room.enemySpawns.map((s) => new Entities.Enemy(s.kind, s, state.diff));
    state.boss = null;
    state.projectiles = [];
    state.effects = [];
    // арена с воротами закрывается до зачистки; обычные комнаты открыты
    state.arenaCleared = !room.gate || state.enemies.length === 0;
    state.doorOpen = index === state.roomsTotal - 1 ? false : state.arenaCleared;
    if (room.gate) room.gate.active = !state.arenaCleared;
    state.arenaHazard = null;
    state.arenaTimer = 0;

    if (room.bossSpawn) {
      state.boss = new Entities.Boss(state.code, room.bossSpawn, state.diff);
      state.doorOpen = false;
      Sfx.bossRoar();
    }

    const spawn = room.playerSpawn;
    const p = state.player;
    p.x = spawn.x;
    p.y = spawn.y - p.h / 2;
    p.vx = 0;
    p.vy = 0;
    p.lastSafe = { x: p.x, y: p.y };
    p.invulnBonus = 0.4;
    p.dead = false;
    camera.room = room;
    camera.x = p.x;
    camera.y = p.y - 20;
    state.roomTitle = 3.2;
    Sfx.door();
  }

  function nextRoom() {
    if (state.roomIndex + 1 >= state.roomsTotal) return;
    state.roomsCleared += 1;
    const keepHp = state.player.hp;
    const keepSoul = state.player.soul;
    loadRoom(state.roomIndex + 1);
    state.player.hp = keepHp;
    state.player.soul = keepSoul;
  }

  function respawnPlayer() {
    const room = state.room;
    const spawn = room.playerSpawn;
    const p = state.player;
    p.dead = false;
    p.deathTimer = 0;
    p.hp = p.maxHp;
    p.soul = 0;
    p.vx = 0;
    p.vy = 0;
    p.x = spawn.x;
    p.y = spawn.y - p.h / 2;
    p.invulnBonus = 1.0;
    p.hurtTimer = 0.6;
    camera.x = p.x;
    camera.y = p.y;
    state.roomTitle = 2.2;
    // враги комнаты возвращаются к жизни, как при перезаходе в Hollow Knight
    state.enemies = room.enemySpawns.map((s) => new Entities.Enemy(s.kind, s, state.diff));
    state.projectiles = [];
    state.effects = [];
  }

  function onPlayerDeath() {
    state.deaths += 1;
    if (state.respawnsLeft > 0) {
      state.respawnsLeft -= 1;
      setTimeout(() => {
        if (state.running && !state.finished && state.player && state.player.dead) respawnPlayer();
      }, 900);
    } else {
      setTimeout(() => finishRun(false), 1100);
    }
  }

  async function finishRun(success) {
    if (state.finished) return;
    state.finished = true;
    state.running = false;
    loop.stop();

    const p = state.player;
    const body = {
      dungeon_id: dungeonId,
      success,
      deaths: state.deaths,
      damage_dealt: Math.round(p ? p.dealt : 0),
      damage_taken: Math.round(p ? p.taken : 0),
      time_seconds: Math.round(state.runTime),
      rooms_cleared: state.roomsCleared + (success ? 1 : 0),
      hero_class: state.hero.id,
    };

    showResult(success, null, body);
    try {
      const res = await api("/api/dungeon/finish", {
        method: "POST",
        body: JSON.stringify(body),
      });
      showResult(success, res, body);
    } catch (err) {
      showResult(success, { error: err.message }, body);
    }
  }

  function showResult(success, res, body) {
    ui.resIcon.textContent = success ? "✦" : "✕";
    ui.resIcon.className = `result-icon ${success ? "win" : "lose"}`;
    ui.resTitle.textContent = success ? "Подземелье пройдено" : "Герой пал";
    ui.resSub.textContent = res && res.error
      ? res.error
      : success
        ? `+${res ? res.experience_awarded : 0} опыта`
        : res && res.coins_lost > 0
          ? `Штраф: ${res.coins_lost} фемкоинов`
          : "В этот раз не вышло";
    ui.resTime.textContent = formatTime(body.time_seconds);
    ui.resDealt.textContent = String(body.damage_dealt);
    ui.resTaken.textContent = String(body.damage_taken);
    ui.resCoins.textContent = res && res.coins_awarded
      ? `+${res.coins_awarded}`
      : res && res.coins_lost
        ? `−${res.coins_lost}`
        : "0";

    if (res && res.loot && res.loot.length) {
      ui.resLootBox.classList.remove("hidden");
      ui.resLoot.textContent = res.loot.join(" · ");
    } else {
      ui.resLootBox.classList.add("hidden");
    }
    show(ui.result);
  }

  // ------------------------------------------------------------- бой
  function spawnPlayerSpell(x, y, dir) {
    state.projectiles.push(new Entities.Projectile({
      x,
      y,
      vx: dir * 430,
      vy: 0,
      r: 8,
      life: 1.4,
      color: state.hero.trail,
      damage: nailDamage() * 4,
      hostile: false,
      kind: "spell",
    }));
  }

  function spawnEnemyShot(x, y, dir, player) {
    const dx = player.x - x;
    const dy = player.y - 6 - y;
    const len = Math.hypot(dx, dy) || 1;
    state.projectiles.push(new Entities.Projectile({
      x,
      y,
      vx: (dx / len) * 190,
      vy: (dy / len) * 190,
      r: 5,
      life: 3,
      color: state.room.theme.accent,
      damage: 1,
      hostile: true,
    }));
  }

  function spawnBossShot(x, y, dir, color, spread) {
    const angle = Math.atan2(0, dir) + spread;
    state.projectiles.push(new Entities.Projectile({
      x,
      y,
      vx: Math.cos(angle) * 240,
      vy: Math.sin(angle) * 240 + 40,
      r: 6,
      life: 3,
      color,
      damage: 1,
      hostile: true,
      gravity: 60,
    }));
  }

  function spawnShard(x, y, angle, color) {
    state.projectiles.push(new Entities.Projectile({
      x,
      y,
      vx: Math.cos(angle) * 220,
      vy: Math.sin(angle) * 220,
      r: 5,
      life: 2.2,
      color,
      damage: 1,
      hostile: true,
      gravity: 340,
    }));
  }

  function spawnFan(x, y, baseAngle, count, spread, color) {
    for (let i = 0; i < count; i += 1) {
      const a = baseAngle + (i - (count - 1) / 2) * spread;
      state.projectiles.push(new Entities.Projectile({
        x,
        y,
        vx: Math.cos(a) * 175,
        vy: Math.sin(a) * 175,
        r: 5,
        life: 3,
        color,
        damage: 1,
        hostile: true,
      }));
    }
  }

  function spawnShockwave(x, y, dir, color) {
    state.projectiles.push(new Entities.Projectile({
      x: x + dir * 16,
      y: y - 10,
      vx: dir * 330,
      vy: 0,
      r: 11,
      life: 2.2,
      color,
      damage: 1,
      hostile: true,
      kind: "shockwave",
    }));
  }

  function spawnGroundHazard(x, groundY, color) {
    state.effects.push({
      kind: "spike",
      x,
      y: groundY,
      w: 22,
      h: 34,
      life: 0.9,
      maxLife: 0.9,
      color,
      hit: false,
      damage: 1,
    });
  }

  function spawnFallingEmber(x, delay, color) {
    state.effects.push({
      kind: "ember",
      x,
      y: -30,
      vy: 210,
      delay,
      w: 12,
      h: 12,
      life: 4,
      maxLife: 4,
      color,
      hit: false,
      damage: 1,
    });
  }

  function spawnBossSlash(x, y, reach, color) {
    state.effects.push({
      kind: "slash",
      x,
      y,
      w: reach,
      h: 70,
      life: 0.28,
      maxLife: 0.28,
      color,
      hit: true,
      damage: 1,
    });
  }

  function spawnAdds(x1, x2, y) {
    const room = state.room;
    [x1, x2].forEach((x) => {
      const spawn = { x: Math.max(30, Math.min(room.pixelW - 30, x)), y: y - 10 };
      const add = new Entities.Enemy("flyer", spawn, state.diff);
      state.enemies.push(add);
    });
  }

  // ------------------------------------------------------------- цикл
  function update(dt) {
    state.fps = loop.fps;
    if (!state.running || state.paused) return;

    state.runTime += dt;
    state.freezeTimer = Math.max(0, state.freezeTimer - dt);
    state.flashTimer = Math.max(0, state.flashTimer - dt);
    state.shakeFlash = Math.max(0, state.shakeFlash - dt);
    state.roomTitle = Math.max(0, state.roomTitle - dt);

    const room = state.room;
    const p = state.player;

    p.update(dt, input, room, gameApi);
    updateCrushers(dt);
    updateMovers(dt);

    if (p.dead && p.deathTimer <= 0 && !state.finished) onPlayerDeath();

    // враги
    state.enemies.forEach((e) => {
      e.update(dt, p, room, gameApi);
      if (!p.dead && !e.dying) {
        if (Math.abs(p.x - e.x) < (p.w + e.w) / 2 && Math.abs(p.y - e.y) < (p.h + e.h) / 2) {
          p.damage(e.contact, e.x, gameApi);
        }
      }
    });
    state.enemies = state.enemies.filter((e) => !(e.dying && e.deathTimer <= 0));

    if (!state.arenaCleared && state.enemies.length === 0) {
      state.arenaCleared = true;
      if (state.room.gate) state.room.gate.active = false;
      if (!state.boss) state.doorOpen = true;
      Sfx.door();
      state.flashTimer = Math.max(state.flashTimer, 0.12);
    }

    // босс
    if (state.boss) {
      const b = state.boss;
      b.update(dt, p, room, gameApi);
      if (!p.dead && !b.dying) {
        if (Math.abs(p.x - b.x) < (p.w + b.w) / 2 && Math.abs(p.y - b.y) < (p.h + b.h) / 2) {
          p.damage(b.contact, b.x, gameApi);
        }
      }
      if (b.dying && b.deathTimer <= 0) {
        state.boss = null;
        state.doorOpen = true;
        state.flashTimer = 0.6;
        Sfx.pickup();
      }
    }

    // гвоздь
    if (p.slash) {
      const s = p.slash;
      state.enemies.forEach((e) => {
        if (e.dying || s.hits.has(e)) return;
        if (s.overlaps(e)) {
          s.hits.add(e);
          const hit = nailDamage();
          const killed = e.hurt(hit, gameApi, p.facing);
          p.dealt += killed ? e.maxHp : Math.min(hit, e.hp + hit);
          p.soul = Math.min(p.maxSoul, p.soul + e.soulReward);
          Sfx.nailHit();
          gameApi.freeze(0.055);
          camera.kick(3.2);
          if (s.dir === "down") p.vy = -310;
          else if (s.dir === "up") p.vy = Math.min(p.vy, 90);
          else p.vx = -p.facing * 130;
        }
      });
      const b = state.boss;
      if (b && !b.dying && !s.hits.has(b) && s.overlaps(b)) {
        s.hits.add(b);
        b.hurt(nailDamage(), gameApi, p.facing);
        p.dealt += nailDamage();
        p.soul = Math.min(p.maxSoul, p.soul + 9);
        Sfx.nailHit();
        gameApi.freeze(0.06);
        camera.kick(4);
        if (s.dir === "down") p.vy = -320;
        else if (s.dir !== "up") p.vx = -p.facing * 150;
      }
      // сбиваем снаряды ударом
      state.projectiles.forEach((pr) => {
        if (!pr.hostile || s.hits.has(pr)) return;
        if (Math.abs(pr.x - s.x) < (s.w + pr.r * 2) / 2 && Math.abs(pr.y - s.y) < (s.h + pr.r * 2) / 2) {
          s.hits.add(pr);
          pr.life = 0;
          p.soul = Math.min(p.maxSoul, p.soul + 4);
          particles.burst(pr.x, pr.y, 8, { color: pr.color, speedMax: 120, lifeMax: 0.35 });
          Sfx.pickup();
        }
      });
    }

    // снаряды
    state.projectiles.forEach((pr) => {
      const alive = pr.update(dt, gameApi);
      if (!alive) return;
      if (pr.hostile) {
        if (!p.dead && Math.abs(pr.x - p.x) < (p.w / 2 + pr.r) && Math.abs(pr.y - p.y) < (p.h / 2 + pr.r)) {
          if (p.damage(pr.damage, pr.x, gameApi)) {
            pr.life = 0;
            particles.burst(pr.x, pr.y, 10, { color: pr.color, speedMax: 140 });
          }
        }
      } else {
        state.enemies.forEach((e) => {
          if (e.dying || pr.life <= 0) return;
          if (Math.abs(pr.x - e.x) < (e.w / 2 + pr.r) && Math.abs(pr.y - e.y) < (e.h / 2 + pr.r)) {
            const killed = e.hurt(pr.damage, gameApi, Math.sign(pr.vx));
            p.dealt += killed ? e.maxHp : Math.min(pr.damage, e.hp + pr.damage);
            p.soul = Math.min(p.maxSoul, p.soul + 5);
            if (!pr.piercing) pr.life = 0;
            particles.burst(pr.x, pr.y, 10, { color: pr.color, speedMax: 160 });
          }
        });
        const b = state.boss;
        if (b && !b.dying && pr.life > 0
          && Math.abs(pr.x - b.x) < (b.w / 2 + pr.r)
          && Math.abs(pr.y - b.y) < (b.h / 2 + pr.r)) {
          b.hurt(pr.damage, gameApi, Math.sign(pr.vx));
          p.dealt += pr.damage;
          p.soul = Math.min(p.maxSoul, p.soul + 5);
          if (!pr.piercing) pr.life = 0;
        }
      }
    });
    state.projectiles = state.projectiles.filter((pr) => pr.life > 0);

    // временные опасности
    state.effects.forEach((fx) => {
      fx.life -= dt;
      if (fx.kind === "ember") {
        if (fx.delay > 0) {
          fx.delay -= dt;
          return;
        }
        fx.y += fx.vy * dt;
        if (fx.y > state.room.pixelH) fx.life = 0;
      }
      if (fx.kind === "ember" && p.alive && !fx.hit) {
        if (Math.abs(fx.x - p.x) < (fx.w + p.w) / 2 && Math.abs(fx.y - p.y) < (fx.h + p.h) / 2) {
          if (p.damage(fx.damage, fx.x, gameApi)) fx.hit = true;
        }
      }
      if (fx.kind === "spike" && p.alive && !fx.hit && fx.life > fx.maxLife * 0.35) {
        if (Math.abs(fx.x - p.x) < (fx.w + p.w) / 2 && Math.abs(fx.y - 17 - p.y) < (fx.h + p.h) / 2) {
          if (p.damage(fx.damage, fx.x, gameApi)) fx.hit = true;
        }
      }
    });
    state.effects = state.effects.filter((fx) => fx.life > 0);

    particles.update(dt);

    // дверь и скамья
    if (room.door && state.doorOpen && p.alive) {
      const d = room.door;
      if (Math.abs(p.x - d.x) < 18 && Math.abs(p.y - (d.y - 20)) < 26) {
        if (state.roomIndex + 1 < state.roomsTotal) nextRoom();
        else finishRun(true);
        return;
      }
    }

    if (room.bench && p.grounded && input.down("down")) {
      if (Math.abs(p.x - room.bench.x) < 24 && Math.abs(p.y - (room.bench.y - 14)) < 22 && p.hp < p.maxHp) {
        p.hp = p.maxHp;
        p.soul = p.maxSoul;
        Sfx.heal();
        particles.burst(p.x, p.y - 8, 18, {
          color: state.hero.trail,
          speedMax: 90,
          gravity: -80,
          kind: "soul",
          lifeMax: 0.8,
        });
      }
    }

    updateArenaHazard(dt);
    camera.follow(p, state.view.w / state.view.scale, state.view.h / state.view.scale, dt);
    input.endStep();
  }

  /* Прессы: висят под потолком, бьют по такту, внизу — короткая пауза. */
  function updateCrushers(dt) {
    const room = state.room;
    if (!room || !room.crushers || !room.crushers.length) return;
    const p = state.player;
    room.crushers.forEach((c) => {
      c.state = c.state || "idle";
      c.t = (c.t || 0) + dt;
      if (c.y === undefined) c.y = c.topY;

      if (c.state === "idle") {
        c.y = c.topY;
        if (c.t > 1.35 + c.phase) {
          c.state = "warn";
          c.t = 0;
        }
      } else if (c.state === "warn") {
        if (c.t > 0.42) {
          c.state = "slam";
          c.t = 0;
          Sfx.land();
        }
      } else if (c.state === "slam") {
        c.y += 1600 * dt;
        if (c.y >= c.bottomY - c.h) {
          c.y = c.bottomY - c.h;
          c.state = "hold";
          c.t = 0;
          camera.kick(6);
          gameApi.freeze(0.04);
        }
      } else if (c.state === "hold") {
        if (c.t > 0.3) {
          c.state = "rise";
          c.t = 0;
        }
      } else if (c.state === "rise") {
        c.y -= 230 * dt;
        if (c.y <= c.topY) {
          c.y = c.topY;
          c.state = "idle";
          c.t = 0;
        }
      }

      const hot = c.state === "slam" || c.state === "hold";
      if (hot && !p.dead
        && Math.abs(p.x - c.x) < (c.w + p.w) / 2
        && Math.abs(p.y - c.y) < (c.h + p.h) / 2) {
        p.damage(1, c.x, gameApi);
      }
    });
  }

  function updateMovers(dt) {
    const room = state.room;
    if (!room || !room.movers || !room.movers.length) return;
    const p = state.player;
    room.movers.forEach((mv) => {
      mv.t += dt;
      const off = (Math.sin(mv.t * 1.1) * mv.range) / 2;
      const nx = mv.axis === "x" ? mv.ox + off : mv.ox;
      const ny = mv.axis === "y" ? mv.oy + off : mv.oy;
      const dx = nx - mv.x;
      mv.x = nx;
      mv.y = ny;
      if (p.dead) return;
      const onTop = Math.abs(p.y + p.h / 2 - mv.y) < 9 && Math.abs(p.x - mv.x) < mv.w / 2 + p.w / 2;
      if (onTop) {
        p.x += dx;
        p.y = mv.y - p.h / 2;
        p.grounded = true;
        if (p.vy > 0) p.vy = 0;
      }
    });
  }

  /* Фоновая опасность босса во второй фазе: сыплется с потолка по всей арене. */
  function updateArenaHazard(dt) {
    if (!state.arenaHazard) return;
    const room = state.room;
    if (!room) return;
    state.arenaTimer -= dt;
    if (state.arenaTimer > 0) return;
    const tint = room.theme.accent;
    if (state.arenaHazard === "dust") {
      // редкие камни с потолка: первый босс учит смотреть вверх
      state.arenaTimer = 1.5;
      spawnFallingEmber(Core.rand(60, room.pixelW - 60), 0, tint);
      return;
    }
    if (state.arenaHazard === "flames") {
      state.arenaTimer = 1.25;
      for (let i = 0; i < 2; i += 1) {
        spawnGroundHazard(Core.rand(60, room.pixelW - 60), state.player.y + state.player.h / 2 + 4, tint);
      }
      return;
    }
    if (state.arenaHazard === "spores") {
      state.arenaTimer = 1.5;
      spawnGroundHazard(state.player.x + Core.rand(-70, 70), state.player.y + state.player.h / 2 + 4, tint);
      return;
    }
    state.arenaTimer = state.arenaHazard === "embers" ? 0.55 : 0.85;
    const count = state.arenaHazard === "crystals" ? 2 : 1;
    for (let i = 0; i < count; i += 1) {
      spawnFallingEmber(Core.rand(40, room.pixelW - 40), i * 0.18, tint);
    }
  }

  function render() {
    const view = state.view;
    const room = state.room;
    if (!room) return;

    const scale = view.scale;
    camera.x = camera.x || 0;
    const [sx, sy] = camera.offset();
    const camX = camera.x - view.w / scale / 2 + sx;
    const camY = camera.y - view.h / scale / 2 + sy;

    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.imageSmoothingEnabled = false;
    ctx.fillStyle = "#05070c";
    ctx.fillRect(0, 0, view.wBuf, view.hBuf);

    Art.backdrop(ctx, view, room.theme, camX, camY, loop.elapsed, 7 + state.roomIndex * 3);
    Art.ambient(ctx, view, room.theme, camX * RES, camY * RES, loop.elapsed);

    // буфер уже посчитан как «мировые единицы × RES», поэтому трансформа — чистый RES
    ctx.setTransform(RES, 0, 0, RES, -camX * RES, -camY * RES);
    ctx.imageSmoothingEnabled = false;

    // камень
    const terrain = Art.roomCanvas(room);
    ctx.drawImage(terrain, 0, 0, room.pixelW, room.pixelH);

    // источники света комнаты
    const lights = [];
    room.decor.forEach((d) => {
      if (d.kind === "L") {
        const flicker = 0.86 + Math.sin(loop.elapsed * 6 + d.x) * 0.07;
        lights.push({
          x: (d.x + 0.5) * T,
          y: (d.y + 0.7) * T,
          r: 132 * flicker,
          a: 0.95,
          color: room.theme.accent,
          glow: 0.14,
        });
      } else if (d.kind === "K") {
        const pulse = 0.75 + Math.sin(loop.elapsed * 1.6 + d.x) * 0.12;
        lights.push({
          x: (d.x + 0.5) * T,
          y: (d.y + 0.4) * T,
          r: 96 * pulse,
          a: 0.6,
          color: room.theme.accent,
          glow: 0.2,
        });
      } else if (d.kind === "R") {
        const flicker = 0.8 + Math.sin(loop.elapsed * 5 + d.x * 3) * 0.12;
        lights.push({
          x: (d.x + 0.5) * T,
          y: (d.y + 0.9) * T,
          r: 84 * flicker,
          a: 0.7,
          color: room.theme.accent,
          glow: 0.16,
        });
      }
    });
    if (room.bench) {
      lights.push({
        x: room.bench.x,
        y: room.bench.y - 10,
        r: 96,
        a: 0.7,
        color: room.theme.accent,
        glow: 0.1,
      });
    }
    if (room.gate && room.gate.active) {
      lights.push({ x: room.gate.x, y: room.gate.y, r: 70, a: 0.6, color: room.theme.accent, glow: 0.12 });
    }

    // опасности
    state.effects.forEach((fx) => {
      if (fx.kind === "spike") {
        const t = 1 - fx.life / fx.maxLife;
        const h = fx.h * Core.clamp(t * 3, 0, 1);
        for (let i = -1; i <= 1; i += 1) {
          for (let row = 0; row < 3; row += 1) {
            const w = Math.max(2, 8 - row * 3);
            Art.rect(ctx, fx.x + i * 8 - w / 2, fx.y - h + row * (h / 3), w, h / 3,
              Art.withAlpha(fx.color, 0.85));
          }
        }
      } else if (fx.kind === "ember") {
        if (fx.delay > 0) return;
        ctx.globalCompositeOperation = "lighter";
        Art.rect(ctx, fx.x - 2, fx.y - 2, 4, 4, Art.withAlpha(fx.color, 0.95));
        Art.rect(ctx, fx.x - 4, fx.y - 1, 8, 2, Art.withAlpha(fx.color, 0.45));
        Art.rect(ctx, fx.x - 1, fx.y - 4, 2, 8, Art.withAlpha(fx.color, 0.45));
        ctx.globalCompositeOperation = "source-over";
      } else if (fx.kind === "slash") {
        const a = Art.withAlpha(fx.color, (fx.life / fx.maxLife) * 0.85);
        ctx.globalCompositeOperation = "lighter";
        for (let i = 0; i < 7; i += 1) {
          const ang = -0.9 + (i / 6) * 1.8;
          Art.rect(ctx, fx.x + Math.cos(ang) * fx.w * 0.5 - 1, fx.y + Math.sin(ang) * fx.w * 0.5 - 2, 2, 4, a);
        }
        ctx.globalCompositeOperation = "source-over";
      }
    });

    // механизмы арены
    if (room.gate && room.gate.active) Art.drawGate(ctx, room.gate, room.theme, loop.elapsed);
    if (room.movers) room.movers.forEach((mv) => Art.drawMover(ctx, mv, room.theme));
    if (room.crushers) room.crushers.forEach((c) => Art.drawCrusher(ctx, c, room.theme, loop.elapsed));
    if (room.bench) {
      // скамья: подсветка, чтобы её было видно в тёмном зале
      Art.rect(ctx, room.bench.x - 14, room.bench.y - 30, 28, 4,
        Art.withAlpha(room.theme.accent, 0.35 + Math.sin(loop.elapsed * 2) * 0.1));
    }

    // враги и босс
    state.enemies.forEach((e) => Art.drawEnemy(ctx, e, room.theme, loop.elapsed));
    if (state.boss) Art.drawBoss(ctx, state.boss, state.code, room.theme, loop.elapsed);

    // снаряды
    state.projectiles.forEach((pr) => Art.drawProjectile(ctx, pr, room.theme, loop.elapsed));

    // герой
    if (state.player) {
      Art.drawHero(ctx, state.player, state.hero, loop.elapsed);
      Art.drawSlash(ctx, state.player, state.hero);
      lights.push({
        x: state.player.x,
        y: state.player.y,
        r: 150,
        a: 0.82,
        color: state.hero.trail,
        glow: 0.1,
      });
    }
    if (state.boss && !state.boss.dying) {
      lights.push({
        x: state.boss.x,
        y: state.boss.y,
        r: 170,
        a: 0.55,
        color: state.boss.cfg.tint,
        glow: 0.1,
      });
    }
    state.projectiles.forEach((pr) => {
      lights.push({ x: pr.x, y: pr.y, r: 34, a: 0.5, color: pr.color, glow: 0.18 });
    });
    state.effects.forEach((fx) => {
      if (fx.kind === "ember" && !(fx.delay > 0)) {
        lights.push({ x: fx.x, y: fx.y, r: 40, a: 0.45, color: fx.color, glow: 0.16 });
      }
    });

    // общий свет камеры: комната читается, но углы тонут в темноте
    lights.push({
      x: camera.x,
      y: camera.y,
      r: Math.max(view.w, view.h) / view.scale * 0.55,
      a: 0.3,
      color: room.theme.fog,
      glow: 0,
    });
    // тьма и свет: сначала прорезаем пятна, потом подкрашиваем их
    Art.lighting(
      ctx, view, lights,
      room.theme.darkness === undefined ? 0.34 : room.theme.darkness,
      camX, camY, room.theme.sky[0],
    );
    ctx.setTransform(RES, 0, 0, RES, -camX * RES, -camY * RES);
    Art.glow(ctx, lights);
    Art.shafts(ctx, view, room.theme, camX, camY, loop.elapsed, 2 + state.roomIndex * 5);

    // частицы
    particles.items.forEach((p) => Art.drawParticle(ctx, p));

    // передний план и затемнение по краям
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    Art.foreground(ctx, view, room.theme, camX, camY, 3 + state.roomIndex * 7);
    Art.vignette(ctx, view, room.theme);

    // HUD
    const p = state.player;
    if (p) {
      Art.drawMasks(ctx, 12, 14, p.hp, p.maxHp, state.hero, loop.elapsed, room.theme);
      Art.drawSoul(ctx, 14, 14 + 9 * 3 + 10, p.soul, p.maxSoul, state.hero, loop.elapsed, room.theme);
    }

    if (state.boss) Art.drawBossBar(ctx, state.boss, room.theme, view, state.boss.name);

    // название комнаты
    if (state.roomTitle > 0) {
      const a = Core.clamp(state.roomTitle / 1.2, 0, 1);
      ctx.globalAlpha = a * 0.85;
      ctx.fillStyle = Art.withAlpha(room.theme.fog, 0.8);
      ctx.font = '20px "Pixelify Sans", monospace';
      ctx.textAlign = "center";
      const label = state.boss
        ? Dungeons.BOSSES[state.code].name
        : room.theme.name;
      ctx.fillText(label.toUpperCase(), view.wBuf / 2, view.portrait ? view.hBuf * 0.22 : view.hBuf * 0.3);
      ctx.globalAlpha = 1;
      ctx.textAlign = "left";
    }

    // вспышки
    if (state.flashTimer > 0) {
      ctx.fillStyle = Art.withAlpha("#ffffff", state.flashTimer * 0.35);
      ctx.fillRect(0, 0, view.wBuf, view.hBuf);
    }
    if (state.shakeFlash > 0) {
      ctx.fillStyle = Art.withAlpha("#ff3b52", state.shakeFlash * 0.18);
      ctx.fillRect(0, 0, view.wBuf, view.hBuf);
    }
  }

  // ------------------------------------------------------------- размеры
  const RES = Art.RES;   // буферных пикселей на мировую единицу

  function resize() {
    const w = window.innerWidth;
    const h = window.innerHeight;
    const portrait = h > w;
    // в портрете мир живёт в широкой полосе: 27 тайлов неба над залом смотрелись пусто
    const playW = w;
    const playH = portrait ? Math.round(Math.min(h * 0.62, w * 0.78)) : h;
    // мир. единиц на CSS-пиксель: тайл 24 единицы
    const scale = portrait ? playW / 330 : Math.max(playW / 560, playH / 350);
    const wBuf = Math.max(120, Math.round((playW / scale) * RES));
    const hBuf = Math.max(120, Math.round((playH / scale) * RES));

    ui.canvas.width = wBuf;
    ui.canvas.height = hBuf;
    ui.canvas.style.width = `${playW}px`;
    ui.canvas.style.height = `${playH}px`;
    ui.canvas.style.top = portrait ? `${Math.round(h * 0.1)}px` : "0px";
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.imageSmoothingEnabled = false;

    state.view.w = playW;
    state.view.h = playH;
    state.view.scale = scale;
    state.view.portrait = portrait;
    state.view.wBuf = wBuf;
    state.view.hBuf = hBuf;
    state.view.res = RES;
    if (state.room) camera.room = state.room;
  }

  window.addEventListener("resize", resize);

  // ------------------------------------------------------------- тач
  function setupTouch() {
    const isTouch = window.matchMedia("(pointer: coarse)").matches
      || "ontouchstart" in window;
    input.touchMode = isTouch;

    let stickId = null;

    const updateStick = (ev) => {
      const rect = ui.stickBase.getBoundingClientRect();
      const cx = rect.left + rect.width / 2;
      const cy = rect.top + rect.height / 2;
      const dx = ev.clientX - cx;
      const dy = ev.clientY - cy;
      const max = rect.width / 2;
      const len = Math.hypot(dx, dy) || 1;
      const clamped = Math.min(len, max);
      const nx = (dx / len) * clamped;
      const ny = (dy / len) * clamped;
      ui.stickKnob.style.transform = `translate(${nx}px, ${ny}px)`;
      input.axisX = Core.clamp(dx / max, -1, 1);
      input.axisY = Core.clamp(dy / max, -1, 1);
    };

    ui.stickBase.addEventListener("pointerdown", (ev) => {
      stickId = ev.pointerId;
      ui.stickBase.setPointerCapture(ev.pointerId);
      updateStick(ev);
    });
    ui.stickBase.addEventListener("pointermove", (ev) => {
      if (ev.pointerId !== stickId) return;
      updateStick(ev);
    });
    const endStick = (ev) => {
      if (ev.pointerId !== stickId) return;
      stickId = null;
      input.axisX = 0;
      input.axisY = 0;
      ui.stickKnob.style.transform = "translate(0, 0)";
    };
    ui.stickBase.addEventListener("pointerup", endStick);
    ui.stickBase.addEventListener("pointercancel", endStick);

    document.querySelectorAll("[data-action]").forEach((btn) => {
      const action = btn.dataset.action;
      const press = (ev) => {
        ev.preventDefault();
        Sfx.ensure();
        input.setVirtual(action, true);
        btn.classList.add("pressed");
      };
      const release = (ev) => {
        ev.preventDefault();
        input.setVirtual(action, false);
        btn.classList.remove("pressed");
      };
      btn.addEventListener("pointerdown", press);
      btn.addEventListener("pointerup", release);
      btn.addEventListener("pointercancel", release);
      btn.addEventListener("pointerleave", release);
    });
  }

  // ------------------------------------------------------------- пауза
  function togglePause(force) {
    if (!state.running || state.finished) return;
    state.paused = force !== undefined ? force : !state.paused;
    ui.pause.classList.toggle("active", state.paused);
    input.endStep();
  }

  ui.pauseBtn.addEventListener("click", () => togglePause());
  ui.resume.addEventListener("click", () => togglePause(false));
  ui.mute.addEventListener("click", () => {
    Sfx.setMuted(!Sfx.muted);
    ui.mute.textContent = Sfx.muted ? "звук выключен" : "звук включён";
  });
  ui.leave.addEventListener("click", () => {
    togglePause(false);
    finishRun(false);
  });
  ui.retry.addEventListener("click", () => boot());
  ui.start.addEventListener("click", startRun);
  ui.closeApp.addEventListener("click", () => {
    if (tg && tg.close) tg.close();
    else window.history.back();
  });

  window.addEventListener("keydown", (e) => {
    if (e.code === "Escape" || e.code === "KeyP") {
      if (state.running) togglePause();
    }
  });

  // API, который дергают сущности: коллизии, эффекты, тряска.
  const gameApi = {
    get room() {
      return state.room;
    },
    get hero() {
      return state.hero;
    },
    camera,
    particles,
    get flashTimer() {
      return state.flashTimer;
    },
    freeze(seconds) {
      loop.freeze(seconds);
    },
    flash(seconds) {
      state.flashTimer = Math.max(state.flashTimer, seconds);
    },
    get shakeFlash() {
      return state.shakeFlash;
    },
    set shakeFlash(v) {
      state.shakeFlash = v;
    },
    moveBody(body, dx, dy) {
      return World.moveBody(state.room, body, dx, dy);
    },
    spawnPlayerSpell,
    spawnEnemyShot,
    spawnBossShot,
    spawnShard,
    spawnFan,
    startArenaHazard,
    spawnShockwave,
    spawnGroundHazard,
    spawnFallingEmber,
    spawnBossSlash,
    spawnAdds,
  };

  // отладочный доступ: нужен для автотестов сцены
  window.__dbg = {
    state,
    camera,
    game: gameApi,
    startRun,
    killPlayer() {
      const p = state.player;
      if (!p) return;
      p.hp = 1;
      p.hurtTimer = 0;
      p.invulnBonus = 0;
      p.damage(5, p.x + 10, gameApi);
    },
    loadRoom,
    finishRun,
    togglePause,
    isTouch: () => input.touchMode,
    input,
    loop,
    // синхронный прогон кадров для автотестов: requestAnimationFrame в headless не докручивается
    step(frames = 1, dt = 1 / 60) {
      const n = Math.max(1, Math.floor(frames));
      for (let i = 0; i < n; i += 1) {
        update(dt);
        loop.elapsed += dt;
      }
    },
    draw: () => render(0),
    respawn() {
      if (state.player && state.player.dead) respawnPlayer();
    },
  };

  setupTouch();
  boot();
})();
