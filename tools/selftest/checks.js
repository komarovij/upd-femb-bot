/* checks.js — инварианты движка, которые проверяются каждый кадр прогона.
 *
 * Любое нарушение попадает в violations с кадром и контекстом; сценарии
 * затем валят прогон, если список непуст. Здесь только чтение состояния:
 * проверки не должны влиять на игру.
 */
(() => {
  "use strict";

  const MAX = {
    enemies: 48,
    projectiles: 256,
    effects: 128,
    particles: 3000,
    violations: 200,
    text: 220,
  };

  const violations = [];
  let frame = 0;

  const num = (v) => typeof v === "number" && Number.isFinite(v);

  function add(kind, message, ctx) {
    if (violations.length >= MAX.violations) return;
    violations.push({ frame, kind, message: String(message).slice(0, MAX.text), ctx: ctx || null });
  }

  function finite(where, obj, keys) {
    if (!obj) return;
    for (const k of keys) {
      if (obj[k] !== undefined && !num(obj[k])) {
        add("nan", `${where}.${k} = ${obj[k]}`);
      }
    }
  }

  function inRange(where, value, lo, hi) {
    if (!num(value)) {
      add("nan", `${where} = ${value}`);
      return;
    }
    if (value < lo - 0.001 || value > hi + 0.001) {
      add("range", `${where} = ${Math.round(value * 100) / 100}, ждали ${lo}..${hi}`);
    }
  }

  function bodyInside(where, body, room, pad) {
    const p = pad === undefined ? 2 : pad;
    if (body.x < -p || body.x > room.pixelW + p) add("bounds", `${where}.x = ${Math.round(body.x)} вне комнаты ${room.pixelW}`);
    if (body.y < -p || body.y > room.pixelH + 96) add("bounds", `${where}.y = ${Math.round(body.y)} вне комнаты ${room.pixelH}`);
  }

  function check(st) {
    frame += 1;
    if (!st || !st.running) return;

    const room = st.room;
    const p = st.player;
    if (!room || !p) {
      add("state", "комната или герой пропали во время забега");
      return;
    }

    // сам герой
    finite("player", p, ["x", "y", "vx", "vy", "hp", "maxHp", "soul", "maxSoul", "hurtTimer", "invulnBonus", "dashCd"]);
    inRange("player.hp", p.hp, 0, p.maxHp);
    inRange("player.soul", p.soul, 0, p.maxSoul);
    if (num(p.hp) && num(p.maxHp) && p.maxHp <= 0) add("range", "player.maxHp <= 0");
    // мёртвый герой падает вниз по анимации смерти — границы к нему не применяем
    if (!p.dead) {
      bodyInside("player", p, room, 4);
    }
    if (!p.dead && num(p.x) && num(p.y) && window.World.solidAt(room, Math.floor(p.x / 24), Math.floor(p.y / 24))) {
      add("stuck", `центр героя в камне: ${Math.round(p.x)},${Math.round(p.y)}`);
    }

    // камера и вьюпорт
    const cam = window.__dbg && window.__dbg.camera;
    if (cam) finite("camera", cam, ["x", "y"]);
    inRange("view.scale", st.view.scale, 0.2, 40);
    inRange("view.w", st.view.w, 120, 8000);
    inRange("view.h", st.view.h, 120, 8000);
    if (num(st.view.scale) && num(st.view.w) && num(st.view.h)) {
      const px = st.view.w / st.view.scale;
      if (px < 60) add("view", `слишком узкий мир: ${Math.round(px)} ед.`);
    }

    // враги
    if (!Array.isArray(st.enemies)) add("state", "state.enemies не массив");
    else {
      if (st.enemies.length > MAX.enemies) add("leak", `врагов ${st.enemies.length}`);
      for (const e of st.enemies) {
        finite("enemy", e, ["x", "y", "vx", "vy", "hp", "maxHp"]);
        if (num(e.hp) && num(e.maxHp)) inRange("enemy.hp", e.hp, 0, e.maxHp);
        if (num(e.x) && num(e.y)) bodyInside("enemy", e, room, 40);
      }
    }

    // босс
    if (st.boss) {
      const b = st.boss;
      finite("boss", b, ["x", "y", "vx", "vy", "hp", "maxHp"]);
      if (num(b.hp) && num(b.maxHp)) inRange("boss.hp", b.hp, 0, b.maxHp);
      if (num(b.x) && num(b.y)) bodyInside("boss", b, room, 60);
      if (b.pattern && typeof b.pattern !== "string") add("state", "boss.pattern не строка");
    }

    // снаряды и эффекты
    if (!Array.isArray(st.projectiles)) add("state", "state.projectiles не массив");
    else {
      if (st.projectiles.length > MAX.projectiles) add("leak", `снарядов ${st.projectiles.length}`);
      for (const pr of st.projectiles) {
        finite("projectile", pr, ["x", "y", "vx", "vy", "life", "damage"]);
        if (num(pr.life) && pr.life < 0) add("range", `projectile.life = ${pr.life}`);
      }
    }
    if (!Array.isArray(st.effects)) add("state", "state.effects не массив");
    else {
      if (st.effects.length > MAX.effects) add("leak", `эффектов ${st.effects.length}`);
      for (const fx of st.effects) {
        finite("effect", fx, ["x", "y", "life", "maxLife", "w", "h", "damage"]);
      }
    }

    // частицы
    const particles = window.Core && window.Core.particles ? window.Core.particles : null;
    const items = particles && particles.items;
    if (Array.isArray(items)) {
      if (items.length > MAX.particles) add("leak", `частиц ${items.length}`);
      for (let i = 0; i < Math.min(items.length, 50); i += 1) {
        finite("particle", items[i], ["x", "y", "vx", "vy", "life"]);
      }
    }

    // комната
    if (!Array.isArray(room.grid) || room.grid.length !== room.height) add("room", "grid не совпадает с height");
    else if (room.grid.some((row) => row.length !== room.width)) add("room", "строка карты короче width");

    // согласованность флагов
    if (st.finished && st.running) add("state", "finished, но running = true");
    if (num(st.respawnsLeft) && st.respawnsLeft < 0) add("state", "respawnsLeft < 0");
    if (st.doorOpen && !room.door) add("state", "doorOpen без двери в комнате");
    if (!st.doorOpen && room.door && st.roomIndex < st.roomsTotal - 1 && !st.boss && st.arenaCleared && room.gate) {
      add("state", "дверь закрыта в обычной комнате");
    }
    if (st.arenaCleared && room.gate && room.gate.active) {
      add("state", "ворота закрыты, хотя арена зачищена");
    }
    if (!st.arenaCleared && st.enemies.length === 0) {
      add("state", "арена не зачищена, но врагов нет");
    }

    // механизмы комнаты
    for (const c of room.crushers || []) {
      finite("crusher", c, ["x", "y", "w", "h", "topY", "bottomY"]);
      if (num(c.y) && num(c.topY) && num(c.bottomY) && (c.y < c.topY - 2 || c.y > c.bottomY)) {
        add("range", `пресс уехал: y = ${Math.round(c.y)} при ${c.topY}..${c.bottomY}`);
      }
    }
    for (const mv of room.movers || []) {
      finite("mover", mv, ["x", "y", "w", "h"]);
      if (num(mv.x) && (mv.x < -40 || mv.x > room.pixelW + 40)) add("range", `лифт уехал по x: ${Math.round(mv.x)}`);
    }
  }

  window.__CHECKS = {
    check,
    get violations() {
      return violations;
    },
    reset() {
      violations.length = 0;
      frame = 0;
    },
    summary() {
      const byKind = {};
      for (const v of violations) byKind[v.kind] = (byKind[v.kind] || 0) + 1;
      return { total: violations.length, byKind, first: violations.slice(0, 12) };
    },
  };
})();
