/* bot.js — политика игры для автотеста: проходит комнату, бьёт босса, лечится.
 *
 * Решения принимаются по геометрии комнаты (World) и состоянию героя, без
 * случайности: прогон детерминированный, расхождения означают изменение игры.
 */
(() => {
  "use strict";

  const T = 24;

  const norm = (v) => (Number.isFinite(v) ? v : 0);

  function memo() {
    return { attackCd: 0, spellCd: 0, dashCd: 0, jumpHold: 0, jumpAir: 0, wallCd: 0, dodgeCd: 0, heal: 0 };
  }

  function solid(room, tx, ty) {
    return window.World.solidAt(room, tx, ty);
  }

  function hazard(room, tx, ty) {
    return window.World.hazardAt(room, tx, ty);
  }

  // ближайший «живой» враг или босс
  function targetOf(st) {
    if (st.boss && st.boss.hp > 0 && !st.boss.dying) return st.boss;
    const p = st.player;
    let best = null;
    let bestD = Infinity;
    for (const e of st.enemies) {
      if (e.dying || e.dead) continue;
      const d = Math.abs(e.x - p.x) + Math.abs(e.y - p.y) * 0.6;
      if (d < bestD) {
        bestD = d;
        best = e;
      }
    }
    return best;
  }

  function incomingShot(st, p) {
    for (const pr of st.projectiles) {
      if (!pr.hostile) continue;
      const dx = p.x - pr.x;
      if (Math.abs(dx) > 130) continue;
      const towardMe = Math.sign(pr.vx || 0) === Math.sign(dx || 1) || Math.abs(pr.vx || 0) < 20;
      if (!towardMe) continue;
      if (Math.abs(p.y - pr.y) > 80) continue;
      return pr;
    }
    return null;
  }

  function decide(st, m, opts) {
    const p = st.player;
    const room = st.room;
    const hero = st.hero;
    const dir = opts && opts.dir ? opts.dir : 1;
    const acts = new Set([dir > 0 ? "right" : "left"]);
    const fresh = new Set();

    m.attackCd -= 1;
    m.spellCd -= 1;
    m.dashCd -= 1;
    m.wallCd -= 1;
    m.dodgeCd -= 1;
    m.heal -= 1;
    m.jumpAir -= 1;

    const speed = norm(hero.speed) || 168;
    const jumpV = norm(hero.jump) || 322;
    const gravity = 1560;
    const airTime = (2 * jumpV) / gravity;
    const reach = speed * airTime;
    const dashReach = (norm(hero.dashSpeed) || 330) * 0.18;

    const feetRow = Math.floor((p.y + p.h / 2 + 2) / T);
    const bodyRow = Math.floor(p.y / T);
    const aheadCol = Math.floor((p.x + dir * (p.w / 2 + 4)) / T);
    const wallAhead = solid(room, aheadCol, bodyRow) || solid(room, aheadCol, bodyRow - 1);

    // ищем край пола и шипы впереди
    let gapDistance = Infinity;
    let spikeDistance = Infinity;
    for (let step = 1; step <= 5; step += 1) {
      const col = Math.floor((p.x + dir * (p.w / 2 + step * T)) / T);
      const hasFloor = solid(room, col, feetRow) || solid(room, col, feetRow + 1);
      const floorBelow = solid(room, col, feetRow + 2) || solid(room, col, feetRow + 3);
      if (!hasFloor && !floorBelow && gapDistance === Infinity) gapDistance = step * T;
      if (hazard(room, col, feetRow) || hazard(room, col, feetRow + 1)) {
        spikeDistance = Math.min(spikeDistance, step * T);
      }
    }

    const door = room.door;
    const atDoor = door && st.doorOpen && Math.abs(p.x - door.x) < 52;
    const target = targetOf(st);
    const targetDx = target ? target.x - p.x : 0;
    const targetDy = target ? target.y - p.y : 0;
    const inReach = Boolean(target) && Math.abs(targetDx) < 110 && Math.abs(targetDy) < 120;

    // держимся цели только пока босс жив: после смерти идём к двери направо
    if (st.boss && st.boss.hp > 0) {
      if (targetDx > 26) {
        acts.add("right");
        acts.delete("left");
      } else if (targetDx < -26) {
        acts.add("left");
        acts.delete("right");
      }
    }

    // уклонение от снарядов и телеграфов босса
    const shot = incomingShot(st, p);
    const bossState = st.boss ? st.boss.state : null;
    const bossThreat =
      st.boss &&
      st.boss.hp > 0 &&
      Math.abs(targetDx) < 110 &&
      (bossState === "telegraph" ||
        (bossState === "action" && (st.boss.pattern === "charge" || st.boss.pattern === "dash")));
    if ((shot || bossThreat) && m.dodgeCd <= 0) {
      m.dodgeCd = 26;
      if (p.grounded) m.jumpHold = 12;
      if (shot) {
        const away = shot.vx > 0 ? -1 : 1;
        acts.delete(away > 0 ? "left" : "right");
        acts.add(away > 0 ? "right" : "left");
        if (p.dashCd <= 0) {
          acts.add("dash");
          fresh.add("dash");
        }
      }
    }

    // шипы под героем в прыжке уже не в feetRow — сканируем все ряды тела,
    // иначе бот прыгает через них, но не дожимает рывок в воздухе
    let hazardAhead = Infinity;
    for (let step = 1; step <= 4; step += 1) {
      const col = Math.floor((p.x + dir * (p.w / 2 + step * T)) / T);
      for (let r = bodyRow; r <= feetRow + 4; r += 1) {
        if (hazard(room, col, r)) {
          hazardAhead = Math.min(hazardAhead, step * T);
          break;
        }
      }
    }

    // ближний край опасности: прыгаем максимально поздно, чтобы дотянуть
    const edgeAhead = Math.min(gapDistance, spikeDistance, hazardAhead);

    // прыжки: стена, край пола, шипы
    if (p.grounded) {
      if (wallAhead || (edgeAhead <= 30 && edgeAhead < reach)) {
        if (m.jumpHold <= 0) m.jumpHold = 16;
      }
    } else if (wallAhead && p.vy > -40 && m.wallCd <= 0) {
      // карабкаемся по стене ямы
      m.wallCd = 8;
      m.jumpHold = 10;
    }

    if (m.jumpHold > 0) {
      acts.add("jump");
      if (m.jumpHold === 16 || m.jumpHold === 10) fresh.add("jump");
      m.jumpHold -= 1;
    }

    // двойной прыжок и рывок в воздухе, если впереди ещё опасность
    if (!p.grounded && p.vy > 60 && edgeAhead < reach + dashReach) {
      if (p.jumpsLeft > 0 && m.jumpHold <= 0 && m.jumpAir <= 0) {
        m.jumpHold = 8;
        m.jumpAir = 40;
        acts.add("jump");
        fresh.add("jump");
      } else if (p.dashCd <= 0 && m.dashCd <= 0) {
        m.dashCd = 26;
        acts.add("dash");
        fresh.add("dash");
      }
    }

    // атака
    if (inReach) {
      if (m.attackCd <= 0) {
        acts.add("attack");
        fresh.add("attack");
        m.attackCd = 9;
      }
      if (targetDy < -46 && Math.abs(targetDx) < 60) acts.add("up");
      else if (targetDy > 46 && !p.grounded) acts.add("down");
    } else if (m.attackCd <= 0) {
      acts.add("attack");
      fresh.add("attack");
      m.attackCd = 22;
    }

    // заклинание
    const spellCost = norm(hero.spellCost) || 33;
    if (target && inReach && p.soul >= spellCost && m.spellCd <= 0) {
      acts.add("spell");
      fresh.add("spell");
      m.spellCd = 90;
    }

    // лечение в паузе боя
    const noThreat = !target || Math.abs(targetDx) > 170;
    if (noThreat && p.grounded && p.hp <= p.maxHp * 0.6 && p.soul >= spellCost && m.heal <= 0) {
      acts.delete("right");
      acts.delete("left");
      acts.add("focus");
      fresh.add("focus");
      m.heal = 70;
    }

    // у двери не прыгаем, иначе герой карабкается по стене мимо выхода
    if (atDoor) {
      m.jumpHold = 0;
      acts.delete("jump");
      acts.delete("right");
      acts.delete("left");
      if (Math.abs(p.x - door.x) > 4) acts.add(p.x < door.x ? "right" : "left");
    }

    return { acts, fresh };
  }

  window.__BOT = { decide, memo, targetOf };
})();
