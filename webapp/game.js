(() => {
  "use strict";

  const tg = window.Telegram && window.Telegram.WebApp ? window.Telegram.WebApp : null;
  if (tg) {
    tg.ready();
    tg.expand();
  }

  const MAPS = [
    { id: "sakura", name: "\uD83C\uDF38 \u0421\u0430\u043a\u0443\u0440\u043e\u0432\u044b\u0439 \u043b\u0430\u0431\u0438\u0440\u0438\u043d\u0442", desc: "\u0420\u043e\u0437\u043e\u0432\u044b\u0435 \u0437\u0430\u043b\u044b, \u043c\u044f\u0433\u043a\u0438\u0439 \u0441\u0442\u0430\u0440\u0442", floor: "#1c1028", wall: "#48225c", accent: "#ff72cb" },
    { id: "neon", name: "\uD83D\uDC9C \u041d\u0435\u043e\u043d\u043e\u0432\u044b\u0439 \u0441\u043a\u043b\u0435\u043f", desc: "\u041f\u043e\u0432\u044b\u0448\u0435\u043d\u043d\u044b\u0439 \u0442\u0435\u043c\u043f \u0431\u043e\u044f", floor: "#11162c", wall: "#2b376e", accent: "#6beeff" },
    { id: "crystal", name: "\uD83D\uDC8E \u041a\u0440\u0438\u0441\u0442\u0430\u043b\u044c\u043d\u044b\u0439 \u0441\u0430\u0434", desc: "\u041c\u043d\u043e\u0433\u043e \u0441\u0443\u043d\u0434\u0443\u043a\u043e\u0432 \u0438 \u044d\u043d\u0435\u0440\u0433\u0438\u0438", floor: "#122126", wall: "#215360", accent: "#5ef2d6" },
    { id: "throne", name: "\uD83D\uDC51 \u0422\u0440\u043e\u043d\u043d\u044b\u0439 \u0437\u0430\u043b", desc: "\u0418\u0441\u043f\u044b\u0442\u0430\u043d\u0438\u0435 \u0434\u043b\u044f \u0441\u0438\u043b\u044c\u043d\u044b\u0445", floor: "#26111c", wall: "#64213e", accent: "#ffd166" },
  ];

  const CLASSES = [
    { id: "melee", name: "\u2694\uFE0F \u0411\u043b\u0438\u0436\u043d\u0438\u0439", hp: 140, mp: 60, speed: 195, dmg: 24, desc: "\u041c\u043d\u043e\u0433\u043e HP, \u0440\u0443\u0431\u044f\u0449\u0438\u0439 \u0432\u0438\u0445\u0440\u044c" },
    { id: "ranged", name: "\uD83C\uDFF9 \u0414\u0430\u043b\u044c\u043d\u0438\u0439", hp: 100, mp: 90, speed: 220, dmg: 18, desc: "\u0411\u044b\u0441\u0442\u0440\u044b\u0435 \u0441\u043d\u0430\u0440\u044f\u0434\u044b \u0438 \u0437\u0430\u043b\u043f" },
    { id: "support", name: "\uD83D\uDC96 \u041f\u043e\u0434\u0434\u0435\u0440\u0436\u043a\u0430", hp: 120, mp: 110, speed: 205, dmg: 16, desc: "\u041b\u0435\u0447\u0435\u043d\u0438\u0435 \u0438 \u0430\u0443\u0440\u0430 \u0441\u0435\u0440\u0434\u0435\u0446" },
  ];

  const WEAPONS = {
    melee: [
      { id: "ribbon_blade", name: "\uD83C\uDF80 \u041a\u043b\u0438\u043d\u043e\u043a \u0431\u0430\u043d\u0442\u0438\u043a\u0430", power: 1.0, rate: 0.34, range: 64, desc: "\u0411\u0430\u0437\u043e\u0432\u044b\u0439 \u043c\u0435\u0447" },
      { id: "neon_katana", name: "\u26A1 \u041d\u0435\u043e\u043d-\u043a\u0430\u0442\u0430\u043d\u0430", power: 1.25, rate: 0.28, range: 74, desc: "\u0411\u044b\u0441\u0442\u0440\u0430\u044f \u0438 \u0434\u043b\u0438\u043d\u043d\u0430\u044f" },
    ],
    ranged: [
      { id: "heart_bow", name: "\uD83D\uDC98 \u041b\u0443\u043a \u0441\u0435\u0440\u0434\u0435\u0446", power: 1.0, rate: 0.32, speed: 460, desc: "\u0422\u043e\u0447\u043d\u044b\u0435 \u0441\u0442\u0440\u0435\u043b\u044b" },
      { id: "star_wand", name: "\u2728 \u0416\u0435\u0437\u043b \u0437\u0432\u0451\u0437\u0434", power: 1.28, rate: 0.27, speed: 520, desc: "\u041c\u043e\u0449\u043d\u044b\u0435 \u0437\u0432\u0451\u0437\u0434\u044b" },
    ],
    support: [
      { id: "plush_staff", name: "\uD83E\uDDF8 \u041f\u043b\u044e\u0448\u0435\u0432\u044b\u0439 \u043f\u043e\u0441\u043e\u0445", power: 1.0, rate: 0.35, speed: 410, desc: "\u0421\u0444\u0435\u0440\u044b \u0441\u0432\u0435\u0442\u0430" },
      { id: "prism_scepter", name: "\uD83D\uDD2E \u041f\u0440\u0438\u0437\u043c\u0430-\u0441\u043a\u0438\u043f\u0435\u0442\u0440", power: 1.24, rate: 0.29, speed: 470, desc: "\u0423\u0441\u0438\u043b\u0435\u043d\u043d\u0430\u044f \u043c\u0430\u0433\u0438\u044f" },
    ],
  };

  const ARTIFACT_POOL = [
    { id: "silk_ribbon", name: "\uD83C\uDF80 \u0428\u0451\u043b\u043a\u043e\u0432\u0430\u044f \u043b\u0435\u043d\u0442\u0430", desc: "+20% \u0441\u043a\u043e\u0440\u043e\u0441\u0442\u044c \u0430\u0442\u0430\u043a\u0438", apply: (p) => { p.attackRateMult *= 0.8; } },
    { id: "socks", name: "\uD83E\uDDE6 \u0427\u0451\u0440\u043d\u044b\u0435 \u0447\u0443\u043b\u043e\u0447\u043a\u0438", desc: "+18% \u0441\u043a\u043e\u0440\u043e\u0441\u0442\u044c \u0431\u0435\u0433\u0430", apply: (p) => { p.speed *= 1.18; } },
    { id: "heart_crystal", name: "\uD83D\uDC96 \u0421\u0435\u0440\u0434\u0435\u0447\u043d\u044b\u0439 \u043a\u0440\u0438\u0441\u0442\u0430\u043b\u043b", desc: "+35 \u043c\u0430\u043a\u0441. HP \u0438 \u0438\u0441\u0446\u0435\u043b\u0435\u043d\u0438\u0435", apply: (p) => { p.maxHp += 35; p.hp = Math.min(p.maxHp, p.hp + 45); } },
    { id: "neon_fang", name: "\uD83D\uDDE1 \u041d\u0435\u043e\u043d\u043e\u0432\u044b\u0439 \u043a\u043b\u044b\u043a", desc: "+25% \u0443\u0440\u043e\u043d \u043e\u0440\u0443\u0436\u0438\u044f", apply: (p) => { p.dmg *= 1.25; } },
    { id: "mana_bow", name: "\u2728 \u041c\u0430\u0433\u0438\u0447\u0435\u0441\u043a\u0438\u0439 \u0431\u0430\u043d\u0442\u0438\u043a", desc: "+30 \u043c\u0430\u043d\u044b \u0438 \u0431\u044b\u0441\u0442\u0440\u044b\u0439 \u0440\u0435\u0433\u0435\u043d", apply: (p) => { p.maxMp += 30; p.mp = p.maxMp; p.mpRegen += 4; } },
    { id: "cat_ears", name: "\uD83D\uDC31 \u041a\u043e\u0448\u0430\u0447\u044c\u0438 \u0443\u0448\u043a\u0438", desc: "\u0420\u044b\u0432\u043e\u043a \u0432\u043e\u0441\u0441\u0442\u0430\u043d\u0430\u0432\u043b\u0438\u0432\u0430\u0435\u0442\u0441\u044f \u043d\u0430 30% \u0431\u044b\u0441\u0442\u0440\u0435\u0435", apply: (p) => { p.dashCdMult *= 0.7; } },
  ];

  const DIFFICULTY_SCALE = {
    E: { rooms: 3, hpMult: 0.75, dmgMult: 0.7, speedMult: 0.9 },
    D: { rooms: 3, hpMult: 0.95, dmgMult: 0.9, speedMult: 0.95 },
    C: { rooms: 4, hpMult: 1.2, dmgMult: 1.15, speedMult: 1.0 },
    B: { rooms: 4, hpMult: 1.55, dmgMult: 1.4, speedMult: 1.08 },
    A: { rooms: 4, hpMult: 1.9, dmgMult: 1.65, speedMult: 1.14 },
  };

  const params = new URLSearchParams(window.location.search);
  const dungeonId = (params.get("dungeon_id") || "").trim();
  const initData = tg ? tg.initData : "";

  const state = {
    serverData: null,
    selectedMap: MAPS[0].id,
    selectedClass: CLASSES[0].id,
    selectedWeapon: WEAPONS.melee[0].id,
    running: false,
    paused: false,
    finished: false,
  };

  const els = {
    screens: {
      loading: document.getElementById("screen-loading"),
      prep: document.getElementById("screen-prep"),
      game: document.getElementById("screen-game"),
      result: document.getElementById("screen-result"),
    },
    loadingTitle: document.getElementById("loading-title"),
    loadingDesc: document.getElementById("loading-desc"),
    retryBtn: document.getElementById("btn-retry-load"),
    prepBadge: document.getElementById("prep-dungeon-badge"),
    prepTitle: document.getElementById("prep-dungeon-title"),
    prepName: document.getElementById("prep-player-name"),
    prepStats: document.getElementById("prep-player-stats"),
    prepTraining: document.getElementById("prep-training-note"),
    prepHardcore: document.getElementById("prep-hardcore-note"),
    mapList: document.getElementById("map-list"),
    classList: document.getElementById("class-list"),
    weaponList: document.getElementById("weapon-list"),
    gearLine: document.getElementById("gear-bonus-line"),
    btnOptimize: document.getElementById("btn-optimize"),
    btnStart: document.getElementById("btn-start-run"),
    canvas: document.getElementById("game-canvas"),
    hudHpFill: document.getElementById("hud-hp-fill"),
    hudHpText: document.getElementById("hud-hp-text"),
    hudMpFill: document.getElementById("hud-mp-fill"),
    hudMpText: document.getElementById("hud-mp-text"),
    hudRoom: document.getElementById("hud-room"),
    hudLives: document.getElementById("hud-lives"),
    hudCoins: document.getElementById("hud-coins"),
    trainingBanner: document.getElementById("training-banner"),
    joyZone: document.getElementById("joystick-zone"),
    joyKnob: document.getElementById("joystick-knob"),
    btnAttack: document.getElementById("btn-attack"),
    btnSkill: document.getElementById("btn-skill"),
    btnDash: document.getElementById("btn-dash"),
    btnLoot: document.getElementById("btn-loot"),
    modalArtifacts: document.getElementById("modal-artifacts"),
    artifactChoices: document.getElementById("artifact-choices"),
    resIcon: document.getElementById("result-icon"),
    resTitle: document.getElementById("result-title"),
    resSub: document.getElementById("result-subtitle"),
    resTime: document.getElementById("res-time"),
    resDmgDealt: document.getElementById("res-dmg-dealt"),
    resDmgTaken: document.getElementById("res-dmg-taken"),
    resCoins: document.getElementById("res-coins"),
    resLootBox: document.getElementById("res-loot-box"),
    resLootList: document.getElementById("res-loot-list"),
    btnCloseApp: document.getElementById("btn-close-app"),
  };

  function showScreen(name) {
    Object.entries(els.screens).forEach(([k, el]) => {
      el.classList.toggle("active", k === name);
    });
  }

  async function apiRequest(url, options = {}) {
    const res = await fetch(url, {
      ...options,
      headers: {
        "Content-Type": "application/json",
        "X-Telegram-Init-Data": initData,
        ...(options.headers || {}),
      },
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.detail || `\u041e\u0448\u0438\u0431\u043a\u0430 \u0441\u0435\u0440\u0432\u0435\u0440\u0430 (${res.status})`);
    }
    return data;
  }

  async function loadDungeonState() {
    showScreen("loading");
    els.retryBtn.classList.add("hidden");

    if (!dungeonId) {
      els.loadingTitle.textContent = "\u041d\u0435\u0442 ID \u043f\u043e\u0434\u0437\u0435\u043c\u0435\u043b\u044c\u044f";
      els.loadingDesc.textContent = "\u041e\u0442\u043a\u0440\u043e\u0439 Mini App \u0447\u0435\u0440\u0435\u0437 \u043a\u0430\u0440\u0442\u043e\u0447\u043a\u0443 \u0432 \u0447\u0430\u0442\u0435.";
      return;
    }

    try {
      const data = await apiRequest(`/api/dungeon/state?dungeon_id=${encodeURIComponent(dungeonId)}`);
      state.serverData = data;
      renderPreparation();
      showScreen("prep");
    } catch (err) {
      els.loadingTitle.textContent = "\u041d\u0435 \u0443\u0434\u0430\u043b\u043e\u0441\u044c \u0432\u043e\u0439\u0442\u0438";
      els.loadingDesc.textContent = err.message;
      els.retryBtn.classList.remove("hidden");
    }
  }

  function renderPreparation() {
    const { dungeon, player } = state.serverData;
    els.prepBadge.textContent = `\u0420\u0410\u041d\u0413 ${dungeon.code} \u2022 ${dungeon.difficulty}`;
    els.prepTitle.textContent = dungeon.title;
    els.prepName.textContent = player.username;
    els.prepStats.textContent = `\u0423\u0440. ${player.level} \u2022 ${player.femcoins} \uD83E\uDE99`;

    els.prepTraining.classList.toggle("hidden", !dungeon.training);
    els.prepHardcore.classList.toggle("hidden", dungeon.code !== "A");

    const bonusDmg = Math.min(player.blades, 5) * 3;
    const bonusHp = Math.min(player.armor + player.shields, 5) * 8;
    els.gearLine.textContent = `\u0411\u043e\u043d\u0443\u0441 \u0438\u043d\u0432\u0435\u043d\u0442\u0430\u0440\u044f: +${bonusDmg} \u0443\u0440\u043e\u043d (\u043a\u043b\u0438\u043d\u043a\u0438: ${player.blades}), +${bonusHp} HP (\u0437\u0430\u0449\u0438\u0442\u0430: ${player.armor + player.shields})`;

    renderChoices();
  }

  function renderChoices() {
    els.mapList.innerHTML = MAPS.map((m) => `
      <button type="button" class="choice-item ${state.selectedMap === m.id ? "selected" : ""}" data-map="${m.id}">
        <strong>${m.name}</strong>
        <span>${m.desc}</span>
      </button>
    `).join("");

    els.classList.innerHTML = CLASSES.map((c) => `
      <button type="button" class="choice-item ${state.selectedClass === c.id ? "selected" : ""}" data-class="${c.id}">
        <strong>${c.name}</strong>
        <span>HP ${c.hp} \u2022 \u0423\u0440\u043e\u043d ${c.dmg}</span>
        <span>${c.desc}</span>
      </button>
    `).join("");

    const classWeapons = WEAPONS[state.selectedClass];
    if (!classWeapons.some((w) => w.id === state.selectedWeapon)) {
      state.selectedWeapon = classWeapons[0].id;
    }

    els.weaponList.innerHTML = classWeapons.map((w) => `
      <button type="button" class="choice-item ${state.selectedWeapon === w.id ? "selected" : ""}" data-weapon="${w.id}">
        <strong>${w.name}</strong>
        <span>\u041c\u043d\u043e\u0436. x${w.power.toFixed(2)} \u2022 ${w.desc}</span>
      </button>
    `).join("");

    els.mapList.querySelectorAll("[data-map]").forEach((btn) => {
      btn.onclick = () => { state.selectedMap = btn.dataset.map; renderChoices(); };
    });
    els.classList.querySelectorAll("[data-class]").forEach((btn) => {
      btn.onclick = () => { state.selectedClass = btn.dataset.class; renderChoices(); };
    });
    els.weaponList.querySelectorAll("[data-weapon]").forEach((btn) => {
      btn.onclick = () => { state.selectedWeapon = btn.dataset.weapon; renderChoices(); };
    });
  }

  els.btnOptimize.onclick = () => {
    const classWeapons = WEAPONS[state.selectedClass];
    const best = [...classWeapons].sort((a, b) => b.power - a.power)[0];
    state.selectedWeapon = best.id;
    renderChoices();
  };

  els.retryBtn.onclick = loadDungeonState;
  els.btnCloseApp.onclick = () => {
    if (tg) tg.close();
  };

  // ==================== GAME ENGINE ====================
  const ctx = els.canvas.getContext("2d");
  const ARENA_W = 1100;
  const ARENA_H = 760;

  let game = null;
  const keys = {};
  const joy = { active: false, pointerId: null, dx: 0, dy: 0, cx: 0, cy: 0 };

  function resizeCanvas() {
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    els.canvas.width = Math.floor(window.innerWidth * dpr);
    els.canvas.height = Math.floor(window.innerHeight * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  }

  window.addEventListener("resize", resizeCanvas);

  window.addEventListener("keydown", (e) => {
    keys[e.code] = true;
    if (!state.running || state.paused) return;
    if (e.code === "Space") doDash();
    if (e.code === "KeyJ") doAttack();
    if (e.code === "KeyK") doSkill();
    if (e.code === "KeyE") doInteract();
  });
  window.addEventListener("keyup", (e) => { keys[e.code] = false; });

  // Virtual Joystick with Pointer Events (supports simultaneous buttons)
  els.joyZone.addEventListener("pointerdown", (e) => {
    e.preventDefault();
    const rect = els.joyZone.getBoundingClientRect();
    joy.active = true;
    joy.pointerId = e.pointerId;
    joy.cx = rect.left + rect.width / 2;
    joy.cy = rect.top + rect.height / 2;
    els.joyZone.setPointerCapture(e.pointerId);
    updateJoy(e.clientX, e.clientY);
  });

  els.joyZone.addEventListener("pointermove", (e) => {
    if (!joy.active || e.pointerId !== joy.pointerId) return;
    updateJoy(e.clientX, e.clientY);
  });

  function resetJoy(e) {
    if (e && joy.pointerId !== e.pointerId) return;
    joy.active = false;
    joy.pointerId = null;
    joy.dx = 0;
    joy.dy = 0;
    els.joyKnob.style.transform = "translate(0px, 0px)";
  }

  els.joyZone.addEventListener("pointerup", resetJoy);
  els.joyZone.addEventListener("pointercancel", resetJoy);

  function updateJoy(x, y) {
    const maxR = 38;
    const vx = x - joy.cx;
    const vy = y - joy.cy;
    const dist = Math.hypot(vx, vy) || 1;
    const clamped = Math.min(dist, maxR);
    joy.dx = (vx / dist) * (clamped / maxR);
    joy.dy = (vy / dist) * (clamped / maxR);
    const kx = (vx / dist) * clamped;
    const ky = (vy / dist) * clamped;
    els.joyKnob.style.transform = `translate(${kx}px, ${ky}px)`;
  }

  els.btnAttack.addEventListener("pointerdown", (e) => { e.preventDefault(); doAttack(); });
  els.btnSkill.addEventListener("pointerdown", (e) => { e.preventDefault(); doSkill(); });
  els.btnDash.addEventListener("pointerdown", (e) => { e.preventDefault(); doDash(); });
  els.btnLoot.addEventListener("pointerdown", (e) => { e.preventDefault(); doInteract(); });

  function startRun() {
    resizeCanvas();
    const { dungeon, player: dbPlayer } = state.serverData;
    const cls = CLASSES.find((c) => c.id === state.selectedClass);
    const weapon = WEAPONS[state.selectedClass].find((w) => w.id === state.selectedWeapon);
    const mapCfg = MAPS.find((m) => m.id === state.selectedMap);
    const scale = DIFFICULTY_SCALE[dungeon.code] || DIFFICULTY_SCALE.C;

    const bonusDmg = Math.min(dbPlayer.blades, 5) * 3;
    const bonusHp = Math.min(dbPlayer.armor + dbPlayer.shields, 5) * 8;

    game = {
      dungeon,
      mapCfg,
      scale,
      cls,
      weapon,
      room: 1,
      totalRooms: scale.rooms,
      roomCleared: false,
      startedAt: performance.now(),
      lastTick: performance.now(),
      deaths: 0,
      damageDealt: 0,
      damageTaken: 0,
      coinsCollected: 0,
      player: {
        x: 160,
        y: ARENA_H / 2,
        r: 18,
        hp: cls.hp + bonusHp,
        maxHp: cls.hp + bonusHp,
        mp: cls.mp,
        maxMp: cls.mp,
        mpRegen: 6,
        speed: cls.speed,
        dmg: Math.round((cls.dmg + bonusDmg) * weapon.power),
        attackCd: 0,
        attackRateMult: 1,
        skillCd: 0,
        dashCd: 0,
        dashCdMult: 1,
        dashTime: 0,
        dashVx: 1,
        dashVy: 0,
        invuln: 0,
        facingX: 1,
        facingY: 0,
        slashTimer: 0,
      },
      enemies: [],
      bullets: [],
      enemyBullets: [],
      chests: [],
      telegraphs: [],
      floaters: [],
      portalOpen: false,
    };

    state.running = true;
    state.paused = false;
    state.finished = false;
    showScreen("game");
    spawnRoom(1);
    requestAnimationFrame(loop);
  }

  els.btnStart.onclick = startRun;

  function spawnRoom(roomNum) {
    game.room = roomNum;
    game.roomCleared = false;
    game.portalOpen = false;
    game.enemies = [];
    game.bullets = [];
    game.enemyBullets = [];
    game.telegraphs = [];
    game.chests = [];
    game.player.x = 130;
    game.player.y = ARENA_H / 2;

    const isBoss = roomNum === game.totalRooms;
    const { hpMult, dmgMult, speedMult } = game.scale;

    if (isBoss) {
      game.enemies.push({
        isBoss: true,
        x: ARENA_W - 220,
        y: ARENA_H / 2,
        r: 36,
        hp: Math.round(420 * hpMult),
        maxHp: Math.round(420 * hpMult),
        dmg: Math.round(22 * dmgMult),
        speed: 95 * speedMult,
        phase: 1,
        shootTimer: 1.4,
        aoeTimer: 3.0,
        summonTimer: 6.5,
      });
    } else {
      const count = 3 + roomNum * 2;
      for (let i = 0; i < count; i++) {
        const ranged = i % 3 === 1;
        game.enemies.push({
          isBoss: false,
          ranged,
          x: 440 + Math.random() * (ARENA_W - 540),
          y: 90 + Math.random() * (ARENA_H - 180),
          r: ranged ? 15 : 17,
          hp: Math.round((ranged ? 45 : 65) * hpMult),
          maxHp: Math.round((ranged ? 45 : 65) * hpMult),
          dmg: Math.round((ranged ? 11 : 14) * dmgMult),
          speed: (ranged ? 88 : 118) * speedMult,
          shootTimer: 1 + Math.random() * 1.4,
        });
      }
      game.chests.push({
        x: ARENA_W * 0.55,
        y: 120 + Math.random() * (ARENA_H - 240),
        opened: false,
      });
    }

    if (game.dungeon.training) {
      els.trainingBanner.classList.remove("hidden");
      els.trainingBanner.textContent = isBoss
        ? "\uD83D\uDC51 \u0411\u043e\u0441\u0441! \u0423\u043a\u043b\u043e\u043d\u044f\u0439\u0441\u044f \u0440\u044b\u0432\u043a\u043e\u043c (\uD83D\uDCA8) \u043e\u0442 \u043a\u0440\u0430\u0441\u043d\u044b\u0445 \u043a\u0440\u0443\u0433\u043e\u0432!"
        : "\uD83C\uDF93 \u0414\u0432\u0438\u0433\u0430\u0439\u0441\u044f \u0441\u0442\u0438\u043a\u043e\u043c \u0441\u043b\u0435\u0432\u0430, \u0430\u0442\u0430\u043a\u0443\u0439 \u0438 \u043f\u043e\u0434\u0431\u0438\u0440\u0430\u0439 \u0441\u0443\u043d\u0434\u0443\u043a\u0438!";
    } else {
      els.trainingBanner.classList.add("hidden");
    }

    updateHud();
  }

  function nearestEnemy() {
    let best = null;
    let bestD = Infinity;
    for (const e of game.enemies) {
      const d = Math.hypot(e.x - game.player.x, e.y - game.player.y);
      if (d < bestD) { bestD = d; best = e; }
    }
    return best;
  }

  function doAttack() {
    if (!state.running || state.paused || !game) return;
    const p = game.player;
    if (p.attackCd > 0) return;

    p.attackCd = game.weapon.rate * p.attackRateMult;
    const target = nearestEnemy();
    let ax = p.facingX;
    let ay = p.facingY;
    if (target) {
      const d = Math.hypot(target.x - p.x, target.y - p.y) || 1;
      ax = (target.x - p.x) / d;
      ay = (target.y - p.y) / d;
      p.facingX = ax;
      p.facingY = ay;
    }

    if (game.cls.id === "melee") {
      p.slashTimer = 0.16;
      const range = game.weapon.range + 22;
      for (const e of game.enemies) {
        if (Math.hypot(e.x - p.x, e.y - p.y) <= range + e.r) {
          hitEnemy(e, p.dmg);
        }
      }
    } else {
      game.bullets.push({
        x: p.x + ax * 16,
        y: p.y + ay * 16,
        vx: ax * game.weapon.speed,
        vy: ay * game.weapon.speed,
        dmg: p.dmg,
        r: 6,
        life: 1.4,
        color: game.cls.id === "ranged" ? "#ff84d8" : "#78f3df",
      });
    }
  }

  function doSkill() {
    if (!state.running || state.paused || !game) return;
    const p = game.player;
    if (p.skillCd > 0 || p.mp < 20) return;

    p.mp -= 20;
    p.skillCd = 3.2;

    if (game.cls.id === "support") {
      const heal = 35;
      p.hp = Math.min(p.maxHp, p.hp + heal);
      addFloater(p.x, p.y - 20, `+${heal} HP`, "#5ef2d6");
      for (const e of game.enemies) {
        if (Math.hypot(e.x - p.x, e.y - p.y) < 160) {
          hitEnemy(e, Math.round(p.dmg * 1.4));
        }
      }
    } else if (game.cls.id === "melee") {
      p.slashTimer = 0.25;
      for (const e of game.enemies) {
        if (Math.hypot(e.x - p.x, e.y - p.y) < 145) {
          hitEnemy(e, Math.round(p.dmg * 1.9));
        }
      }
    } else {
      for (let i = -2; i <= 2; i++) {
        const baseAngle = Math.atan2(p.facingY, p.facingX) + i * 0.18;
        game.bullets.push({
          x: p.x,
          y: p.y,
          vx: Math.cos(baseAngle) * 520,
          vy: Math.sin(baseAngle) * 520,
          dmg: Math.round(p.dmg * 0.9),
          r: 7,
          life: 1.2,
          color: "#ffd166",
        });
      }
    }
  }

  function doDash() {
    if (!state.running || state.paused || !game) return;
    const p = game.player;
    if (p.dashCd > 0) return;
    p.dashCd = 1.6 * p.dashCdMult;
    p.dashTime = 0.18;
    p.invuln = Math.max(p.invuln, 0.28);
    p.dashVx = p.facingX;
    p.dashVy = p.facingY;
  }

  function doInteract() {
    if (!state.running || state.paused || !game) return;
    const p = game.player;
    for (const c of game.chests) {
      if (!c.opened && Math.hypot(c.x - p.x, c.y - p.y) < 62) {
        c.opened = true;
        const coins = 12 + Math.floor(Math.random() * 18);
        game.coinsCollected += coins;
        p.hp = Math.min(p.maxHp, p.hp + 20);
        p.mp = Math.min(p.maxMp, p.mp + 20);
        addFloater(c.x, c.y - 16, `+${coins} \uD83E\uDE99`, "#ffd166");
      }
    }
    if (game.portalOpen && p.x > ARENA_W - 140 && Math.abs(p.y - ARENA_H / 2) < 90) {
      spawnRoom(game.room + 1);
    }
  }

  function hitEnemy(enemy, dmg) {
    enemy.hp -= dmg;
    game.damageDealt += dmg;
    addFloater(enemy.x, enemy.y - enemy.r, `-${dmg}`, "#ff9ee2");
  }

  function damagePlayer(dmg) {
    const p = game.player;
    if (p.invuln > 0) return;
    p.hp -= dmg;
    p.invuln = 0.65;
    game.damageTaken += dmg;
    addFloater(p.x, p.y - 24, `-${dmg}`, "#ff4f70");

    if (p.hp <= 0) {
      game.deaths += 1;
      const maxLives = game.dungeon.lives;
      if (maxLives > 0 && game.deaths >= maxLives) {
        p.hp = 0;
        finishGame(false);
      } else {
        p.hp = p.maxHp;
        p.mp = p.maxMp;
        p.invuln = 1.6;
        addFloater(p.x, p.y - 36, "\uD83D\uDC96 \u0412\u043e\u0437\u0440\u043e\u0436\u0434\u0435\u043d\u0438\u0435!", "#5ef2d6");
      }
    }
  }

  function addFloater(x, y, text, color) {
    game.floaters.push({ x, y, text, color, life: 0.75 });
  }

  function openArtifactModal() {
    state.paused = true;
    const picks = [...ARTIFACT_POOL].sort(() => Math.random() - 0.5).slice(0, 3);
    els.artifactChoices.innerHTML = picks.map((a, idx) => `
      <button type="button" class="artifact-btn" data-art="${idx}">
        <strong>${a.name}</strong>
        <span>${a.desc}</span>
      </button>
    `).join("");

    els.artifactChoices.querySelectorAll("[data-art]").forEach((btn) => {
      btn.onclick = () => {
        const chosen = picks[Number(btn.dataset.art)];
        chosen.apply(game.player);
        els.modalArtifacts.classList.add("hidden");
        state.paused = false;
        game.lastTick = performance.now();
        game.portalOpen = true;
        addFloater(game.player.x, game.player.y - 28, chosen.name, "#5ef2d6");
      };
    });

    els.modalArtifacts.classList.remove("hidden");
  }

  function update(dt) {
    const p = game.player;
    p.attackCd = Math.max(0, p.attackCd - dt);
    p.skillCd = Math.max(0, p.skillCd - dt);
    p.dashCd = Math.max(0, p.dashCd - dt);
    p.invuln = Math.max(0, p.invuln - dt);
    p.slashTimer = Math.max(0, p.slashTimer - dt);
    p.mp = Math.min(p.maxMp, p.mp + p.mpRegen * dt);

    let mx = joy.dx;
    let my = joy.dy;
    if (keys.KeyW || keys.ArrowUp) my -= 1;
    if (keys.KeyS || keys.ArrowDown) my += 1;
    if (keys.KeyA || keys.ArrowLeft) mx -= 1;
    if (keys.KeyD || keys.ArrowRight) mx += 1;

    const len = Math.hypot(mx, my);
    if (len > 0.05) {
      const nx = mx / Math.max(1, len);
      const ny = my / Math.max(1, len);
      p.facingX = nx;
      p.facingY = ny;
      if (p.dashTime <= 0) {
        p.x += nx * p.speed * dt;
        p.y += ny * p.speed * dt;
      }
    }

    if (p.dashTime > 0) {
      p.dashTime -= dt;
      p.x += p.dashVx * 560 * dt;
      p.y += p.dashVy * 560 * dt;
    }

    p.x = Math.max(40, Math.min(ARENA_W - 40, p.x));
    p.y = Math.max(40, Math.min(ARENA_H - 40, p.y));

    for (const b of game.bullets) {
      b.x += b.vx * dt;
      b.y += b.vy * dt;
      b.life -= dt;
      for (const e of game.enemies) {
        if (Math.hypot(b.x - e.x, b.y - e.y) <= b.r + e.r) {
          hitEnemy(e, b.dmg);
          b.life = 0;
          break;
        }
      }
    }
    game.bullets = game.bullets.filter((b) => b.life > 0 && b.x > 20 && b.x < ARENA_W - 20 && b.y > 20 && b.y < ARENA_H - 20);

    for (const e of game.enemies) {
      const dx = p.x - e.x;
      const dy = p.y - e.y;
      const dist = Math.hypot(dx, dy) || 1;
      e.x += (dx / dist) * e.speed * dt;
      e.y += (dy / dist) * e.speed * dt;

      if (dist <= e.r + p.r) {
        damagePlayer(e.dmg);
      }

      if (e.isBoss) {
        if (e.phase === 1 && e.hp <= e.maxHp * 0.5) {
          e.phase = 2;
          e.speed *= 1.25;
          addFloater(e.x, e.y - 46, "\uD83D\uDD25 \u0424\u0410\u0417\u0410 2!", "#ffd166");
        }
        e.shootTimer -= dt;
        if (e.shootTimer <= 0) {
          e.shootTimer = e.phase === 2 ? 0.95 : 1.45;
          const bullets = e.phase === 2 ? 8 : 5;
          const base = Math.atan2(dy, dx);
          for (let i = 0; i < bullets; i++) {
            const ang = base + (i - (bullets - 1) / 2) * 0.28;
            game.enemyBullets.push({ x: e.x, y: e.y, vx: Math.cos(ang) * 260, vy: Math.sin(ang) * 260, dmg: e.dmg, r: 7, life: 3 });
          }
        }
        e.aoeTimer -= dt;
        if (e.aoeTimer <= 0) {
          e.aoeTimer = e.phase === 2 ? 2.4 : 3.4;
          game.telegraphs.push({ x: p.x, y: p.y, r: 78, timer: 1.05, dmg: Math.round(e.dmg * 1.4) });
        }
        e.summonTimer -= dt;
        if (e.summonTimer <= 0 && game.enemies.length < 6) {
          e.summonTimer = 6.0;
          game.enemies.push({
            isBoss: false,
            ranged: false,
            x: Math.max(80, Math.min(ARENA_W - 80, e.x + (Math.random() - 0.5) * 140)),
            y: Math.max(80, Math.min(ARENA_H - 80, e.y + (Math.random() - 0.5) * 140)),
            r: 15,
            hp: Math.round(45 * game.scale.hpMult),
            maxHp: Math.round(45 * game.scale.hpMult),
            dmg: Math.round(12 * game.scale.dmgMult),
            speed: 120,
            shootTimer: 1.5,
          });
        }
      } else if (e.ranged) {
        e.shootTimer -= dt;
        if (e.shootTimer <= 0) {
          e.shootTimer = 2.0;
          game.enemyBullets.push({ x: e.x, y: e.y, vx: (dx / dist) * 220, vy: (dy / dist) * 220, dmg: e.dmg, r: 6, life: 2.8 });
        }
      }
    }

    for (const b of game.enemyBullets) {
      b.x += b.vx * dt;
      b.y += b.vy * dt;
      b.life -= dt;
      if (Math.hypot(b.x - p.x, b.y - p.y) <= b.r + p.r) {
        damagePlayer(b.dmg);
        b.life = 0;
      }
    }
    game.enemyBullets = game.enemyBullets.filter((b) => b.life > 0);

    for (const t of game.telegraphs) {
      t.timer -= dt;
      if (t.timer <= 0) {
        if (Math.hypot(p.x - t.x, p.y - t.y) <= t.r + p.r) {
          damagePlayer(t.dmg);
        }
      }
    }
    game.telegraphs = game.telegraphs.filter((t) => t.timer > 0);

    game.enemies = game.enemies.filter((e) => e.hp > 0);

    if (!game.roomCleared && game.enemies.length === 0) {
      game.roomCleared = true;
      if (game.room >= game.totalRooms) {
        finishGame(true);
        return;
      }
      openArtifactModal();
    }

    // Auto-enter portal when cleared & walking into it
    if (game.portalOpen && p.x > ARENA_W - 115 && Math.abs(p.y - ARENA_H / 2) < 65) {
      spawnRoom(game.room + 1);
      return;
    }

    const nearChest = game.chests.some((c) => !c.opened && Math.hypot(c.x - p.x, c.y - p.y) < 62);
    els.btnLoot.classList.toggle("hidden", !nearChest);

    for (const f of game.floaters) {
      f.y -= 26 * dt;
      f.life -= dt;
    }
    game.floaters = game.floaters.filter((f) => f.life > 0);

    updateHud();
  }

  function updateHud() {
    const p = game.player;
    els.hudHpFill.style.width = `${Math.max(0, (p.hp / p.maxHp) * 100)}%`;
    els.hudHpText.textContent = `HP ${Math.max(0, Math.ceil(p.hp))}/${p.maxHp}`;
    els.hudMpFill.style.width = `${Math.max(0, (p.mp / p.maxMp) * 100)}%`;
    els.hudMpText.textContent = `MP ${Math.floor(p.mp)}/${p.maxMp}`;
    els.hudRoom.textContent = `\u041a\u043e\u043c\u043d\u0430\u0442\u0430 ${game.room}/${game.totalRooms}`;

    const maxLives = game.dungeon.lives;
    const livesLabel = maxLives === 0 ? "\u221e" : Math.max(0, maxLives - game.deaths);
    els.hudLives.textContent = `\u2764\uFE0F ${livesLabel}`;
    els.hudCoins.textContent = `\uD83E\uDE99 ${game.coinsCollected}`;
  }

  function render() {
    const w = window.innerWidth;
    const h = window.innerHeight;
    ctx.clearRect(0, 0, w, h);

    const p = game.player;
    const camX = Math.max(0, Math.min(ARENA_W - w, p.x - w / 2));
    const camY = Math.max(0, Math.min(ARENA_H - h, p.y - h / 2));

    ctx.save();
    ctx.translate(-camX, -camY);

    // Arena floor & walls
    ctx.fillStyle = game.mapCfg.floor;
    ctx.fillRect(0, 0, ARENA_W, ARENA_H);
    ctx.strokeStyle = game.mapCfg.wall;
    ctx.lineWidth = 28;
    ctx.strokeRect(14, 14, ARENA_W - 28, ARENA_H - 28);

    // Subtle tile grid
    ctx.strokeStyle = "rgba(255,255,255,0.04)";
    ctx.lineWidth = 1;
    for (let x = 60; x < ARENA_W; x += 60) {
      ctx.beginPath(); ctx.moveTo(x, 28); ctx.lineTo(x, ARENA_H - 28); ctx.stroke();
    }
    for (let y = 60; y < ARENA_H; y += 60) {
      ctx.beginPath(); ctx.moveTo(28, y); ctx.lineTo(ARENA_W - 28, y); ctx.stroke();
    }

    // Portal to next room
    if (game.portalOpen) {
      ctx.fillStyle = "rgba(94, 242, 214, 0.35)";
      ctx.beginPath();
      ctx.arc(ARENA_W - 75, ARENA_H / 2, 42, 0, Math.PI * 2);
      ctx.fill();
      ctx.strokeStyle = "#5ef2d6";
      ctx.lineWidth = 3;
      ctx.stroke();
    }

    // Chests
    for (const c of game.chests) {
      ctx.fillStyle = c.opened ? "#524163" : "#ffd166";
      ctx.fillRect(c.x - 16, c.y - 12, 32, 24);
      ctx.strokeStyle = "#fff";
      ctx.lineWidth = 2;
      ctx.strokeRect(c.x - 16, c.y - 12, 32, 24);
    }

    // Boss telegraphs
    for (const t of game.telegraphs) {
      ctx.fillStyle = "rgba(255, 65, 100, 0.25)";
      ctx.beginPath();
      ctx.arc(t.x, t.y, t.r, 0, Math.PI * 2);
      ctx.fill();
      ctx.strokeStyle = "#ff4f70";
      ctx.lineWidth = 2;
      ctx.stroke();
    }

    // Enemies
    for (const e of game.enemies) {
      ctx.fillStyle = e.isBoss ? "#ff3870" : (e.ranged ? "#b37bff" : "#ff7aa8");
      ctx.beginPath();
      ctx.arc(e.x, e.y, e.r, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = "#160920";
      ctx.fillRect(e.x - e.r, e.y - e.r - 10, e.r * 2, 5);
      ctx.fillStyle = "#ff5c93";
      ctx.fillRect(e.x - e.r, e.y - e.r - 10, e.r * 2 * Math.max(0, e.hp / e.maxHp), 5);
    }

    // Bullets
    for (const b of game.bullets) {
      ctx.fillStyle = b.color;
      ctx.beginPath();
      ctx.arc(b.x, b.y, b.r, 0, Math.PI * 2);
      ctx.fill();
    }
    for (const b of game.enemyBullets) {
      ctx.fillStyle = "#ff4f70";
      ctx.beginPath();
      ctx.arc(b.x, b.y, b.r, 0, Math.PI * 2);
      ctx.fill();
    }

    // Player
    if (p.slashTimer > 0) {
      ctx.strokeStyle = "rgba(255, 153, 221, 0.75)";
      ctx.lineWidth = 5;
      ctx.beginPath();
      ctx.arc(p.x, p.y, game.weapon.range + 18, 0, Math.PI * 2);
      ctx.stroke();
    }
    ctx.globalAlpha = p.invuln > 0 ? 0.55 : 1;
    ctx.fillStyle = game.mapCfg.accent;
    ctx.beginPath();
    ctx.arc(p.x, p.y, p.r, 0, Math.PI * 2);
    ctx.fill();
    ctx.strokeStyle = "#ffffff";
    ctx.lineWidth = 3;
    ctx.stroke();
    ctx.globalAlpha = 1;

    // Floaters
    ctx.font = "bold 14px sans-serif";
    ctx.textAlign = "center";
    for (const f of game.floaters) {
      ctx.fillStyle = f.color;
      ctx.fillText(f.text, f.x, f.y);
    }

    ctx.restore();
  }

  function loop(nowMs) {
    if (!state.running) return;
    const dt = Math.min(0.05, (nowMs - game.lastTick) / 1000);
    game.lastTick = nowMs;
    if (!state.paused) {
      update(dt);
    }
    render();
    if (state.running) {
      requestAnimationFrame(loop);
    }
  }

  async function finishGame(success) {
    if (state.finished) return;
    state.finished = true;
    state.running = false;

    const elapsedSec = Math.max(1, Math.round((performance.now() - game.startedAt) / 1000));
    showScreen("loading");
    els.loadingTitle.textContent = "\u0421\u043e\u0445\u0440\u0430\u043d\u044f\u0435\u043c \u0438\u0442\u043e\u0433\u0438 \u0437\u0430\u0431\u0435\u0433\u0430...";
    els.loadingDesc.textContent = "\u0421\u0435\u0440\u0432\u0435\u0440 \u043f\u043e\u0434\u0441\u0447\u0438\u0442\u044b\u0432\u0430\u0435\u0442 \u043d\u0430\u0433\u0440\u0430\u0434\u0443";

    try {
      const res = await apiRequest("/api/dungeon/finish", {
        method: "POST",
        body: JSON.stringify({
          dungeon_id: dungeonId,
          success,
          deaths: game.deaths,
          damage_dealt: game.damageDealt,
          damage_taken: game.damageTaken,
          time_seconds: elapsedSec,
          rooms_cleared: game.room,
          hero_class: game.cls.id,
        }),
      });

      const mins = Math.floor(elapsedSec / 60);
      const secs = String(elapsedSec % 60).padStart(2, "0");

      els.resIcon.textContent = res.success ? "\uD83C\uDFC6" : "\uD83D\uDC94";
      els.resTitle.textContent = res.success ? "\u041f\u043e\u0434\u0437\u0435\u043c\u0435\u043b\u044c\u0435 \u0437\u0430\u0447\u0438\u0449\u0435\u043d\u043e!" : "\u041f\u043e\u0440\u0430\u0436\u0435\u043d\u0438\u0435";
      els.resSub.textContent = res.success
        ? `\u041e\u043f\u044b\u0442: +${res.experience_awarded}`
        : (res.coins_lost > 0 ? `\u0428\u0442\u0440\u0430\u0444: -${res.coins_lost} \uD83E\uDE99` : "\u041f\u043e\u043f\u0440\u043e\u0431\u0443\u0439 \u0441\u043d\u043e\u0432\u0430!");
      els.resTime.textContent = `${mins}:${secs}`;
      els.resDmgDealt.textContent = String(game.damageDealt);
      els.resDmgTaken.textContent = String(game.damageTaken);
      els.resCoins.textContent = res.success ? `+${res.coins_awarded}` : `-${res.coins_lost}`;

      if (res.loot && res.loot.length > 0) {
        els.resLootBox.classList.remove("hidden");
        els.resLootList.textContent = res.loot.join(", ");
      } else {
        els.resLootBox.classList.add("hidden");
      }

      showScreen("result");
    } catch (err) {
      els.loadingTitle.textContent = "\u041e\u0448\u0438\u0431\u043a\u0430 \u0441\u043e\u0445\u0440\u0430\u043d\u0435\u043d\u0438\u044f";
      els.loadingDesc.textContent = err.message;
      els.retryBtn.classList.remove("hidden");
    }
  }

  loadDungeonState();
})();
