/* harness.js — транспорт, сбор ошибок и кадры для сценариев автотеста. */
(() => {
  "use strict";

  const params = new URLSearchParams(location.search);
  const TAG = params.get("tag") || "portrait";
  const MODE = params.get("mode") || "play";
  const startedMs = performance.now();
  const errors = [];
  const notes = [];
  const shots = [];

  const report = {
    mode: MODE,
    tag: TAG,
    startedAt: new Date().toISOString(),
    viewport: `${window.innerWidth}×${window.innerHeight}`,
    errors,
    notes,
    shots,
    dungeons: [],
    checks: null,
    perf: null,
    ok: false,
  };

  window.addEventListener("error", (e) => {
    errors.push(String((e && e.message) || e));
  });
  window.addEventListener("unhandledrejection", (e) => {
    const r = e.reason;
    errors.push("promise: " + (r && r.stack ? r.stack : String(r)));
  });

  const origError = console.error.bind(console);
  console.error = (...args) => {
    errors.push("console.error: " + args.map((a) => String(a)).join(" "));
    origError(...args);
  };

  const dbg = () => window.__dbg;

  const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

  function note(text) {
    notes.push(text);
    const node = document.getElementById("selftest-log");
    if (node) node.textContent = text;
  }

  function post(path, body, keepalive) {
    return fetch(path, { method: "POST", body, keepalive: Boolean(keepalive) }).catch((err) => {
      errors.push(`POST ${path}: ${err}`);
    });
  }

  function draw() {
    if (dbg() && dbg().draw) dbg().draw();
  }

  async function shot(name) {
    const canvas = document.querySelector("#game-canvas");
    if (!canvas) return;
    draw();
    try {
      const url = canvas.toDataURL("image/png");
      // keepalive у fetch режет тела больше 64 КБ, а PNG комнаты бывает крупнее
      await post(`/shot?tag=${encodeURIComponent(TAG)}&name=${encodeURIComponent(name)}`, url, false);
      shots.push(name);
    } catch (err) {
      errors.push(`shot ${name}: ${err}`);
    }
  }

  function setViewport(w, h) {
    Object.defineProperty(window, "innerWidth", { get: () => w, configurable: true });
    Object.defineProperty(window, "innerHeight", { get: () => h, configurable: true });
    document.documentElement.style.width = `${w}px`;
    document.documentElement.style.height = `${h}px`;
    window.dispatchEvent(new Event("resize"));
  }

  function installPerf() {
    const samples = [];
    const step = dbg().step;
    dbg().step = function instrumented(frames, dt) {
      const t0 = performance.now();
      step.call(this, frames, dt);
      samples.push(performance.now() - t0);
    };
    report.perf = () => {
      if (!samples.length) return { frames: 0 };
      const sorted = samples.slice().sort((a, b) => a - b);
      const sum = samples.reduce((a, b) => a + b, 0);
      return {
        frames: samples.length,
        avgMs: +(sum / samples.length).toFixed(3),
        p95Ms: +sorted[Math.floor(sorted.length * 0.95)].toFixed(3),
        maxMs: +sorted[sorted.length - 1].toFixed(3),
      };
    };
  }

  async function finish() {
    report.finishedAt = new Date().toISOString();
    report.durationMs = Math.round(performance.now() - startedMs);
    if (window.__CHECKS) report.checks = window.__CHECKS.summary();
    if (typeof report.perf === "function") report.perf = report.perf();
    const noFailures = !report.failures || report.failures.length === 0;
    report.ok = errors.length === 0 && (!report.checks || report.checks.total === 0) && noFailures;
    await post("/result", JSON.stringify(report), false);
    note(
      `${MODE}: ${report.ok ? "ok" : "есть проблемы"} · ошибок JS ${errors.length} · ` +
        `нарушений ${report.checks ? report.checks.total : 0}`,
    );
    return report;
  }

  window.__H = {
    TAG,
    MODE,
    report,
    params,
    dbg,
    sleep,
    note,
    post,
    shot,
    draw,
    finish,
    setViewport,
    installPerf,
    get errors() {
      return errors;
    },
  };
})();
