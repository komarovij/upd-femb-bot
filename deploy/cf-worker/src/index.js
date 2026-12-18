const HEALTH = "https://work-1-ibllcyrulegzsivq.prod-runtime.all-hands.dev/health?src=cf-worker";

export default {
  async scheduled(event, env, ctx) {
    ctx.waitUntil(ping());
  },

  async fetch(request) {
    return Response.json(await ping());
  },
};

async function ping() {
  const started = Date.now();
  try {
    const res = await fetch(HEALTH, { cf: { cacheTtl: 0 } });
    const out = {
      ok: res.ok,
      status: res.status,
      ms: Date.now() - started,
      at: new Date().toISOString(),
    };
    console.log("ping", JSON.stringify(out));
    return out;
  } catch (err) {
    const out = {
      ok: false,
      status: 0,
      error: String(err),
      ms: Date.now() - started,
      at: new Date().toISOString(),
    };
    console.log("ping", JSON.stringify(out));
    return out;
  }
}
