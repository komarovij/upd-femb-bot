/* bot.js — автотест: проходит каждый данж от первой комнаты до босса.
 *
 * Страница /selftest поднимает этот скрипт после boot(). Бот играет через
 * window.__dbg: ставит виртуальные кнопки, прокручивает кадры синхронно
 * (requestAnimationFrame в headless не докручивается) и складывает отчёт.
 * Итог уходит POST-ом на /result, скриншоты — на /shot.
 */
(() => {
  "use strict";

  const CODES = ["E", "D", "C", "B", "A"];
  const FRAMES_PER_ROOM = 60 * 75;
  const FRAMES_PER_BOSS = 60 * 110;

  const TAG = new URLSearchParams(location.search).get("tag") || "portrait";
  const report = {
    startedAt: new Date().toISOString(),
    viewport: `${window.innerWidth}×${window.innerHeight}`,
    tag: TAG,
    dungeons: [],
    errors: [],
  };

  window.addEventListener("error", (e) => report.errors.push(String(e.message || e)));
  window.addEventListener("unhandledrejection", (e) => {
    const r = e.reason;
    report.errors.push("promise: " + (r && r.stack ? r.stack : String(r)));
  });

  const dbg = () => window.__dbg;
  const log = () => document.getElementById("selftest-log");

  function note(text) {
    const n = log();
    if (n) n.textContent = text;
  }

  // virtualJust живёт один кадр и чистится в input.endStep(): нажатие
  // добавляем ровно в тот кадр, когда бот этого хочет
  function hold(actions, fresh) {
    const input = dbg().input;
    input.virtual = new Set(actions);
    for (const a of fresh) input.virtualJust.add(a);
  }

  function nearestEnemy(st, p) {
    let best = null;
    let dist = Infinity;
    for (const e of st.enemies) {
      if (e.dead || e.dying) continue;
      const d = Math.abs(e.x - p.x) + Math.abs(e.y - p.y) * 0.5;
      if (d < dist) {
        dist = d;
        best = e;
      }
    }
    return best;
  }

  function decide(st, m) {
    const p = st.player;
    const room = st.room;
    const T = window.Core.TILE;
    const W = window.World;
    const acts = new Set(["right"]);
    const fresh = new Set();

    const feetRow = Math.floor((p.y + p.h / 2 + 2) / T);
    const bodyRow = Math.floor(p.y / T);
    const aheadCol = Math.floor((p.x + 12) / T);
    const farCol = Math.floor((p.x + 30) / T);
    const pitCol = Math.floor(p.x / T);

    const wall = W.solidAt(room, aheadCol, bodyRow) || W.solidAt(room, aheadCol, bodyRow - 1);
    const floorAhead = W.solidAt(room, farCol, feetRow) || W.solidAt(room, farCol + 1, feetRow);
    const spikeAhead = W.hazardAt(room, farCol, feetRow) || W.hazardAt(room, farCol + 1, feetRow);
    const floorHere = W.solidAt(room, pitCol, feetRow + 1) || W.solidAt(room, pitCol, feetRow + 2);
    const gapAhead =
      !W.solidAt(room, farCol, feetRow) &&
      !W.solidAt(room, farCol + 1, feetRow) &&
      !W.solidAt(room, farCol + 2, feetRow);
    const inPit = !p.grounded && !floorHere;

    // в комнате босса идём за целью, иначе бот упирается в правую стену
    if (st.boss && st.boss.hp > 0) {
      if (st.boss.x > p.x + 10) acts.add("right");
      else if (st.boss.x < p.x - 10) {
        acts.delete("right");
        acts.add("left");
      }
    }

    const door = room.door;
    const atDoor = door && st.doorOpen !== false && Math.abs(p.x - door.x) < 46;

    const blocked = p.grounded && Math.abs(p.vx) < 26;
    m.blocked = blocked ? m.blocked + 1 : 0;

    if (atDoor) {
      // у двери не прыгаем, иначе герой карабкается по стене мимо выхода
      acts.delete("right");
      if (p.x < door.x - 2) acts.add("right");
      m.jumpHold = 0;
    } else if (p.grounded && (wall || spikeAhead || !floorAhead || gapAhead)) m.jumpHold = 18;
    if (m.blocked > 10 && p.grounded) m.jumpHold = 18;
    if (inPit && p.wallSliding) m.jumpHold = 18;

    if (m.jumpHold > 0) {
      acts.add("jump");
      if (m.jumpHold === 18 || (inPit && p.wallSliding)) fresh.add("jump");
      m.jumpHold -= 1;
    }

    // прыжок короткий: яму перелетаем рывком в воздухе
    m.dashCd -= 1;
    const airDash = !p.grounded && p.vy > 20 && (gapAhead || inPit) && m.dashCd <= 0 && p.dashCd <= 0;
    if (airDash) {
      acts.add("dash");
      fresh.add("dash");
      m.dashCd = 30;
    }

    const target = st.boss && st.boss.hp > 0 ? st.boss : nearestEnemy(st, p);
    const near = target && Math.abs(target.x - p.x) < 110 && Math.abs(target.y - p.y) < 120;
    if (target && target.y < p.y - 60 && Math.abs(target.x - p.x) < 70) acts.add("up");

    m.attackCd -= 1;
    if (near || m.attackCd <= 0) {
      acts.add("attack");
      fresh.add("attack");
      m.attackCd = near ? 10 : 20;
    }

    if (target && Math.abs(target.x - p.x) < 60 && m.dashCd <= 0 && p.dashCd <= 0) {
      acts.add("dash");
      fresh.add("dash");
      m.dashCd = 45;
    }

    m.spellCd -= 1;
    if (target && near && p.soul >= 33 && m.spellCd <= 0) {
      acts.add("spell");
      fresh.add("spell");
      m.spellCd = 120;
    }

    if (!target && p.soul >= 33 && p.hp < p.maxHp * 0.55 && p.grounded) {
      acts.delete("right");
      acts.add("focus");
      fresh.add("focus");
    }

    return { acts, fresh };
  }

  function snapshot(name) {
    const canvas = document.querySelector("#game-canvas");
    if (!canvas) return;
    try {
      dbg().draw();
      fetch("/shot?tag=" + encodeURIComponent(TAG) + "&name=" + encodeURIComponent(name), {
        method: "POST",
        body: canvas.toDataURL("image/png"),
      });
    } catch (err) {
      report.errors.push("shot " + name + ": " + err);
    }
  }

  function playRoom(limit, isBoss, code) {
    const st = dbg().state;
    const memo = { blocked: 0, jumpHold: 0, attackCd: 0, dashCd: 0, spellCd: 0 };
    const room = st.roomIndex;
    const entry = {
      room,
      boss: !!st.boss,
      hpStart: Math.round(st.player.hp),
      hpEnd: Math.round(st.player.hp),
      kills: 0,
      deaths: 0,
      frames: 0,
      outcome: "timeout",
      maxX: Math.round(st.player.x),
      trace: [],
    };
    let alive = st.enemies.length;
    const deaths0 = st.deaths;
    let shot = false;
    let lastX = st.player.x;
    let still = 0;
    entry.retries = 0;

    for (let f = 0; f < limit; f += 1) {
      entry.frames = f + 1;

      if (st.player.dead) {
        dbg().respawn();
        if (st.player.dead) break;
        alive = st.enemies.length;
      }

      const { acts, fresh } = decide(st, memo);
      hold(acts, fresh);
      dbg().step(1);

      if (st.enemies.length < alive) {
        entry.kills += alive - st.enemies.length;
        alive = st.enemies.length;
      }

      if (!shot && f === 40 && code) {
        shot = true;
        snapshot("room-" + code + "-" + room);
      }

      entry.maxX = Math.max(entry.maxX, Math.round(st.player.x));
      if (f % 400 === 0) {
        entry.trace.push([f, Math.round(st.player.x), Math.round(st.player.y), Math.round(st.player.hp)]);
      }

      if (Math.round(st.player.x) > lastX + 3) {
        lastX = Math.round(st.player.x);
        still = 0;
      } else {
        still += 1;
      }
      if (still > 300 && !isBoss) {
        // бот упёрся: перезапускаем комнату, чтобы не тянуть таймаут
        entry.retries += 1;
        still = 0;
        memo.blocked = 0;
        memo.jumpHold = 0;
        dbg().loadRoom(room);
        lastX = Math.round(st.player.x);
      }

      if (st.finished) {
        entry.outcome = "finished";
        break;
      }
      if (st.roomIndex !== room) {
        entry.outcome = "cleared";
        break;
      }
      if (isBoss && st.boss && st.boss.hp <= 0) {
        entry.outcome = "boss-down";
        break;
      }
    }

    entry.hpEnd = Math.round(st.player.hp);
    entry.deaths = st.deaths - deaths0;
    entry.bossHp = st.boss ? Math.round(st.boss.hp) : null;
    return entry;
  }

  function startDungeon(code) {
    const st = dbg().state;
    const D = window.Dungeons;
    st.code = code;
    st.hero = D.HEROES[code];
    st.diff = D.DIFFICULTY[code];
    st.roomsTotal = D.ROOMS[code].length;
    dbg().startRun();
    dbg().loop.stop();
    return st;
  }

  function runDungeon(code) {
    const st = startDungeon(code);
    const out = {
      code,
      name: window.Dungeons.THEMES[code].name,
      boss: window.Dungeons.BOSSES[code] ? window.Dungeons.BOSSES[code].name : "",
      roomsTotal: st.roomsTotal,
      rooms: [],
      roomsReached: 0,
      bossHpEnd: null,
      deaths: 0,
      frames: 0,
      simSeconds: 0,
      outcome: "timeout",
    };

    for (let r = 0; r < st.roomsTotal; r += 1) {
      const isBoss = r === st.roomsTotal - 1;
      const entry = playRoom(isBoss ? FRAMES_PER_BOSS : FRAMES_PER_ROOM, isBoss, code);
      out.rooms.push(entry);
      out.frames += entry.frames;
      out.roomsReached = entry.room + 1;

      if (st.finished) {
        out.outcome = "finished";
        break;
      }
      if (isBoss) {
        out.bossHpEnd = st.boss ? Math.round(st.boss.hp) : 0;
        out.outcome = entry.outcome === "boss-down" ? "boss-down" : "boss-timeout";
        break;
      }
      if (entry.outcome !== "cleared") {
        out.outcome = "stuck";
        break;
      }
    }

    out.deaths = st.deaths;
    out.simSeconds = Math.round(st.runTime);
    out.playerHp = st.player ? Math.round(st.player.hp) : 0;
    return out;
  }

  function diag() {
    const mode = new URLSearchParams(location.search).get("diag");
    const roomNo = Math.max(0, parseInt(mode, 10) || 0);
    const D = window.Dungeons;
    const st = dbg().state;
    st.code = "E";
    st.hero = D.HEROES.E;
    st.diff = D.DIFFICULTY.E;
    st.roomsTotal = D.ROOMS.E.length;
    dbg().startRun();
    dbg().loop.stop();
    if (roomNo > 0 || mode === "pit" || mode === "stuck") dbg().loadRoom(roomNo > 0 ? roomNo : 1);

    if (mode === "walk") {
      const qp = new URLSearchParams(location.search);
      const c = qp.get("code") || "A";
      const rn = parseInt(qp.get("room") || "0", 10);
      st.code = c;
      st.hero = D.HEROES[c];
      st.diff = D.DIFFICULTY[c];
      st.roomsTotal = D.ROOMS[c].length;
      dbg().startRun();
      dbg().loop.stop();
      if (rn > 0) dbg().loadRoom(rn);
      const memoW = { blocked: 0, jumpHold: 0, attackCd: 0, dashCd: 0, spellCd: 0 };
      const rows = [];
      for (let i = 0; i < 900; i += 1) {
        const { acts, fresh } = decide(st, memoW);
        hold(acts, fresh);
        dbg().step(1);
        if (i % 30 === 0) {
          const p = st.player;
          rows.push([i, Math.round(p.x), Math.round(p.y), Math.round(p.hp), Math.round(p.vy), Array.from(acts).join("+")]);
        }
      }
      note(JSON.stringify(rows));
      return;
    }
    if (mode === "boss") {
      const c = new URLSearchParams(location.search).get("code") || "E";
      st.code = c;
      st.hero = D.HEROES[c];
      st.diff = D.DIFFICULTY[c];
      st.roomsTotal = D.ROOMS[c].length;
      dbg().startRun();
      dbg().loop.stop();
      dbg().loadRoom(st.roomsTotal - 1);
      const memoB = { blocked: 0, jumpHold: 0, attackCd: 0, dashCd: 0, spellCd: 0 };
      const rows = [];
      let failure = null;
      for (let i = 0; i < 3600; i += 1) {
        try {
        const { acts, fresh } = decide(st, memoB);
        hold(acts, fresh);
        dbg().step(1);
        if (i % 30 === 0) {
          const b = st.boss;
          rows.push({
            i,
            px: Math.round(st.player.x),
            py: Math.round(st.player.y),
            hp: Math.round(st.player.hp),
            bx: b ? Math.round(b.x) : null,
            by: b ? Math.round(b.y) : null,
            bhp: b ? Math.round(b.hp) : null,
            bmax: b ? b.maxHp : null,
            bstate: b ? b.state || b.pattern : null,
            dealt: Math.round(st.player.dealt),
          });
        }
        if (!st.boss || st.boss.hp <= 0) break;
        } catch (err) {
          failure = String(err && err.stack ? err.stack : err);
          break;
        }
      }
      note(JSON.stringify({ rows, failure, alive: !!st.boss, door: !!st.doorOpen, finished: !!st.finished, dealt: Math.round(st.player.dealt), bossName: st.boss ? st.boss.name : null }));
      return;
    }
    if (mode === "seq") {
      const rows = [];
      for (const c of ["E", "D"]) {
        st.code = c;
        st.hero = D.HEROES[c];
        st.diff = D.DIFFICULTY[c];
        st.roomsTotal = D.ROOMS[c].length;
        dbg().startRun();
        dbg().loop.stop();
        const memoS = { blocked: 0, jumpHold: 0, attackCd: 0, dashCd: 0, spellCd: 0 };
        for (let i = 0; i < 200; i += 1) {
          const { acts, fresh } = decide(st, memoS);
          hold(acts, fresh);
          dbg().step(1);
          const p = st.player;
          if (i % 50 === 0) {
            rows.push({
              c,
              i,
              x: Math.round(p.x),
              y: Math.round(p.y),
              hp: Math.round(p.hp),
              room: st.roomIndex,
              running: !!st.running,
              finished: !!st.finished,
              dead: !!p.dead,
              enemies: st.enemies.length,
            });
          }
        }
      }
      note(JSON.stringify(rows));
      return;
    }
    if (/^[A-E]$/.test(mode)) {
      const c = mode;
      st.code = c;
      st.hero = D.HEROES[c];
      st.diff = D.DIFFICULTY[c];
      st.roomsTotal = D.ROOMS[c].length;
      dbg().startRun();
      dbg().loop.stop();
      const memoL = { blocked: 0, jumpHold: 0, attackCd: 0, dashCd: 0, spellCd: 0 };
      const rows = [];
      for (let i = 0; i < 240; i += 1) {
        const { acts, fresh } = decide(st, memoL);
        hold(acts, fresh);
        dbg().step(1);
        const p = st.player;
        if (i % 40 === 0) {
          rows.push({
            i,
            x: Math.round(p.x),
            y: Math.round(p.y),
            vx: Math.round(p.vx),
            hp: Math.round(p.hp),
            room: st.roomIndex,
            running: !!st.running,
            hero: st.hero && st.hero.name,
          });
        }
      }
      note(JSON.stringify(rows));
      return;
    }

    if (mode === "stuck") {
      const pl = st.player;
      pl.x = 785;
      pl.y = 300;
      pl.vx = 0;
      pl.vy = 0;
      const rows = [];
      for (let i = 0; i < 120; i += 1) {
        hold(new Set(["right", "attack"]), new Set(i % 18 === 0 ? ["attack"] : []));
        dbg().step(1);
        if (i % 12 === 0) {
          const row = {
            i,
            x: Math.round(pl.x),
            y: Math.round(pl.y),
            vy: Math.round(pl.vy),
            g: !!pl.grounded,
            wall: !!pl.wallSliding,
            safe: [Math.round(pl.lastSafe.x), Math.round(pl.lastSafe.y)],
            hp: Math.round(pl.hp),
          };
          rows.push(row);
        }
      }
      note(JSON.stringify(rows));
      return;
    }

    if (mode === "pit") {
      const p = st.player;
      p.x = 768;
      p.y = 236;
      p.vx = 0;
      p.vy = 0;
      const rows = [];
      for (let i = 0; i < 180; i += 1) {
        hold(new Set(), new Set());
        dbg().step(1);
        if (i % 15 === 0) {
          rows.push({
            i,
            x: Math.round(p.x),
            y: Math.round(p.y),
            vy: Math.round(p.vy),
            g: !!p.grounded,
            hp: Math.round(p.hp),
            solidBelow: window.World.solidAt(st.room, Math.floor(p.x / 24), Math.floor((p.y + 16) / 24)),
          });
        }
      }
      note(JSON.stringify(rows));
      return;
    }

    const memo = { blocked: 0, jumpHold: 0, attackCd: 0, dashCd: 0, spellCd: 0 };
    const samples = [];
    for (let i = 0; i < 900; i += 1) {
      const { acts, fresh } = decide(st, memo);
      hold(acts, fresh);
      dbg().step(1);
      const p = st.player;
      if (i % 60 === 0) {
        samples.push({
          i,
          x: Math.round(p.x),
          y: Math.round(p.y),
          vy: Math.round(p.vy),
          hp: Math.round(p.hp),
          room: st.roomIndex,
          enemies: st.enemies.length,
          acts: Array.from(acts).join("+"),
        });
      }
    }
    note(JSON.stringify(samples));
  }

  function waitForBoot(tries) {
    if (window.__dbg && window.__dbg.state && window.__dbg.state.server) {
      if (new URLSearchParams(location.search).get("diag")) {
        diag();
        return;
      }
      try {
        document.querySelectorAll(".screen").forEach((s) => s.classList.add("hidden"));
        const game = document.getElementById("screen-game");
        if (game) game.classList.remove("hidden");
        for (const code of CODES) {
          note("данж " + code);
          report.dungeons.push(runDungeon(code));
        }
        report.finishedAt = new Date().toISOString();
      } catch (err) {
        report.errors.push("fatal: " + (err && err.stack ? err.stack : err));
      }
      fetch("/result", { method: "POST", body: JSON.stringify(report) });
      note("готово, ошибок: " + report.errors.length);
      return;
    }
    if (tries <= 0) {
      report.errors.push("boot timeout");
      fetch("/result", { method: "POST", body: JSON.stringify(report) });
      return;
    }
    setTimeout(() => waitForBoot(tries - 1), 250);
  }

  waitForBoot(240);
})();
