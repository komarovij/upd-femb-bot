/* entities.js — герой, враги, боссы, снаряды. Механики: гвоздь, душа, рывок. */
(() => {
  "use strict";

  const T = Core.TILE;
  const GRAVITY = 1560;
  const MAX_FALL = 900;

  // ---------------------------------------------------------------- гвоздь
  class Slash {
    constructor(player) {
      this.life = 0.12;
      this.dir = player.attackDir;
      this.hits = new Set();
      const w = player.w;
      const h = player.h;
      if (this.dir === "up") {
        this.x = player.x + player.facing * 3;
        this.y = player.y - h / 2 - 20;
        this.w = 30;
        this.h = 38;
      } else if (this.dir === "down") {
        this.x = player.x + player.facing * 3;
        this.y = player.y + h / 2 + 18;
        this.w = 30;
        this.h = 38;
      } else {
        this.x = player.x + player.facing * 24;
        this.y = player.y - 4;
        this.w = 40;
        this.h = 30;
      }
    }

    overlaps(body) {
      return Math.abs(body.x - this.x) < (this.w + body.w) / 2
        && Math.abs(body.y - this.y) < (this.h + body.h) / 2;
    }
  }

  // ---------------------------------------------------------------- игрок
  class Player {
    constructor(hero, spawn) {
      this.hero = hero;
      this.x = spawn.x;
      this.y = spawn.y - 16;
      this.w = 14;
      this.h = 30;
      this.vx = 0;
      this.vy = 0;
      this.facing = 1;
      this.grounded = false;
      this.coyote = 0;
      this.jumpBuffer = 0;
      this.jumpsLeft = hero.doubleJump ? 2 : 1;
      this.dashTimer = 0;
      this.dashCd = 0;
      this.dashDirY = 0;
      this.dashing = false;
      this.attackTimer = 0;
      this.attackDuration = 0.17;
      this.attackDir = "side";
      this.attackRecover = 0;
      this.slash = null;
      this.hp = hero.masks;
      this.maxHp = hero.masks;
      this.soul = 0;
      this.maxSoul = 99;
      this.hurtTimer = 0;
      this.hurtFlash = 0;
      this.focusing = false;
      this.focusTimer = 0;
      this.focusNeed = 0.82;
      this.focusHealed = false;
      this.wallSliding = false;
      this.controlLock = 0;
      this.dead = false;
      this.deathTimer = 0;
      this.dealt = 0;
      this.taken = 0;
      this.lastSafe = { x: spawn.x, y: spawn.y - 16 };
      this.safeClock = 0;
      this.dropThrough = false;
      this.dropTimer = 0;
      this.invulnBonus = 0;
    }

    get alive() {
      return !this.dead;
    }

    attacksEnabled() {
      return !this.dead && !this.focusing && this.attackTimer <= 0;
    }

    startAttack(input) {
      const aim = input.aimY();
      this.attackDir = aim < 0 ? "up" : aim > 0 && !this.grounded ? "down" : "side";
      this.attackTimer = this.attackDuration;
      this.attackRecover = 0.1;
      this.slash = new Slash(this);
      Sfx.nailSwing();
      if (this.attackDir !== "side") this.facing = this.facing || 1;
    }

    damage(amount, sourceX, game) {
      if (this.dead) return false;
      if (this.hurtTimer > 0 || this.invulnBonus > 0) return false;

      this.hp -= amount;
      this.taken += amount;
      this.hurtTimer = 1.28;
      this.hurtFlash = 0.35;
      this.focusing = false;
      this.focusTimer = 0;
      this.focusHealed = false;
      const dir = this.x < sourceX ? -1 : 1;
      this.vx = dir * 230;
      this.vy = -190;
      this.dashing = false;
      this.dashTimer = 0;
      Sfx.hurt();
      game.freeze(0.11);
      game.camera.kick(7);
      game.shakeFlash = 0.4;
      game.particles.burst(this.x, this.y, 14, {
        color: "#ff6b7a",
        angle: dir > 0 ? -1.4 : -1.7,
        spread: 1.2,
        speedMin: 60,
        speedMax: 240,
        lifeMax: 0.5,
      });
      if (this.hp <= 0) {
        this.hp = 0;
        this.die(game);
      }
      return true;
    }

    die(game) {
      this.dead = true;
      this.deathTimer = 1.0;
      this.vx = 0;
      this.vy = -160;
      this.focusing = false;
      Sfx.death();
      game.freeze(0.18);
      game.camera.kick(9);
      game.particles.burst(this.x, this.y, 34, {
        color: this.hero.trail,
        speedMin: 40,
        speedMax: 260,
        lifeMax: 1.1,
        kind: "soul",
        gravity: -40,
      });
    }

    healOne() {
      if (this.hp < this.maxHp) {
        this.hp += 1;
        return true;
      }
      return false;
    }

    update(dt, input, room, game) {
      this.hurtTimer = Math.max(0, this.hurtTimer - dt);
      this.hurtFlash = Math.max(0, this.hurtFlash - dt);
      this.attackRecover = Math.max(0, this.attackRecover - dt);
      this.dashCd = Math.max(0, this.dashCd - dt);
      this.dropTimer = Math.max(0, this.dropTimer - dt);
      this.dropThrough = this.dropTimer > 0;

      if (this.dead) {
        this.deathTimer = Math.max(0, this.deathTimer - dt);
        this.vy += GRAVITY * 0.6 * dt;
        this.y += this.vy * dt;
        return;
      }

      if (this.slash) {
        this.slash.life -= dt;
        if (this.slash.life <= 0) this.slash = null;
      }

      if (this.attackTimer > 0) {
        this.attackTimer = Math.max(0, this.attackTimer - dt);
        if (this.attackTimer === 0) this.attackRecover = 0.08;
      }

      const move = input.moveX();
      const wantJump = input.pressed("jump") || this.jumpBuffer > 0;

      // фокус — лечение
      const canFocus = this.grounded && this.soul >= this.hero.spellCost && !this.dashing;
      if (input.down("focus") && canFocus) {
        if (!this.focusing) {
          this.focusing = true;
          this.focusTimer = 0;
          this.focusHealed = false;
        }
      } else if (this.focusing && (!input.down("focus") || !this.grounded)) {
        this.focusing = false;
        this.focusTimer = 0;
      }

      if (this.focusing) {
        this.vx = Core.approach(this.vx, 0, 2000 * dt);
        this.focusTimer += dt;
        if (!this.focusHealed && this.focusTimer >= this.focusNeed) {
          this.soul = Math.max(0, this.soul - this.hero.spellCost);
          this.healOne();
          this.focusHealed = true;
          this.focusTimer = 0;
          Sfx.heal();
          game.particles.burst(this.x, this.y - 6, 16, {
            color: this.hero.trail,
            speedMin: 20,
            speedMax: 90,
            gravity: -120,
            kind: "soul",
            lifeMax: 0.7,
          });
          if (this.soul < this.hero.spellCost || this.hp >= this.maxHp) {
            this.focusing = false;
          }
        }
        game.moveBody(this, this.vx * dt, 0);
        this.applyGravity(dt, room, game);
        return;
      }

      // рывок
      if (input.pressed("dash") && this.dashCd <= 0 && !this.focusing) {
        this.dashing = true;
        this.dashTimer = 0.18;
        this.dashCd = this.hero.dashCooldown;
        this.vy = 0;
        Sfx.dash();
        game.particles.burst(this.x, this.y, 10, {
          color: this.hero.trail,
          angle: this.facing > 0 ? Math.PI : 0,
          spread: 0.7,
          speedMin: 40,
          speedMax: 160,
          gravity: 0,
          lifeMax: 0.35,
        });
      }

      if (this.dashing) {
        this.dashTimer -= dt;
        const speed = this.hero.dashSpeed;
        game.moveBody(this, this.facing * speed * dt, 0);
        if (Math.random() < 0.6) {
          game.particles.spawn({
            x: this.x - this.facing * 6,
            y: this.y + Core.rand(-10, 10),
            vx: -this.facing * 40,
            vy: Core.rand(-20, 20),
            life: 0.3,
            size: 2.2,
            color: this.hero.trail,
            kind: "soul",
            drag: 0.9,
          });
        }
        if (this.dashTimer <= 0) {
          this.dashing = false;
          this.vx = this.facing * this.hero.speed * 0.6;
        }
        return;
      }

      // атака
      if (input.pressed("attack") && this.attacksEnabled()) this.startAttack(input);

      // заклинание
      if (input.pressed("spell") && this.soul >= this.hero.spellCost && !this.focusing) {
        this.soul -= this.hero.spellCost;
        Sfx.spell();
        game.spawnPlayerSpell(
          this.x + this.facing * 12,
          this.y - 4,
          this.facing,
        );
        game.freeze(0.05);
      }

      // горизонталь
      const accel = this.grounded ? 1500 : 1050;
      const friction = this.grounded ? 1900 : 500;
      if (Math.abs(move) > 0.05) {
        this.vx = Core.approach(this.vx, move * this.hero.speed, accel * dt);
        if (Math.abs(move) > 0.3) this.facing = Math.sign(move);
      } else {
        this.vx = Core.approach(this.vx, 0, friction * dt);
      }

      if (this.controlLock > 0) this.controlLock -= dt;

      // прыжок
      if (input.pressed("jump")) this.jumpBuffer = 0.12;
      else this.jumpBuffer = Math.max(0, this.jumpBuffer - dt);

      if (this.grounded) {
        this.coyote = 0.1;
        this.jumpsLeft = this.hero.doubleJump ? 2 : 1;
      } else {
        this.coyote = Math.max(0, this.coyote - dt);
      }

      if (wantJump) {
        if (this.wallSliding && this.controlLock <= 0) {
          this.vy = -this.hero.jump * 0.94;
          this.vx = -this.facing * 235;
          this.facing = -this.facing;
          this.controlLock = 0.16;
          this.jumpsLeft = 1;
          this.jumpBuffer = 0;
          Sfx.jump();
          game.particles.burst(this.x - Math.sign(this.vx) * 6, this.y, 8, {
            color: this.hero.trail,
            speedMin: 30,
            speedMax: 110,
            gravity: 120,
            lifeMax: 0.35,
          });
        } else if (this.coyote > 0) {
          this.vy = -this.hero.jump;
          this.coyote = 0;
          this.jumpBuffer = 0;
          this.grounded = false;
          this.jumpsLeft = this.hero.doubleJump ? 1 : 0;
          Sfx.jump();
        } else if (this.jumpsLeft > 0) {
          this.vy = -this.hero.jump * 0.92;
          this.jumpsLeft -= 1;
          this.jumpBuffer = 0;
          Sfx.jump();
          game.particles.burst(this.x, this.y + 10, 10, {
            color: this.hero.trail,
            angle: Math.PI / 2,
            spread: 1.1,
            speedMin: 30,
            speedMax: 110,
            gravity: 180,
            lifeMax: 0.35,
            kind: "ring",
          });
        }
      }

      if (!input.down("jump") && this.vy < -110) this.vy *= 0.62;

      // падение вниз сквозь платформу
      if (input.down("down") && input.pressed("jump")) {
        this.dropTimer = 0.2;
      }

      if (this.vy > 0 && !this.grounded) {
        this.vy = Math.min(MAX_FALL, this.vy + GRAVITY * dt);
      } else if (!this.grounded) {
        this.vy = Math.min(MAX_FALL, this.vy + GRAVITY * dt);
      }

      // движение и коллизии
      const wasGrounded = this.grounded;
      const hitX = game.moveBody(this, this.vx * dt, 0);
      if (hitX.left || hitX.right) {
        this.wallSliding = !this.grounded && this.vy > 40 && this.facing === (hitX.right ? 1 : -1);
        if (this.wallSliding) {
          this.vy = Math.min(this.vy, 110);
        }
      } else {
        this.wallSliding = false;
      }

      const hitY = game.moveBody(this, 0, this.vy * dt);
      if (hitY.down) {
        if (!wasGrounded && this.vy > 260) {
          Sfx.land();
          game.particles.burst(this.x, this.y + this.h / 2, 7, {
            color: "#cbd6e6",
            angle: -Math.PI / 2,
            spread: 1.2,
            speedMin: 20,
            speedMax: 90,
            gravity: 260,
            lifeMax: 0.3,
          });
          if (this.vy > 520) game.camera.kick(2.4);
        }
        this.vy = 0;
        this.grounded = true;
      } else if (hitY.up) {
        this.vy = 0;
        this.grounded = false;
      } else {
        this.grounded = false;
      }

      // шипы стоят в тайле пола, поэтому смотрим тайл под ногами: без этого
      // по шипам можно было спокойно ходить
      const feetY = this.y + this.h / 2 + 2;
      const feetHazard = World.hazardAt(room, Math.floor(this.x / World.TILE), Math.floor(feetY / World.TILE));

      if (this.grounded && !feetHazard) {
        this.safeClock += dt;
        if (this.safeClock > 0.18) {
          this.safeClock = 0;
          this.lastSafe = { x: this.x, y: this.y };
        }
      }

      // шипы и бездна под комнатой
      const inSpikes = feetHazard || World.rectHazard(room, this.x, this.y, this.w - 4, this.h - 6);
      const inVoid = this.y > room.pixelH + 24;
      if (inSpikes || inVoid) {
        // возвращаем на опору всегда: иначе раненый (неуязвимый) герой падает
        // сквозь пустоту, пока не кончится hurtTimer
        if (this.hurtTimer <= 0) this.damage(1, this.x + (this.facing > 0 ? -30 : 30), game);
        this.x = this.lastSafe.x;
        this.y = this.lastSafe.y;
        this.vx = 0;
        this.vy = 0;
      }

      // жёсткие границы комнаты: прыжок от стены раньше выбрасывал героя за потолок,
      // и он улетал вправо по пустоте мимо двери
      const minY = this.h / 2;
      if (this.y < minY) {
        this.y = minY;
        if (this.vy < 0) this.vy = 0;
      }
      const halfW = this.w / 2;
      if (this.x < halfW) this.x = halfW;
      else if (this.x > room.pixelW - halfW) this.x = room.pixelW - halfW;

      // центр тела оказался в камне (отбрасывание у края ямы, телепорт из шипов) — возвращаем
      // на опору, иначе гравитация гасится о тайлы и герой проседает сквозь пол
      const cx = Math.floor(this.x / World.TILE);
      const cy = Math.floor(this.y / World.TILE);
      if (World.solidAt(room, cx, cy)) {
        const safe = this.lastSafe;
        if (!World.solidAt(room, Math.floor(safe.x / World.TILE), Math.floor(safe.y / World.TILE))) {
          this.x = safe.x;
          this.y = safe.y;
        } else {
          this.x = room.playerSpawn.x;
          this.y = room.playerSpawn.y - this.h / 2;
        }
        this.vx = 0;
        this.vy = 0;
      }
    }

    applyGravity(dt, room, game) {
      this.vy = Math.min(MAX_FALL, this.vy + GRAVITY * dt);
    }
  }

  // ---------------------------------------------------------------- враги
  const ENEMY_DEFS = {
    d: { kind: "crawler", hp: 14, speed: 46, contact: 1, w: 20, h: 14, soul: 11, tint: "#8aa785" },
    f: { kind: "flyer", hp: 11, speed: 58, contact: 1, w: 18, h: 12, soul: 11, tint: "#a99fc4" },
    s: { kind: "spitter", hp: 16, speed: 0, contact: 1, w: 16, h: 18, soul: 11, tint: "#ab8a68" },
    h: { kind: "charger", hp: 30, speed: 44, contact: 1, w: 28, h: 20, soul: 16, tint: "#c86a4a" },
    b: { kind: "bomber", hp: 18, speed: 60, contact: 1, w: 20, h: 16, soul: 13, tint: "#c9a227" },
    w: { kind: "weaver", hp: 22, speed: 0, contact: 1, w: 18, h: 20, soul: 14, tint: "#9b8cff" },
  };

  class Enemy {
    constructor(kind, spawn, diff) {
      const def = Object.entries(ENEMY_DEFS).find(([, d]) => d.kind === kind)[1];
      this.kind = kind;
      this.x = spawn.x;
      this.y = spawn.y - def.h / 2;
      this.w = def.w;
      this.h = def.h;
      this.vx = 0;
      this.vy = 0;
      this.hp = Math.round(def.hp * diff.hp);
      this.maxHp = this.hp;
      this.speed = def.speed * diff.speed;
      this.contact = def.contact;
      this.soulReward = def.soul;
      this.facing = -1;
      this.timer = 0;
      this.flash = 0;
      this.dying = false;
      this.deathTimer = 0.45;
      this.grounded = false;
      this.charge = 0;
      this.chargeTime = 1.05;
      this.baseY = this.y;
      this.phase = Math.random() * Math.PI * 2;
      this.homeX = this.x;
      this.tint = def.tint;
      this.mode = "patrol";
      this.cool = 0.6 + Math.random() * 0.5;
      this.stun = 0;
      this.dashTimer = 0;
      this.hopT = 0.4;
      this.hops = 0;
    }

    hurt(dmg, game, dirX) {
      if (this.dying) return false;
      this.hp -= dmg;
      this.flash = 0.12;
      game.particles.burst(this.x, this.y, 7, {
        color: "#ffffff",
        angle: dirX > 0 ? 0 : Math.PI,
        spread: 0.9,
        speedMin: 40,
        speedMax: 150,
        lifeMax: 0.28,
      });
      if (this.hp <= 0) {
        this.hp = 0;
        this.dying = true;
        this.deathTimer = 0.4;
        game.particles.burst(this.x, this.y, 16, {
          color: game.hero.trail,
          speedMin: 30,
          speedMax: 170,
          lifeMax: 0.6,
          kind: "soul",
          gravity: -60,
        });
        return true;
      }
      return false;
    }

    update(dt, player, room, game) {
      this.flash = Math.max(0, this.flash - dt);
      if (this.dying) {
        this.deathTimer -= dt;
        this.y += 20 * dt;
        return;
      }
      this.timer += dt;

      if (this.kind === "crawler") {
        const chase = Math.abs(player.y - this.y) < 40 && Math.abs(player.x - this.x) < 190;
        if (chase) this.facing = player.x < this.x ? -1 : 1;
        this.vx = this.facing * this.speed;
        const hit = game.moveBody(this, this.vx * dt, 0);
        if (hit.left || hit.right) this.facing *= -1;
        // не падать с края
        const aheadX = this.x + this.facing * (this.w / 2 + 6);
        const footY = this.y + this.h / 2 + 4;
        if (this.grounded && !World.pointSolid(room, aheadX, footY)) {
          this.facing *= -1;
          this.vx = 0;
        }
        this.vy = Math.min(MAX_FALL, this.vy + GRAVITY * dt);
        const hitY = game.moveBody(this, 0, this.vy * dt);
        this.grounded = hitY.down;
        if (this.grounded) this.vy = 0;
      } else if (this.kind === "flyer") {
        const dx = player.x - this.x;
        const dy = player.y - 18 - this.y;
        const dist = Math.hypot(dx, dy) || 1;
        const speed = this.speed * (dist < 220 ? 1 : 0.55);
        this.vx = (dx / dist) * speed;
        this.vy = (dy / dist) * speed * 0.7 + Math.sin(this.timer * 2.4 + this.phase) * 26;
        this.facing = dx < 0 ? -1 : 1;
        game.moveBody(this, this.vx * dt, this.vy * dt);
      } else if (this.kind === "charger") {
        this.updateCharger(dt, player, game);
      } else if (this.kind === "bomber") {
        this.updateBomber(dt, player, game);
      } else if (this.kind === "weaver") {
        this.updateWeaver(dt, player, game);
      } else {
        this.facing = player.x < this.x ? -1 : 1;
        if (this.charge > 0) {
          this.charge -= dt;
          if (this.charge <= 0) {
            game.spawnEnemyShot(this.x, this.y - 4, this.facing, player);
            Sfx.spell();
          }
        } else if (Math.abs(player.x - this.x) < 330) {
          this.charge = this.chargeTime;
        }
        this.vy = Math.min(MAX_FALL, this.vy + GRAVITY * dt);
        const hitY = game.moveBody(this, 0, this.vy * dt);
        if (hitY.down) this.vy = 0;
      }

      // за пределы комнаты враг выходить не должен: летун может вытолкнуться из камня
      if (this.x < 8) this.x = 8;
      else if (this.x > room.pixelW - 8) this.x = room.pixelW - 8;

      // упал в яму — умирает, иначе летит вниз бесконечно и висит в списке врагов
      if (this.y > room.pixelH + 40) {
        this.hp = 0;
        this.dying = true;
        this.deathTimer = 0;
      }
    }

    updateCharger(dt, player, game) {
      this.vy = Math.min(MAX_FALL, this.vy + GRAVITY * dt);
      const hitY = game.moveBody(this, 0, this.vy * dt);
      this.grounded = hitY.down;
      if (hitY.down) this.vy = 0;
      this.cool = Math.max(0, this.cool - dt);
      this.stun = Math.max(0, this.stun - dt);

      if (this.mode === "dash") {
        const hit = game.moveBody(this, this.facing * this.speed * 3.6 * dt, 0);
        this.dashTimer -= dt;
        if (hit.left || hit.right) {
          this.mode = "stun";
          this.stun = 0.55;
          this.cool = 1.1;
          game.camera.kick(2.6);
          game.particles.burst(this.x + this.facing * this.w / 2, this.y, 12, {
            color: this.tint, speedMin: 40, speedMax: 150, lifeMax: 0.35,
          });
        } else if (this.dashTimer <= 0) {
          this.mode = "patrol";
          this.stun = 0.3;
          this.cool = 1.2;
        }
        return;
      }
      if (this.stun > 0) return;

      const dx = player.x - this.x;
      const sameLevel = Math.abs(player.y - this.y) < 46;
      if (this.mode === "wind") {
        this.windTimer -= dt;
        this.facing = dx < 0 ? -1 : 1;
        if (this.windTimer <= 0) {
          this.mode = "dash";
          this.dashTimer = 0.42;
          Sfx.nailSwing();
        }
        return;
      }
      if (this.cool <= 0 && sameLevel && Math.abs(dx) < 230) {
        this.mode = "wind";
        this.windTimer = 0.42;
        this.facing = dx < 0 ? -1 : 1;
        return;
      }

      this.vx = this.facing * this.speed;
      const hit = game.moveBody(this, this.vx * dt, 0);
      if (hit.left || hit.right) this.facing *= -1;
      const aheadX = this.x + this.facing * (this.w / 2 + 6);
      if (this.grounded && !World.pointSolid(this.room || game.room, aheadX, this.y + this.h / 2 + 4)) {
        this.facing *= -1;
      }
    }

    updateBomber(dt, player, game) {
      this.vy = Math.min(MAX_FALL, this.vy + GRAVITY * dt);
      const hitY = game.moveBody(this, 0, this.vy * dt);
      this.grounded = hitY.down;
      if (hitY.down) this.vy = 0;
      const hitX = game.moveBody(this, this.vx * dt, 0);
      if (hitX.left || hitX.right) this.vx *= -0.4;
      this.vx *= 0.92;
      this.hopT -= dt;
      if (!this.grounded || this.hopT > 0) return;

      this.hops += 1;
      if (this.hops > 3) {
        this.explode(game);
        return;
      }
      this.vy = -430;
      this.vx = Math.sign(player.x - this.x || 1) * 120;
      this.facing = Math.sign(this.vx) || 1;
      this.hopT = 0.72;
      Sfx.jump();
    }

    explode(game) {
      this.hp = 0;
      this.dying = true;
      this.deathTimer = 0.05;
      game.camera.kick(4);
      Sfx.land();
      game.particles.burst(this.x, this.y, 22, {
        color: this.tint, speedMin: 60, speedMax: 240, lifeMax: 0.5, gravity: 120,
      });
      for (let i = 0; i < 5; i += 1) {
        const angle = -Math.PI / 2 + (i - 2) * 0.5;
        game.spawnShard(this.x, this.y, angle, this.tint);
      }
    }

    updateWeaver(dt, player, game) {
      this.y = this.baseY + Math.sin(this.timer * 1.6 + this.phase) * 5;
      this.facing = player.x < this.x ? -1 : 1;
      this.cool -= dt;
      const dx = Math.abs(player.x - this.x);
      if (this.cool <= 0 && dx < 320 && Math.abs(player.y - this.y) < 240) {
        this.cool = 2.1;
        game.spawnFan(this.x, this.y + 8, Math.PI / 2, 3, 0.32, this.tint);
        Sfx.spell();
      }
    }
  }

  // ---------------------------------------------------------------- босс
  class Boss {
    constructor(code, spawn, diff) {
      const cfg = Dungeons.BOSSES[code];
      this.code = code;
      this.cfg = cfg;
      this.name = cfg.name;
      this.x = spawn.x;
      this.y = spawn.y - cfg.height / 2;
      this.spawnX = this.x;
      this.spawnY = this.y;
      this.w = cfg.width;
      this.h = cfg.height;
      this.vx = 0;
      this.vy = 0;
      this.facing = -1;
      this.maxHp = Math.round(cfg.hp * diff.hp);
      this.hp = this.maxHp;
      this.phase = 1;
      this.state = "idle";
      this.stateTimer = 1.2;
      this.telegraph = 0;
      this.attackAnim = 0;
      this.flash = 0;
      this.dying = false;
      this.deathTimer = 1.5;
      this.grounded = false;
      this.patternIndex = 0;
      this.contact = diff.dmg > 1.2 ? 2 : 1;
      this.gravityDir = 1;
      this.cooldown = 0.8;
      this.tempo = cfg.tempo;
    }

    hurt(dmg, game, dirX) {
      if (this.dying) return false;
      this.hp -= dmg;
      this.flash = 0.1;
      game.particles.burst(this.x, this.y - 12, 6, {
        color: "#fff",
        angle: dirX > 0 ? 0 : Math.PI,
        spread: 1,
        speedMin: 50,
        speedMax: 160,
        lifeMax: 0.25,
      });
      if (this.phase === 1 && this.hp <= this.maxHp * 0.55) {
        this.phase = 2;
        this.state = "idle";
        this.stateTimer = 0.8;
        this.tempo *= 0.78;
        this.patternIndex = 0;
        game.flash(0.5);
        game.camera.kick(9);
        if (this.cfg.arena) game.startArenaHazard(this.cfg.arena);
        Sfx.bossRoar();
      }
      if (this.hp <= 0) {
        this.hp = 0;
        this.dying = true;
        this.deathTimer = 1.6;
        Sfx.death();
        game.freeze(0.2);
        game.camera.kick(10);
        return true;
      }
      return false;
    }

    _nextPattern() {
      const cfg = this.cfg;
      const list = this.phase >= 2 && cfg.patterns2 ? cfg.patterns2 : cfg.patterns;
      const name = list[this.patternIndex % list.length];
      this.patternIndex += 1;
      return name;
    }

    update(dt, player, room, game) {
      this.flash = Math.max(0, this.flash - dt);
      if (this.dying) {
        this.deathTimer -= dt;
        this.attackAnim = 0;
        if (Math.random() < 0.4) {
          game.particles.spawn({
            x: this.x + Core.rand(-20, 20),
            y: this.y + Core.rand(-50, 10),
            vy: -Core.rand(20, 70),
            life: 0.8,
            size: 2.4,
            color: this.cfg.tint,
            kind: "soul",
            drag: 0.96,
          });
        }
        return;
      }

      // упавший в яму босс уносил бой в бесконечность: возвращаем его на арену
      if (this.y > room.height * T + 80) {
        this.x = this.spawnX;
        this.y = this.spawnY;
        this.vx = 0;
        this.vy = 0;
        this.state = "idle";
        this.stateTimer = 0.6;
      }

      this.attackAnim = Math.max(0, this.attackAnim - dt * 2.2);
      this.contact = 1;
      const dirToPlayer = player.x < this.x ? -1 : 1;

      if (this.state === "idle") {
        this.facing = dirToPlayer;
        this.stateTimer -= dt;
        const walk = this.hp < this.maxHp ? this.cfg.width > 46 ? 42 : 54 : 30;
        if (Math.abs(player.x - this.x) > 40) {
          game.moveBody(this, this.facing * walk * dt * this.tempo, 0);
        }
        this.vy = Math.min(MAX_FALL, this.vy + GRAVITY * dt);
        const hitY = game.moveBody(this, 0, this.vy * dt);
        if (hitY.down) this.vy = 0;
        this.grounded = hitY.down;
        if (this.stateTimer <= 0) {
          this.pattern = this._nextPattern();
          this.state = "telegraph";
          this.telegraph = 0.42 / this.tempo;
          this.stateTimer = this.telegraph;
        }
        return;
      }

      if (this.state === "telegraph") {
        this.telegraph = this.stateTimer;
        this.facing = dirToPlayer;
        this.stateTimer -= dt;
        this.vy = Math.min(MAX_FALL, this.vy + GRAVITY * dt);
        const hitY = game.moveBody(this, 0, this.vy * dt);
        if (hitY.down) this.vy = 0;
        if (this.stateTimer <= 0) {
          this.executePattern(this.pattern, player, room, game);
        }
        return;
      }

      // state === "action"
      this.stateTimer -= dt;
      if (this.pattern === "charge" || this.pattern === "dash") {
        const speed = (this.pattern === "dash" ? 420 : 300) * this.tempo;
        game.moveBody(this, this.facing * speed * dt, 0);
        if (Math.random() < 0.5) {
          game.particles.spawn({
            x: this.x - this.facing * 10,
            y: this.y + 4,
            vx: -this.facing * 60,
            vy: Core.rand(-30, 10),
            life: 0.3,
            size: 2,
            color: this.cfg.tint,
          });
        }
        if (player.alive && Math.abs(player.x - this.x) < this.w / 2 + 12
          && Math.abs(player.y - this.y) < this.h / 2 + 10) {
          player.damage(this.contact, this.x, game);
        }
      } else if (this.pattern === "slam" || this.pattern === "hammer") {
        if (!this.grounded) {
          this.vy = Math.min(MAX_FALL, this.vy + GRAVITY * 1.6 * dt);
          const hitY = game.moveBody(this, 0, this.vy * dt);
          if (hitY.down) {
            this.grounded = true;
            this.vy = 0;
            game.camera.kick(8);
            game.freeze(0.07);
            Sfx.land();
            const dirs = this.pattern === "hammer" ? [-1, 1] : [this.facing];
            dirs.forEach((d) => game.spawnShockwave(this.x, this.y + this.h / 2, d, this.cfg.tint));
            game.particles.burst(this.x, this.y + this.h / 2, 18, {
              color: this.cfg.tint,
              angle: -Math.PI / 2,
              spread: 1.5,
              speedMin: 60,
              speedMax: 220,
              gravity: 400,
              lifeMax: 0.5,
            });
          }
        }
      }

      if (this.stateTimer <= 0) {
        this.state = "idle";
        this.stateTimer = 0.85 / this.tempo;
      }
    }

    executePattern(name, player, room, game) {
      this.attackAnim = 1;
      Sfx.nailSwing();
      if (name === "slam") {
        this.state = "action";
        this.stateTimer = 1.2;
        this.vy = -560;
        this.grounded = false;
        this.facing = player.x < this.x ? -1 : 1;
        // прыжок в сторону игрока
        const dx = Core.clamp(player.x - this.x, -160, 160);
        game.moveBody(this, dx * 0.25, 0);
      } else if (name === "charge" || name === "dash") {
        this.state = "action";
        this.stateTimer = 0.85;
        this.facing = player.x < this.x ? -1 : 1;
        if (name === "dash") this.facing = player.x < this.x ? -1 : 1;
      } else if (name === "hammer") {
        this.state = "action";
        this.stateTimer = 1.1;
        this.vy = -380;
        this.grounded = false;
      } else if (name === "seeds" || name === "fan") {
        this.state = "action";
        this.stateTimer = 0.9;
        const count = name === "fan" ? 5 : 3;
        for (let i = 0; i < count; i += 1) {
          const spread = name === "fan" ? (i - 2) * 0.28 : (i - 1) * 0.2;
          game.spawnBossShot(this.x, this.y - 20, this.facing, this.cfg.tint, spread);
        }
      } else if (name === "vines" || name === "crystals") {
        this.state = "action";
        this.stateTimer = 1.0;
        const px = player.x;
        for (let i = 0; i < 3; i += 1) {
          game.spawnGroundHazard(px + (i - 1) * 54, player.y + player.h / 2, this.cfg.tint);
        }
      } else if (name === "blink") {
        this.state = "action";
        this.stateTimer = 0.7;
        const targetX = Core.clamp(player.x + (player.facing > 0 ? -60 : 60), 40, room.pixelW - 40);
        game.particles.burst(this.x, this.y - 10, 16, {
          color: this.cfg.tint,
          speedMin: 40,
          speedMax: 170,
          lifeMax: 0.5,
          kind: "soul",
        });
        this.x = targetX;
        this.y = player.y - 10;
        game.particles.burst(this.x, this.y - 10, 16, {
          color: this.cfg.tint,
          speedMin: 40,
          speedMax: 170,
          lifeMax: 0.5,
          kind: "soul",
        });
      } else if (name === "ember") {
        this.state = "action";
        this.stateTimer = 1.2;
        for (let i = 0; i < 4; i += 1) {
          game.spawnFallingEmber(Core.rand(40, room.pixelW - 40), i * 90, this.cfg.tint);
        }
      } else if (name === "summon") {
        this.state = "action";
        this.stateTimer = 0.9;
        game.spawnAdds(this.x - 60, this.x + 60, this.y);
      } else if (name === "sweep" || name === "scythe") {
        this.state = "action";
        this.stateTimer = 0.6;
        const reach = name === "scythe" ? 120 : 90;
        const cx = this.x + this.facing * reach * 0.55;
        game.spawnBossSlash(cx, this.y - 8, name === "scythe" ? 150 : 110, this.cfg.tint);
        if (player.alive
          && Math.abs(player.x - cx) < reach / 2 + 14
          && Math.abs(player.y - this.y) < 46) {
          player.damage(this.contact, this.x, game);
        }
      } else {
        this.state = "idle";
        this.stateTimer = 0.8;
      }
    }
  }

  // ---------------------------------------------------------------- снаряды
  class Projectile {
    constructor(opts) {
      Object.assign(this, {
        x: 0, y: 0, vx: 0, vy: 0, r: 6, life: 2.4,
        color: "#fff", damage: 1, hostile: false, gravity: 0,
        kind: "orb", piercing: false,
      }, opts);
      this.maxLife = this.life;
    }

    update(dt, game) {
      this.life -= dt;
      this.vy += this.gravity * dt;
      this.x += this.vx * dt;
      this.y += this.vy * dt;
      if (this.life <= 0) return false;
      if (this.kind === "shockwave") {
        const room = game.room;
        if (World.solidAt(room, Math.floor(this.x / T), Math.floor(this.y / T))) return false;
      }
      return true;
    }
  }

  window.Entities = { Player, Enemy, Boss, Projectile, Slash, ENEMY_DEFS };
})();
