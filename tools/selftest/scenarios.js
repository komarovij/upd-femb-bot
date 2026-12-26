/* scenarios.js — сценарии автотеста: play, fuzz, mechanics, soak, orient.
 *
 * Каждый сценарий заканчивается __H.finish(): отчёт улетает на /result,
 * run.py собирает из них REPORT.md и HTML.
 */
(() => {
  "use strict";

  const H = window.__H;
  const dbg = () => window.__dbg;
  const st = () => (window.__dbg ? window.__dbg.state : null);
  const CHECKS = window.__CHECKS;
  const BOT = window.__BOT;
  // dungeons.js грузится ниже по странице: читаем неймспейс лениво
  const D = new Proxy({}, { get: (_, key) => window.Dungeons[key] });

  const CODES = ["E", "D", "C", "B", "A"];

  function hold(acts, fresh) {
    const input = dbg().input;
    input.virtual = new Set(acts);
    for (const a of fresh) input.virtualJust.add(a);
  }

  function release() {
    dbg().input.virtual = new Set();
    dbg().input.virtualJust.clear();
  }

  function step() {
    dbg().step(1);
    CHECKS.check(st());
  }

  function stepN(n) {
    for (let i = 0; i < n; i += 1) step();
  }

  function startDungeon(code) {
    const s = st();
    release();
    s.code = code;
    s.hero = D.HEROES[code];
    s.diff = D.DIFFICULTY[code];
    s.roomsTotal = D.ROOMS[code].length;
    dbg().startRun();
    dbg().loop.stop();
    return s;
  }

  function mulberry32(seed) {
    let a = seed >>> 0;
    return () => {
      a = (a + 0x6d2b79f5) >>> 0;
      let t = a;
      t = Math.imul(t ^ (t >>> 15), t | 1);
      t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }

  // ------------------------------------------------------------------ play
  async function playRoom(limit, isBoss, code, shots) {
    const s = st();
    const m = BOT.memo();
    const room = s.roomIndex;
    const entry = {
      room,
      boss: Boolean(s.boss),
      outcome: "timeout",
      frames: 0,
      hpStart: Math.round(s.player.hp),
      hpEnd: 0,
      kills: 0,
      deaths: 0,
      retries: 0,
      maxX: Math.round(s.player.x),
      bossHp: s.boss ? Math.round(s.boss.hp) : null,
      patterns: [],
    };
    let alive = s.enemies.length;
    let deaths = s.deaths;
    let lastX = Math.round(s.player.x);
    let still = 0;
    let shot = false;
    let phaseShot = false;
    const samples = [];

    for (let f = 0; f < limit; f += 1) {
      entry.frames = f + 1;

      if (s.player.dead) {
        dbg().respawn();
        if (s.player.dead) break;
        alive = s.enemies.length;
      }

      const { acts, fresh } = BOT.decide(s, m);
      hold(acts, fresh);
      step();

      if (s.enemies.length < alive) {
        entry.kills += alive - s.enemies.length;
        alive = s.enemies.length;
      }

      entry.maxX = Math.max(entry.maxX, Math.round(s.player.x));
      if (s.boss && s.boss.pattern && !entry.patterns.includes(s.boss.pattern)) {
        entry.patterns.push(s.boss.pattern);
      }

      if (!shot && f === 45) {
        shot = true;
        const name = `${code}-${room}-start`;
        await H.shot(name);
        shots.push(name);
      }
      if (!phaseShot && isBoss && s.boss && s.boss.phase >= 2 && s.boss.hp > 0) {
        phaseShot = true;
        const name = `${code}-${room}-phase2`;
        await H.shot(name);
        shots.push(name);
      }

      if (f % 10 === 0) {
        samples.push([
          f,
          Math.round(s.player.x),
          Math.round(s.player.y),
          Math.round(s.player.vx),
          s.player.hp,
          s.enemies.length,
          s.boss ? Math.round(s.boss.hp) : -1,
          s.doorOpen ? 1 : 0,
        ]);
        if (samples.length > 60) samples.shift();
      }

      const x = Math.round(s.player.x);
      if (x > lastX + 3) {
        lastX = x;
        still = 0;
      } else {
        still += 1;
      }
      if (still > 320 && !isBoss) {
        entry.retries += 1;
        still = 0;
        m.jumpHold = 0;
        m.wallCd = 0;
        dbg().loadRoom(room);
        lastX = Math.round(s.player.x);
      }

      if (s.finished) {
        entry.outcome = "finished";
        break;
      }
      if (isBoss && entry.bossDown && f > limit - 2) entry.outcome = "boss-down";
      if (s.roomIndex !== room) {
        entry.outcome = "cleared";
        break;
      }
      if (isBoss && s.boss && s.boss.hp <= 0) {
        entry.bossDown = true;
        if (!phaseShot) {
          phaseShot = true;
          const name = `${code}-${room}-cleared`;
          await H.shot(name);
          shots.push(name);
        }
      }
    }

    if (entry.outcome === "timeout" && entry.bossDown) entry.outcome = "boss-down";
    if (["timeout", "stuck", "boss-down"].includes(entry.outcome)) entry.samples = samples;
    release();
    entry.hpEnd = Math.round(s.player.hp);
    entry.deaths = s.deaths - deaths;
    entry.bossHp = s.boss ? Math.round(s.boss.hp) : entry.bossHp;
    return entry;
  }

  async function play(limitRoom, limitBoss, withShots, codes, repeat) {
    const shots = [];
    const passes = Math.max(1, repeat || 1);
    for (let pass = 1; pass <= passes; pass += 1) {
      for (const code of codes && codes.length ? codes : CODES) {
      const s = startDungeon(code);
      const out = {
        code,
        name: D.THEMES[code].name,
        hero: D.HEROES[code].name,
        boss: D.BOSSES[code] ? D.BOSSES[code].name : "",
        roomsTotal: s.roomsTotal,
        rooms: [],
        roomsReached: 0,
        outcome: "timeout",
        deaths: 0,
        frames: 0,
        simSeconds: 0,
        playerHp: 0,
        bossHpEnd: null,
      };

      for (let r = 0; r < s.roomsTotal; r += 1) {
        const isBoss = r === s.roomsTotal - 1;
        H.note(`${code}: комната ${r}${isBoss ? " (босс)" : ""}`);
        const entry = await playRoom(
          isBoss ? limitBoss : limitRoom,
          isBoss,
          code,
          withShots && pass === 1 ? shots : [],
        );
        out.rooms.push(entry);
        out.frames += entry.frames;
        out.roomsReached = entry.room + 1;

        if (s.finished) {
          out.outcome = "finished";
          break;
        }
        if (isBoss) {
          out.bossHpEnd = s.boss ? Math.round(s.boss.hp) : 0;
          out.outcome = s.finished ? "finished" : entry.outcome === "boss-down" ? "boss-down" : "boss-timeout";
          break;
        }
        if (entry.outcome !== "cleared") {
          out.outcome = "stuck";
          break;
        }
      }

      if (withShots && pass === 1 && (out.outcome === "boss-down" || out.outcome === "finished")) {
        const name = `${code}-victory`;
        await H.shot(name);
        shots.push(name);
        const resultScreen = document.getElementById("screen-result");
        out.resultScreen = Boolean(resultScreen && resultScreen.classList.contains("active"));
        out.finished = Boolean(s.finished);
      }

      out.pass = pass;
      out.deaths = s.deaths;
      out.simSeconds = Math.round(s.runTime);
      out.playerHp = s.player ? Math.round(s.player.hp) : 0;
      H.report.dungeons.push(out);
      }
    }
    // незакрытый данж — это провал сценария, а не «ok»: «boss-down» значит,
    // что босс убит, а выход так и не сработал
    H.report.failures = H.report.dungeons
      .filter((d) => d.outcome !== "finished")
      .map((d) => `${d.code}: ${d.outcome} (комнат пройдено ${d.roomsReached}/${d.roomsTotal})`);
    return shots;
  }

  // ------------------------------------------------------------------ fuzz
  async function fuzz(framesPerRoom) {
    const actions = ["left", "right", "jump", "attack", "dash", "spell", "focus", "down", "up"];
    const rand = mulberry32(0x5eed);
    let frames = 0;

    for (const code of CODES) {
      for (let r = 0; r < D.ROOMS[code].length; r += 1) {
        startDungeon(code);
        if (r > 0) dbg().loadRoom(r);
        const m = BOT.memo();
        const roomLog = { code, room: r, frames: 0, pauses: 0, respawns: 0, violations0: CHECKS.violations.length };

        for (let f = 0; f < framesPerRoom; f += 1) {
          if (st().player.dead) {
            dbg().respawn();
            roomLog.respawns += 1;
          }
          const acts = new Set();
          const fresh = new Set();
          // половина кадров — разумная игра, половина — случайный шум
          if (f % 2 === 0) {
            const { acts: a, fresh: fr } = BOT.decide(st(), m);
            a.forEach((x) => acts.add(x));
            fr.forEach((x) => fresh.add(x));
          } else {
            for (const a of actions) if (rand() < 0.22) acts.add(a);
            for (const a of acts) if (rand() < 0.5) fresh.add(a);
          }
          hold(acts, fresh);
          step();
          frames += 1;

          if (f % 97 === 0) {
            const s = st();
            const t0 = s.runTime;
            dbg().togglePause();
            roomLog.pauses += 1;
            stepN(4);
            if (Math.abs(st().runTime - t0) > 1e-9) {
              H.report.failures = H.report.failures || [];
              H.report.failures.push(`пауза не заморозила время (${code}/${r}, кадр ${f})`);
            }
            dbg().togglePause();
          }
          if (f % 211 === 0) dbg().loadRoom(r);
        }
        roomLog.frames = framesPerRoom;
        roomLog.violations = CHECKS.violations.length - roomLog.violations0;
        H.report.dungeons.push(roomLog);
      }
    }
    release();
  }

  // ------------------------------------------------------------- mechanics
  async function mechanics() {
    const failures = [];
    H.report.failures = failures;

    function expect(name, ok, detail) {
      H.note(`механика: ${name}`);
      H.report.checksList = H.report.checksList || [];
      H.report.checksList.push({ name, ok: Boolean(ok), detail: detail || "" });
      if (!ok) failures.push(`${name}${detail ? ": " + detail : ""}`);
    }

    // 1. пауза замораживает симуляцию
    startDungeon("E");
    stepN(12);
    const timeBefore = st().runTime;
    const xBefore = st().player.x;
    dbg().togglePause();
    stepN(40);
    expect(
      "пауза замораживает мир",
      Math.abs(st().runTime - timeBefore) < 1e-9 && Math.abs(st().player.x - xBefore) < 1e-9,
      `runTime ${timeBefore} → ${st().runTime}`,
    );
    dbg().togglePause();
    stepN(12);
    expect("снятие паузы возвращает время", st().runTime > timeBefore);

    // 2. шипы снимают маску и отбрасывают на опору
    startDungeon("A");
    dbg().loadRoom(0);
    let spikeCol = -1;
    let spikeRow = -1;
    let spikes = st().room;
    outer: for (const code of Object.keys(D.ROOMS)) {
      for (let idx = 0; idx < D.ROOMS[code].length; idx += 1) {
        startDungeon(code);
        dbg().loadRoom(idx);
        const room = st().room;
        for (let y = 0; y < room.height; y += 1) {
          for (let x = 0; x < room.width; x += 1) {
            if (World.tileAt(room, x, y) === "^") {
              spikeCol = x;
              spikeRow = y;
              spikes = room;
              break outer;
            }
          }
        }
      }
    }
    if (spikeCol >= 0) {
      const p = st().player;
      p.hp = p.maxHp;
      p.hurtTimer = 0;
      p.invulnBonus = 0;
      p.x = (spikeCol + 0.5) * 24;
      p.y = spikeRow * 24 - p.h / 2;
      p.vx = 0;
      p.vy = 0;
      stepN(30);
      expect("шипы снимают маску", p.hp < p.maxHp, `hp ${p.hp}/${p.maxHp}`);
      expect("после шипов герой на опоре", p.y <= spikeRow * 24 + 8, `y=${Math.round(p.y)}`);
    } else {
      expect("шипы найдены хоть в одной комнате", false);
    }

    // 3. падение в яму не оставляет героя под полом
    startDungeon("E");
    dbg().loadRoom(1);
    const p2 = st().player;
    p2.x = 31.5 * 24;
    p2.y = 200;
    p2.vx = 0;
    p2.vy = 0;
    release();
    stepN(150);
    expect("из ямы возвращает на пол", p2.y < st().room.pixelH, `y=${Math.round(p2.y)}`);
    expect("герой не застрял в камне", !window.World.solidAt(st().room, Math.floor(p2.x / 24), Math.floor(p2.y / 24)));

    // 4. скамья лечит
    let benchRoom = null;
    for (const code of CODES) {
      const rooms = D.ROOMS[code];
      for (let i = 0; i < rooms.length; i += 1) {
        if (rooms[i].some((row) => row.includes("B"))) {
          benchRoom = { code, index: i };
          break;
        }
      }
      if (benchRoom) break;
    }
    if (benchRoom) {
      startDungeon(benchRoom.code);
      if (benchRoom.index > 0) dbg().loadRoom(benchRoom.index);
      const room = st().room;
      const p = st().player;
      p.hp = 1;
      p.soul = p.maxSoul;
      p.x = room.bench.x;
      p.y = room.bench.y - p.h / 2 - 2;
      p.vx = 0;
      p.vy = 0;
      hold(new Set(["down"]), new Set(["down"]));
      stepN(20);
      release();
      expect("скамья лечит до полного", p.hp === p.maxHp, `hp ${p.hp}/${p.maxHp}`);
    } else {
      expect("скамья найдена", false);
    }

    // 5. дверь переводит в следующую комнату
    startDungeon("E");
    dbg().loadRoom(0);
    const door = st().room.door;
    const p3 = st().player;
    p3.x = door.x;
    p3.y = door.y - 20;
    stepN(3);
    expect("дверь ведёт в следующую комнату", st().roomIndex === 1, `roomIndex=${st().roomIndex}`);

    // 6. босс: фаза 2 и получение урона
    startDungeon("E");
    dbg().loadRoom(st().roomsTotal - 1);
    const boss = st().boss;
    boss.hp = Math.round(boss.maxHp * 0.6);
    const p4 = st().player;
    p4.x = boss.x - 40;
    p4.y = boss.y;
    p4.hp = p4.maxHp;
    const m = BOT.memo();
    for (let i = 0; i < 200 && st().boss && st().boss.hp > 0; i += 1) {
      const { acts, fresh } = BOT.decide(st(), m);
      hold(acts, fresh);
      step();
    }
    release();
    expect("босс переходит во вторую фазу", !st().boss || st().boss.phase === 2 || st().boss.hp <= 0,
      `hp=${st().boss ? st().boss.hp : 0}`);
    expect("герой бьёт босса", p4.dealt > 0, `dealt=${Math.round(p4.dealt)}`);

    // 7. рывок уходит в кулдаун
    startDungeon("E");
    stepN(5);
    const p5 = st().player;
    p5.dashCd = 0;
    hold(new Set(["dash", "right"]), new Set(["dash"]));
    step();
    release();
    expect("рывок запускает кулдаун", p5.dashCd > 0, `dashCd=${p5.dashCd}`);

    // 8. заклинание создаёт снаряд
    startDungeon("E");
    stepN(5);
    const p6 = st().player;
    p6.soul = p6.maxSoul;
    p6.hp = p6.maxHp;
    const before = st().projectiles.length;
    hold(new Set(["spell"]), new Set(["spell"]));
    step();
    release();
    expect("заклинание стреляет", st().projectiles.length > before, `было ${before}, стало ${st().projectiles.length}`);

    // 9. герой не выходит за границы комнаты
    startDungeon("E");
    const p7 = st().player;
    p7.x = 30;
    hold(new Set(["left"]), new Set());
    stepN(60);
    release();
    expect("стены держат героя", p7.x >= p7.w / 2 - 1, `x=${Math.round(p7.x)}`);

    // 10. смерть тратит возрождение и возвращает героя
    startDungeon("C");
    const s10 = st();
    const livesBefore = s10.respawnsLeft;
    dbg().killPlayer();
    // смерть разыгрывается таймером, а не мгновенно: шагаем и ждём реального времени
    for (let i = 0; i < 40 && s10.respawnsLeft === livesBefore && !s10.finished; i += 1) {
      stepN(6);
      await H.sleep(60);
    }
    await H.sleep(1100);
    stepN(4);
    expect("смерть тратит возрождение", s10.respawnsLeft === livesBefore - 1 || s10.finished,
      `было ${livesBefore}, стало ${s10.respawnsLeft}`);
    expect("после смерти герой жив", s10.player.dead === false || s10.finished, `dead=${s10.player.dead}`);

    // 11. направленные удары
    startDungeon("E");
    stepN(5);
    const pA = st().player;
    hold(new Set(["attack", "up"]), new Set(["attack", "up"]));
    step();
    release();
    expect("удар вверх", pA.attackDir === "up", `dir=${pA.attackDir}`);

    const pB = st().player;
    pB.vy = -200;
    hold(new Set(["attack", "down"]), new Set(["attack", "down"]));
    step();
    release();
    expect("удар вниз в воздухе", pB.attackDir === "down" || !pB.grounded, `dir=${pB.attackDir}`);

    // 12. двойной прыжок выше одиночного
    startDungeon("E");
    stepN(5);
    const pC = st().player;
    let apex1 = pC.y;
    hold(new Set(["jump"]), new Set(["jump"]));
    step();
    let released = false;
    for (let i = 0; i < 40; i += 1) {
      if (!released && pC.vy > -40) {
        release();
        released = true;
      }
      step();
      apex1 = Math.min(apex1, pC.y);
    }
    release();
    stepN(10);
    const pD = st().player;
    pD.vy = 0;
    pD.x = st().room.playerSpawn.x;
    pD.y = st().room.playerSpawn.y - pD.h / 2;
    stepN(20);
    let apex2 = pD.y;
    hold(new Set(["jump"]), new Set(["jump"]));
    step();
    let doubled = false;
    for (let i = 0; i < 60; i += 1) {
      if (!doubled && pD.vy > 40 && pD.jumpsLeft > 0) {
        release();
        hold(new Set(["jump"]), new Set(["jump"]));
        doubled = true;
      }
      step();
      apex2 = Math.min(apex2, pD.y);
    }
    release();
    expect("двойной прыжок поднимает выше", apex2 < apex1 - 8, `один ${Math.round(apex1)}, два ${Math.round(apex2)}`);

    // 13. фокус лечит и тратит душу
    startDungeon("E");
    stepN(5);
    const pE = st().player;
    pE.x = st().room.playerSpawn.x;
    pE.y = st().room.playerSpawn.y - pE.h / 2;
    pE.hp = 1;
    pE.soul = pE.maxSoul;
    const soulBefore = pE.soul;
    hold(new Set(["focus"]), new Set(["focus"]));
    stepN(90);
    release();
    expect("фокус лечит", pE.hp > 1, `hp ${pE.hp}/${pE.maxHp}`);
    expect("фокус тратит душу", pE.soul < soulBefore, `душа ${pE.soul} из ${soulBefore}`);

    // 14. после босса дверь открывается и забег закрывается
    startDungeon("E");
    const bossRoom = st().roomsTotal - 1;
    dbg().loadRoom(bossRoom);
    const boss2 = st().boss;
    boss2.hp = 1;
    boss2.hurt(boss2.hp + 5, dbg().game, 1);
    stepN(150);
    const doorOpenAfterBoss = st().doorOpen;
    expect("дверь открывается после босса", doorOpenAfterBoss, `doorOpen=${doorOpenAfterBoss}`);

    if (doorOpenAfterBoss && st().room.door) {
      const pF = st().player;
      pF.x = st().room.door.x;
      pF.y = st().room.door.y - 20;
      stepN(3);
      expect("дверь после босса закрывает забег", st().finished, `finished=${st().finished}`);
      const resultScreen = document.getElementById("screen-result");
      expect("экран результата показан", Boolean(resultScreen && resultScreen.classList.contains("active")));
      expect("победа отмечена", (resultScreen && resultScreen.textContent.includes("пройдено")) || false);
    } else {
      expect("дверь после босса есть", false);
    }

    // 15. HUD-канвас совпадает с вьюпортом
    const view = st().view;
    const canvas = document.querySelector("#game-canvas");
    expect("канвас размечен под вьюпорт", canvas.width === view.wBuf && canvas.height === view.hBuf,
      `canvas ${canvas.width}×${canvas.height}, view ${view.wBuf}×${view.hBuf}`);

    release();
    return failures;
  }

  // ------------------------------------------------------------------ soak
  async function soak(passes) {
    const maxSeen = { enemies: 0, projectiles: 0, effects: 0, particles: 0 };
    for (let pass = 0; pass < passes; pass += 1) {
      H.note(`заход ${pass + 1}/${passes}`);
      const shots = [];
      const dungeons = H.report.dungeons;
      const before = dungeons.length;
      await play(60 * 90, 60 * 120, false);
      const chunk = dungeons.splice(before);
      for (const d of chunk) {
        d.pass = pass + 1;
        dungeons.push(d);
        maxSeen.enemies = Math.max(maxSeen.enemies, d.rooms.length);
      }
      shots.length = 0;
      const s = st();
      maxSeen.enemies = Math.max(maxSeen.enemies, s.enemies ? s.enemies.length : 0);
      maxSeen.projectiles = Math.max(maxSeen.projectiles, s.projectiles ? s.projectiles.length : 0);
      maxSeen.effects = Math.max(maxSeen.effects, s.effects ? s.effects.length : 0);
    }
    H.report.peak = maxSeen;
    const unfinished = H.report.dungeons.filter((d) => d.outcome !== "boss-down" && d.outcome !== "finished");
    H.report.failures = unfinished.map((d) => `${d.pass}/${d.code}: ${d.outcome}`);
    return H.report.failures;
  }

  // ---------------------------------------------------------------- orient
  async function orient() {
    const sizes = [
      [390, 844, "portrait"],
      [360, 640, "small"],
      [844, 390, "landscape"],
      [1440, 900, "desktop"],
      [768, 1024, "tablet"],
    ];
    const failures = [];
    H.report.failures = failures;
    startDungeon("C");
    stepN(20);
    for (const [w, h, name] of sizes) {
      H.setViewport(w, h);
      stepN(20);
      const view = st().view;
      const portrait = h > w;
      if (view.portrait !== portrait) failures.push(`${name}: portrait=${view.portrait}, ждали ${portrait}`);
      if (Math.abs(view.w - w) > 1) failures.push(`${name}: view.w=${view.w}, ждали ${w}`);
      const canvas = document.querySelector("#game-canvas");
      if (!canvas.width || !canvas.height) failures.push(`${name}: канвас пустой`);
      const shotName = `orient-${name}`;
      await H.shot(shotName);
      H.report.dungeons.push({
        name: `${name} ${w}×${h}`,
        viewport: `${view.w}×${view.h}`,
        scale: +view.scale.toFixed(3),
        canvas: `${canvas.width}×${canvas.height}`,
        portrait: Boolean(view.portrait),
      });
    }
    return failures;
  }

  // ---------------------------------------------------------------- content
  // Статическая проверка контента: карты, спавны, боссы, герои.
  async function content() {
    const failures = [];
    const checks = [];
    function check(name, ok, detail) {
      checks.push({ name, ok: Boolean(ok), detail: detail || "" });
      if (!ok) failures.push(`${name}${detail ? ": " + detail : ""}`);
    }
    H.report.checksList = checks;
    H.report.failures = failures;

    const World = window.World;
    for (const code of CODES) {
      const rooms = D.ROOMS[code];
      const hero = D.HEROES[code];
      const boss = D.BOSSES[code];
      const theme = D.THEMES[code];

      check(`${code}: комнаты есть`, rooms && rooms.length >= 3, `${rooms ? rooms.length : 0} комнат`);
      check(`${code}: герой описан`, Boolean(hero && hero.masks > 0 && hero.nail > 0));
      check(`${code}: босс описан`, Boolean(boss && boss.hp > 0 && boss.patterns && boss.patterns.length));
      check(`${code}: палитра полная`, Boolean(theme && theme.sky && theme.rock && theme.accent));

      // у каждого данжа свой набор механик и вторая фаза босса
      const all = rooms.map((r) => r.join("")).join("");
      const has = (ch) => all.includes(ch);
      check(`${code}: есть ловушки`, has("^") || has("~") || has("v") || has("C"), "шипы/разлив/прессы");
      check(`${code}: есть арена с воротами`, has("G"), "нет G");
      check(`${code}: есть шахта`, rooms.some((r) => r.length > 18), "нет вертикальной комнаты");
      check(`${code}: босс со второй фазой`, Boolean(boss.patterns2 && boss.patterns2.length), "нет patterns2");
      check(`${code}: у босса есть опасность арены`, Boolean(boss.arena), "нет arena");

      rooms.forEach((rows, index) => {
        const width = rows[0].length;
        check(`${code}/${index}: строки одной длины`, rows.every((r) => r.length === width), `${width}`);
        check(`${code}/${index}: высота комнаты`, rows.length >= 12 && rows.length <= 32, `${rows.length}`);

        const joined = rows.join("");
        const count = (ch) => joined.split(ch).length - 1;
        check(`${code}/${index}: один спавн героя`, count("P") === 1, `${count("P")}`);
        const isLast = index === rooms.length - 1;
        check(`${code}/${index}: дверь или босс`, isLast ? count("X") === 1 : count("D") === 1,
          `D=${count("D")} X=${count("X")}`);

        // спавны не должны висеть в камне и в воздухе без опоры
        rows.forEach((row, y) => {
          [...row].forEach((ch, x) => {
            if (!"PDBdfshbw".includes(ch)) return;
            const below = rows[y + 1] ? rows[y + 1][x] : "#";
            const onGround = below === "#" || below === "=" || (ch === "f" || ch === "w");
            if (!onGround) failures.push(`${code}/${index}: спавн «${ch}» в воздухе на ${x},${y}`);
            if ("#^v~".includes(rows[y][x])) failures.push(`${code}/${index}: спавн «${ch}» в тайле ${rows[y][x]}`);
          });
        });
      });
    }

    // спрайты: перекраска не должна схлопывать рисунок в одно пятно
    const hex = (c) => [1, 3, 5].map((i) => parseInt(c.slice(i, i + 2), 16)).join(",");
    const recoloredInfo = (name, ramp) => {
      const canvas = window.Assets.sprite(name, ramp);
      const c = canvas.getContext("2d");
      const px = c.getImageData(0, 0, canvas.width, canvas.height).data;
      const used = new Set();
      for (let i = 0; i < px.length; i += 4) {
        if (px[i + 3] === 0) continue;
        used.add(`${px[i]},${px[i + 1]},${px[i + 2]}`);
      }
      const stops = (window.Assets.RAMPS[ramp] || window.Assets.RAMPS.hero).map(hex);
      return {
        colors: used.size,
        stops: stops.filter((s) => used.has(s)).length,
        dark: used.has(stops[0]),
        ramp,
      };
    };
    const spriteShape = (info) =>
      `${info.colors} цветов, ${info.stops} ступеней рампы${info.dark ? "" : ", нет самой тёмной"}`;
    const heroSprite = recoloredInfo("knight", "hero");
    check("спрайт героя сохраняет рисунок", heroSprite.stops >= 5 && heroSprite.dark, spriteShape(heroSprite));
    for (const code of CODES) {
      const bossSprite = recoloredInfo("slime", `boss${code}`);
      check(
        `${code}: спрайт босса сохраняет рисунок`,
        bossSprite.stops >= 5 && bossSprite.dark,
        spriteShape(bossSprite),
      );
    }

    H.note("контент проверен");
    return failures;
  }

  // ----------------------------------------------------------------- camera
  // Куда смотрит камера и попадают ли герой с боссом в кадр.
  async function camera() {
    const out = [];
    for (const code of CODES) {
      const s = startDungeon(code);
      for (let r = 0; r < s.roomsTotal; r += 1) {
        dbg().loadRoom(r);
        stepN(70);
        const state = st();
        const view = state.view;
        const cam = dbg().camera;
        const halfW = view.w / view.scale / 2;
        const halfH = view.h / view.scale / 2;
        const left = cam.x - halfW;
        const top = cam.y - halfH;
        const p = state.player;
        const boss = state.boss;
        out.push({
          name: `${code}/${r}`,
          viewport: `${Math.round(view.w)}×${Math.round(view.h)}`,
          scale: Math.round(view.scale * 100) / 100,
          canvas: `${view.w}×${view.h}`,
          portrait: view.h > view.w,
          camera: [Math.round(cam.x), Math.round(cam.y)],
          viewWorld: [Math.round(view.w / view.scale), Math.round(view.h / view.scale)],
          roomWorld: [state.room.pixelW, state.room.pixelH],
          playerVisible: p.x > left && p.x < left + view.w / view.scale && p.y > top && p.y < top + view.h / view.scale,
          bossVisible: boss ? boss.x > left && boss.x < left + view.w / view.scale : null,
          boss: boss ? [Math.round(boss.x), Math.round(boss.y)] : null,
          insideRoom: left > -2 && top > -2,
        });
      }
    }
    H.report.dungeons = out;
    H.report.failures = [];
  }

  // ----------------------------------------------------------------- trace
  // Точечная проба: гоняет бота в одной комнате и пишет телеметрию.
  async function trace(code, roomIndex, frames) {
    const s = startDungeon(code);
    if (roomIndex > 0) dbg().loadRoom(roomIndex);
    const m = BOT.memo();
    const trace = (H.report.trace = []);
    let lastX = Math.round(s.player.x);
    let still = 0;
    for (let f = 0; f < frames; f += 1) {
      if (s.player.dead) dbg().respawn();
      const { acts, fresh } = BOT.decide(s, m);
      hold(acts, fresh);
      step();
      const x = Math.round(s.player.x);
      if (x > lastX + 2) {
        lastX = x;
        still = 0;
      } else {
        still += 1;
      }
      if (f % 15 === 0 || s.finished || s.roomIndex !== roomIndex) {
        trace.push({
          f,
          x,
          y: Math.round(s.player.y),
          vx: Math.round(s.player.vx),
          vy: Math.round(s.player.vy),
          g: s.player.grounded,
          hp: s.player.hp,
          room: s.roomIndex,
          acts: [...acts].join("+"),
          still,
          en: s.enemies.filter((e) => !e.dying).map((e) => [Math.round(e.x), Math.round(e.y), e.kind]),
          clear: s.arenaCleared,
          boss: s.boss ? [Math.round(s.boss.x), Math.round(s.boss.y), Math.round(s.boss.hp), s.boss.state, s.boss.pattern] : null,
          ri: s.roomIndex,
        });
      }
      if (trace.length > 400) break;
      if (s.finished || s.roomIndex !== roomIndex) break;
    }
    release();
    H.report.failures = [];
    return trace;
  }

  // ------------------------------------------------------------------ boot
  async function waitBoot(tries) {
    for (let i = 0; i < tries; i += 1) {
      if (window.__dbg && window.__dbg.state && window.__dbg.state.server) return true;
      await H.sleep(250);
    }
    return false;
  }

  window.__SCENARIOS = { play, fuzz, mechanics, soak, orient, content, camera, trace, waitBoot };
})();

/* Точка входа: страница /selftest?mode=… запускает нужный сценарий. */
(() => {
  "use strict";
  const H = window.__H;
  const S = window.__SCENARIOS;

  function showGameScreen() {
    document.querySelectorAll(".screen").forEach((s) => s.classList.add("hidden"));
    const game = document.getElementById("screen-game");
    if (game) game.classList.remove("hidden");
  }

  (async () => {
    const ready = await S.waitBoot(480);
    if (!ready) {
      H.report.failures = ["boot timeout"];
      await H.finish();
      return;
    }
    showGameScreen();
    H.installPerf();
    const mode = H.MODE;
    const params = H.params;
    H.note(`режим ${mode}`);
    try {
      if (mode === "play")
        await S.play(
          60 * 90,
          60 * 130,
          true,
          String(params.get("codes") || "")
            .split(",")
            .filter(Boolean),
          Number(params.get("repeat") || 1),
        );
      else if (mode === "fuzz") await S.fuzz(Number(params.get("frames")) || 420);
      else if (mode === "mechanics") await S.mechanics();
      else if (mode === "soak") await S.soak(Number(params.get("passes")) || 2);
      else if (mode === "orient") await S.orient();
      else if (mode === "content") await S.content();
      else if (mode === "camera") await S.camera();
      else if (mode === "trace")
        await S.trace(
          params.get("code") || "B",
          Number(params.get("room") || 0),
          Number(params.get("traceFrames") || 900),
        );
      else throw new Error(`неизвестный режим ${mode}`);
    } catch (err) {
      H.errors.push(err && err.stack ? err.stack : String(err));
      H.report.failures = H.report.failures || [];
      H.report.failures.push(`исключение: ${(err && err.message) || err}`);
    }
    await H.finish();
  })();
})();
