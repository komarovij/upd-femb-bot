// Cloudflare Worker: пинг пульта по крону. Бесплатно, без карты.
// Cron задаётся в wrangler.toml или в дашборде: Triggers → Cron Triggers.
const TARGET = "https://work-1-ibllcyrulegzsivq.prod-runtime.all-hands.dev/health";

export default {
  async scheduled(_event, _env, ctx) {
    ctx.waitUntil(
      fetch(TARGET, { cf: { cacheTtl: 0 } })
        .then((res) => {
          if (!res.ok) console.error("пульт ответил", res.status);
        })
        .catch((err) => console.error("пульт недоступен:", err.message)),
    );
  },

  async fetch() {
    try {
      const res = await fetch(TARGET, { cf: { cacheTtl: 0 } });
      return new Response(`health: ${res.status}\n`, { status: res.ok ? 200 : 502 });
    } catch (err) {
      return new Response(`ошибка: ${err.message}\n`, { status: 502 });
    }
  },
};
