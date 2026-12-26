/* core.js — тайловый движок: время, ввод, камера, частицы, звук. */
(() => {
  "use strict";

  const Core = {};

  Core.TILE = 24;
  Core.clamp = (v, a, b) => (v < a ? a : v > b ? b : v);
  Core.lerp = (a, b, t) => a + (b - a) * t;
  Core.sign = (v) => (v < 0 ? -1 : v > 0 ? 1 : 0);
  Core.rand = (a, b) => a + Math.random() * (b - a);
  Core.randInt = (a, b) => Math.floor(a + Math.random() * (b - a + 1));
  Core.pick = (arr) => arr[Math.floor(Math.random() * arr.length)];

  Core.approach = (value, target, delta) => {
    if (value < target) return Math.min(value + delta, target);
    if (value > target) return Math.max(value - delta, target);
    return target;
  };

  Core.easeOutCubic = (t) => 1 - Math.pow(1 - t, 3);
  Core.easeInOut = (t) => (t < 0.5 ? 2 * t * t : 1 - Math.pow(-2 * t + 2, 2) / 2);

  // Стабильный шум: камни, корни и трещины одинаковы при каждом заходе.
  Core.hash = (n) => {
    const x = Math.sin(n * 127.1 + 311.7) * 43758.5453;
    return x - Math.floor(x);
  };
  Core.hash2 = (x, y) => {
    const h = Math.sin(x * 127.1 + y * 311.7) * 43758.5453;
    return h - Math.floor(h);
  };
  Core.noise = (x) => {
    const i = Math.floor(x);
    const f = x - i;
    return Core.lerp(Core.hash(i), Core.hash(i + 1), f * f * (3 - 2 * f));
  };

  // ---------------------------------------------------------------- ввод
  const BINDINGS = {
    left: ["ArrowLeft", "KeyA"],
    right: ["ArrowRight", "KeyD"],
    up: ["ArrowUp", "KeyW"],
    down: ["ArrowDown", "KeyS"],
    jump: ["Space", "KeyZ", "KeyK"],
    attack: ["KeyX", "KeyJ"],
    dash: ["KeyC", "ShiftLeft", "KeyL"],
    spell: ["KeyV", "KeyI"],
    focus: ["KeyF", "KeyH"],
    pause: ["Escape", "KeyP"],
  };

  class Input {
    constructor() {
      this.keys = new Set();
      this.justDown = new Set();
      this.virtual = new Set();
      this.virtualJust = new Set();
      this.axisX = 0;
      this.axisY = 0;
      this.touchMode = false;
      this._bind();
    }

    _bind() {
      window.addEventListener("keydown", (e) => {
        if (e.repeat) return;
        if (["Space", "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight"].includes(e.code)) {
          e.preventDefault();
        }
        this.keys.add(e.code);
        this.justDown.add(e.code);
      });
      window.addEventListener("keyup", (e) => {
        this.keys.delete(e.code);
      });
      window.addEventListener("blur", () => {
        this.keys.clear();
        this.virtual.clear();
      });
    }

    _codes(action) {
      return BINDINGS[action] || [];
    }

    down(action) {
      const codes = this._codes(action);
      if (this.virtual.has(action)) return true;
      for (let i = 0; i < codes.length; i += 1) {
        if (this.keys.has(codes[i])) return true;
      }
      return false;
    }

    pressed(action) {
      if (this.virtualJust.has(action)) return true;
      const codes = this._codes(action);
      for (let i = 0; i < codes.length; i += 1) {
        if (this.justDown.has(codes[i])) return true;
      }
      return false;
    }

    aimY() {
      if (this.down("up") || this.axisY < -0.45) return -1;
      if (this.down("down") || this.axisY > 0.45) return 1;
      return 0;
    }

    moveX() {
      let x = 0;
      if (this.down("left")) x -= 1;
      if (this.down("right")) x += 1;
      if (Math.abs(this.axisX) > 0.22) x = this.axisX;
      return Core.clamp(x, -1, 1);
    }

    setVirtual(action, active) {
      if (active) {
        if (!this.virtual.has(action)) this.virtualJust.add(action);
        this.virtual.add(action);
      } else {
        this.virtual.delete(action);
      }
    }

    endStep() {
      this.justDown.clear();
      this.virtualJust.clear();
    }
  }

  Core.Input = Input;

  // ---------------------------------------------------------------- камера
  class Camera {
    constructor() {
      this.x = 0;
      this.y = 0;
      this.shake = 0;
      this.lookAhead = 0;
      this.room = null;
    }

    follow(target, viewW, viewH, dt) {
      const room = this.room;
      const lead = Core.clamp((target.facing || 0) * 52, -80, 80);
      this.lookAhead = Core.lerp(this.lookAhead, lead, 1 - Math.pow(0.002, dt));

      let cx = target.x + this.lookAhead;
      let cy = target.y - 34;

      if (room) {
        cx = room.pixelW <= viewW
          ? room.pixelW / 2
          : Core.clamp(cx, viewW / 2, room.pixelW - viewW / 2);
        if (room.pixelH <= viewH) {
          // комната ниже экрана: держим пол у нижней трети, а пустоту отдаём тьме сверху
          const extra = viewH - room.pixelH;
          cy = room.pixelH - viewH / 2 + extra * 0.26;
        } else {
          cy = Core.clamp(cy, viewH / 2, room.pixelH - viewH / 2);
        }
      }

      const k = 1 - Math.pow(0.0008, dt);
      this.x = Core.lerp(this.x, cx, k);
      this.y = Core.lerp(this.y, cy, k);

      if (this.shake > 0) this.shake = Math.max(0, this.shake - dt * 30);
    }

    offset() {
      if (this.shake <= 0) return [0, 0];
      return [Core.rand(-this.shake, this.shake), Core.rand(-this.shake, this.shake)];
    }

    kick(amount) {
      this.shake = Math.min(15, this.shake + amount);
    }
  }

  Core.Camera = Camera;

  // ---------------------------------------------------------------- частицы
  class Particles {
    constructor(limit = 460) {
      this.items = [];
      this.limit = limit;
    }

    spawn(opts) {
      if (this.items.length >= this.limit) this.items.shift();
      this.items.push({
        x: opts.x,
        y: opts.y,
        vx: opts.vx || 0,
        vy: opts.vy || 0,
        gravity: opts.gravity ?? 0,
        drag: opts.drag ?? 0.9,
        life: opts.life ?? 0.5,
        maxLife: opts.life ?? 0.5,
        size: opts.size ?? 2,
        color: opts.color || "#fff",
        kind: opts.kind || "spark",
        angle: opts.angle ?? 0,
        spin: opts.spin ?? 0,
      });
    }

    burst(x, y, count, opts = {}) {
      for (let i = 0; i < count; i += 1) {
        const a = opts.angle !== undefined
          ? opts.angle + Core.rand(-(opts.spread ?? 0.8), opts.spread ?? 0.8)
          : Core.rand(0, Math.PI * 2);
        const sp = Core.rand(opts.speedMin ?? 30, opts.speedMax ?? 150);
        this.spawn({
          x: x + Core.rand(-3, 3),
          y: y + Core.rand(-3, 3),
          vx: Math.cos(a) * sp,
          vy: Math.sin(a) * sp,
          gravity: opts.gravity ?? 220,
          drag: opts.drag ?? 0.9,
          life: Core.rand(opts.lifeMin ?? 0.22, opts.lifeMax ?? 0.55),
          size: Core.rand(opts.sizeMin ?? 1.1, opts.sizeMax ?? 2.6),
          color: opts.color || "#d9e6ff",
          kind: opts.kind || "spark",
          spin: Core.rand(-6, 6),
        });
      }
    }

    update(dt) {
      for (let i = this.items.length - 1; i >= 0; i -= 1) {
        const p = this.items[i];
        p.life -= dt;
        if (p.life <= 0) {
          this.items.splice(i, 1);
          continue;
        }
        p.vy += p.gravity * dt;
        const damp = Math.pow(p.drag, dt * 60);
        p.vx *= damp;
        p.vy *= damp;
        p.x += p.vx * dt;
        p.y += p.vy * dt;
        p.angle += p.spin * dt;
      }
    }
  }

  Core.Particles = Particles;

  // ---------------------------------------------------------------- звук
  class Sfx {
    constructor() {
      this.ctx = null;
      this.master = null;
      this.muted = false;
      this.volume = 0.45;
    }

    ensure() {
      if (this.ctx) {
        if (this.ctx.state === "suspended") this.ctx.resume();
        return this.ctx;
      }
      const AC = window.AudioContext || window.webkitAudioContext;
      if (!AC) return null;
      this.ctx = new AC();
      this.master = this.ctx.createGain();
      this.master.gain.value = this.muted ? 0 : this.volume;
      this.master.connect(this.ctx.destination);
      return this.ctx;
    }

    setMuted(muted) {
      this.muted = muted;
      if (this.master) this.master.gain.value = muted ? 0 : this.volume;
    }

    _noise(duration) {
      const ctx = this.ctx;
      const buffer = ctx.createBuffer(1, Math.max(1, Math.floor(ctx.sampleRate * duration)), ctx.sampleRate);
      const data = buffer.getChannelData(0);
      for (let i = 0; i < data.length; i += 1) data[i] = Math.random() * 2 - 1;
      const src = ctx.createBufferSource();
      src.buffer = buffer;
      return src;
    }

    tone(freq, dur, type = "sine", peak = 0.2, slideTo = null, delay = 0) {
      if (this.muted || !this.ensure()) return;
      const ctx = this.ctx;
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      const t = ctx.currentTime + delay;
      osc.type = type;
      osc.frequency.setValueAtTime(freq, t);
      if (slideTo) osc.frequency.exponentialRampToValueAtTime(Math.max(20, slideTo), t + dur);
      gain.gain.setValueAtTime(0.0001, t);
      gain.gain.exponentialRampToValueAtTime(peak, t + Math.min(0.02, dur * 0.2));
      gain.gain.exponentialRampToValueAtTime(0.0001, t + dur);
      osc.connect(gain);
      gain.connect(this.master);
      osc.start(t);
      osc.stop(t + dur + 0.02);
    }

    noise(dur, filterFreq, peak = 0.25, type = "lowpass", sweepTo = null) {
      if (this.muted || !this.ensure()) return;
      const src = this._noise(dur);
      const filter = this.ctx.createBiquadFilter();
      const t = this.ctx.currentTime;
      filter.type = type;
      filter.frequency.setValueAtTime(filterFreq, t);
      if (sweepTo) filter.frequency.exponentialRampToValueAtTime(Math.max(60, sweepTo), t + dur);
      const gain = this.ctx.createGain();
      gain.gain.setValueAtTime(peak, t);
      gain.gain.exponentialRampToValueAtTime(0.0001, t + dur);
      src.connect(filter);
      filter.connect(gain);
      gain.connect(this.master);
      src.start(t);
      src.stop(t + dur + 0.02);
    }

    nailHit() {
      this.noise(0.16, 2400, 0.3, "bandpass", 900);
      this.tone(180, 0.09, "square", 0.07, 90);
    }

    nailSwing() {
      this.noise(0.12, 1500, 0.13, "highpass", 5200);
    }

    jump() {
      this.tone(320, 0.12, "triangle", 0.09, 520);
    }

    land() {
      this.noise(0.09, 420, 0.11);
    }

    dash() {
      this.noise(0.24, 900, 0.16, "bandpass", 3200);
    }

    hurt() {
      this.noise(0.28, 700, 0.28, "lowpass", 180);
      this.tone(150, 0.26, "sawtooth", 0.11, 60);
    }

    heal() {
      this.tone(520, 0.5, "sine", 0.11, 880);
      this.tone(780, 0.5, "sine", 0.05, 1170, 0.06);
    }

    spell() {
      this.noise(0.34, 1800, 0.15, "bandpass", 400);
      this.tone(240, 0.3, "triangle", 0.09, 620);
    }

    death() {
      this.tone(220, 0.7, "sawtooth", 0.13, 55);
      this.noise(0.5, 500, 0.15, "lowpass", 120);
    }

    bossRoar() {
      this.tone(90, 0.9, "sawtooth", 0.15, 42);
      this.noise(0.8, 320, 0.13, "lowpass", 90);
    }

    pickup() {
      this.tone(660, 0.16, "sine", 0.08, 990);
    }

    door() {
      this.noise(0.5, 300, 0.11, "lowpass", 1200);
      this.tone(140, 0.5, "sine", 0.07, 200);
    }
  }

  Core.Sfx = Sfx;

  // ---------------------------------------------------------------- цикл
  class Loop {
    constructor(update, render) {
      this.update = update;
      this.render = render;
      this.step = 1 / 60;
      this.fps = 0;
      this._fpsAcc = 0;
      this._fpsFrames = 0;
      this.acc = 0;
      this.last = 0;
      this.running = false;
      this.hitStop = 0;
      this.elapsed = 0;
    }

    start() {
      if (this.running) return;
      this.running = true;
      this.last = performance.now();
      requestAnimationFrame(this._tick);
    }

    stop() {
      this.running = false;
    }

    freeze(seconds) {
      this.hitStop = Math.max(this.hitStop, seconds);
    }

    _tick = (now) => {
      if (!this.running) return;
      let dt = (now - this.last) / 1000;
      this.last = now;
      if (dt > 0.2) dt = 0.2;

      if (this.hitStop > 0) {
        this.hitStop -= dt;
        this.render(0);
        requestAnimationFrame(this._tick);
        return;
      }

      this._fpsAcc += dt;
      this._fpsFrames += 1;
      if (this._fpsAcc >= 0.5) {
        this.fps = Math.round(this._fpsFrames / this._fpsAcc);
        this._fpsAcc = 0;
        this._fpsFrames = 0;
      }

      this.acc += dt;
      let guard = 0;
      while (this.acc >= this.step && guard < 10) {
        this.update(this.step);
        this.elapsed += this.step;
        this.acc -= this.step;
        guard += 1;
      }
      this.render(this.acc / this.step);
      requestAnimationFrame(this._tick);
    };
  }

  Core.Loop = Loop;

  window.Core = Core;
})();
