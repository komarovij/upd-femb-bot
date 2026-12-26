"""Сборка страницы со скриншотами прогона.

    python3 tools/shots-site/build.py      # пишет tools/shots-site/index.html

Страница ссылается на картинки из tools/selftest/shots, поэтому отдавать её
нужно корнем tools/:

    python3 -m http.server 12001 --directory tools

Итог: http://localhost:12001/shots-site/
"""
import datetime
import html
import json
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[2]
SELFTEST = ROOT / "tools" / "selftest"
SITE = ROOT / "tools" / "shots-site"
ORIENTATIONS = ("portrait", "landscape")
ORIENTATION_LABEL = {"portrait": "Портрет", "landscape": "Ландшафт"}
OUTCOME_LABEL = {
    "cleared": "зачищено",
    "finished": "пройдено",
    "boss-down": "босс добит",
    "timeout": "таймаут",
    "stuck": "застрял",
    "dead": "смерть",
}
OUTCOME_CLASS = {
    "cleared": "ok",
    "finished": "ok",
    "boss-down": "ok",
    "timeout": "bad",
    "stuck": "bad",
    "dead": "bad",
}


def read_dungeon_names():
    """Имена залов и боссов из dungeons.js: темы идут первыми, боссы следом."""
    text = (ROOT / "webapp" / "js" / "dungeons.js").read_text()
    found = [
        (match.group(1), match.group(2))
        for match in re.finditer(r'\n    ([A-E]): \{\n      name: "([^"]+)"', text)
    ]
    halls = dict(found[:5])
    bosses = dict(found[5:10])
    return halls, bosses


def read_results():
    results = {}
    for path in sorted((SELFTEST / "results").glob("*.json")):
        try:
            data = json.loads(path.read_text())
        except json.JSONDecodeError:
            continue
        if "mode" in data and "tag" in data:
            results[f"{data['mode']}/{data['tag']}"] = data
    return results


def play_index(results):
    """code -> room -> {orientation: room meta} по данным режима play."""
    index = {}
    for tag in ORIENTATIONS:
        data = results.get(f"play/{tag}")
        if not data:
            continue
        for dungeon in data.get("dungeons", []):
            code = dungeon["code"]
            index.setdefault(code, {"outcome": {}})["outcome"][tag] = dungeon.get("outcome")
            rooms = index[code].setdefault("rooms", {})
            for room in dungeon.get("rooms", []):
                rooms.setdefault(room["room"], {})[tag] = room
    return index


def shot_meta(stem):
    """'C-4-phase2' -> ('C', 4, 'phase2'); 'C-victory' -> ('C', None, 'victory')."""
    match = re.match(r"^([A-E])-(\d+)-(start|phase2)$", stem)
    if match:
        return match.group(1), int(match.group(2)), match.group(3)
    match = re.match(r"^([A-E])-(victory)$", stem)
    if match:
        return match.group(1), None, "victory"
    return None, None, None


def collect_shots():
    shots = {}
    for orientation in ORIENTATIONS:
        folder = SELFTEST / "shots" / orientation
        if not folder.is_dir():
            continue
        for path in sorted(folder.glob("*.png")):
            code, room, kind = shot_meta(path.stem)
            if code is None:
                continue
            shots.setdefault(code, {}).setdefault(orientation, []).append(
                {"file": path.name, "room": room, "kind": kind}
            )
    return shots


def status_chips(results):
    order = ("play", "mechanics", "content", "camera", "fuzz", "soak", "orient", "trace")
    chips = []
    for mode in order:
        for tag in ORIENTATIONS:
            data = results.get(f"{mode}/{tag}")
            if not data:
                continue
            ok = bool(data.get("ok"))
            fails = data.get("failures") or []
            title = "; ".join(fails) if fails else "без замечаний"
            chips.append(
                f'<span class="chip {"ok" if ok else "bad"}" title="{html.escape(title)}">'
                f'{mode}<em>/{ORIENTATION_LABEL[tag]}</em></span>'
            )
    return "".join(chips)


def badge(outcome):
    if not outcome:
        return ""
    cls = OUTCOME_CLASS.get(outcome, "")
    label = OUTCOME_LABEL.get(outcome, outcome)
    return f'<span class="badge {cls}">{label}</span>'


def card(orientation, shot, meta, code):
    src = f"../selftest/shots/{orientation}/{shot['file']}"
    if shot["kind"] == "victory":
        caption = f"{ORIENTATION_LABEL[orientation].lower()} · победа"
        outcome = (meta.get("outcome") or {}).get(orientation)
        frames = None
    else:
        room_meta = ((meta.get("rooms") or {}).get(shot["room"]) or {}).get(orientation) or {}
        outcome = room_meta.get("outcome")
        frames = room_meta.get("frames")
        label = {"start": "старт", "phase2": "фаза 2"}[shot["kind"]]
        caption = f"{ORIENTATION_LABEL[orientation].lower()} · комната {shot['room']} · {label}"
    frames_html = f'<span class="frames">{frames} кадров</span>' if frames else ""
    return f'''      <figure class="card" data-orientation="{orientation}" data-dungeon="{code}">
        <a href="{src}" target="_blank" rel="noopener">
          <img src="{src}" alt="{code} {caption}" loading="lazy">
        </a>
        <figcaption>
          <span class="caption">{html.escape(caption)}</span>
          {badge(outcome)}{frames_html}
        </figcaption>
      </figure>'''


def build():
    halls, bosses = read_dungeon_names()
    results = read_results()
    index = play_index(results)
    shots = collect_shots()

    sections = []
    total = 0
    for code in "EDCBA":
        if code not in shots:
            continue
        meta = index.get(code, {})
        cards = []
        for orientation in ORIENTATIONS:
            for shot in shots[code].get(orientation, []):
                cards.append(card(orientation, shot, meta, code))
                total += 1
        if not cards:
            continue
        outcomes = "".join(
            f'{badge(outcome).replace("</span>", f" {ORIENTATION_LABEL[tag]}</span>")}'
            for tag, outcome in (meta.get("outcome") or {}).items()
        )
        sections.append(f'''  <section class="dungeon" id="{code}">
    <header>
      <h2><span class="code">{code}</span> {html.escape(halls.get(code, code))}</h2>
      <p class="boss">босс: {html.escape(bosses.get(code, ""))}</p>
      <p class="outcome">{outcomes}</p>
    </header>
    <div class="grid">
{chr(10).join(cards)}
    </div>
  </section>''')

    stamp = datetime.datetime.now().strftime("%d.%m.%Y %H:%M")
    page = f'''<!doctype html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Данжи — снимки прогона</title>
<style>
  :root {{
    --bg: #05070c;
    --panel: #0c1119;
    --line: #1d2735;
    --paper: #dbe4f2;
    --muted: #7f8da3;
    --ok: #7ff2c0;
    --bad: #ff7a6b;
    --accent: #cfe3ff;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    background: radial-gradient(circle at 50% -10%, #131c2b, var(--bg) 60%);
    color: var(--paper);
    font: 14px/1.5 ui-monospace, "SF Mono", Menlo, Consolas, monospace;
    padding: 32px clamp(16px, 4vw, 56px) 96px;
  }}
  header.top {{ max-width: 1180px; margin: 0 auto 28px; }}
  h1 {{ font-size: 22px; letter-spacing: 0.18em; text-transform: uppercase; margin: 0 0 6px; }}
  .sub {{ color: var(--muted); margin: 0 0 16px; }}
  .chips {{ display: flex; flex-wrap: wrap; gap: 6px; }}
  .chip {{
    border: 1px solid var(--line); background: var(--panel);
    padding: 3px 8px; font-size: 11px; letter-spacing: 0.06em; color: var(--muted);
  }}
  .chip em {{ font-style: normal; opacity: 0.6; }}
  .chip.ok {{ border-color: rgba(127, 242, 192, 0.35); color: var(--ok); }}
  .chip.bad {{ border-color: rgba(255, 122, 107, 0.5); color: var(--bad); }}
  .filters {{ display: flex; gap: 8px; margin: 18px 0 0; flex-wrap: wrap; }}
  .filters button {{
    font: inherit; color: var(--muted); background: transparent;
    border: 1px solid var(--line); padding: 6px 14px; cursor: pointer;
    letter-spacing: 0.08em; text-transform: uppercase; font-size: 11px;
  }}
  .filters button[aria-pressed="true"] {{ color: var(--bg); background: var(--accent); border-color: var(--accent); }}
  section.dungeon {{ max-width: 1180px; margin: 40px auto 0; }}
  section.dungeon header {{
    display: flex; align-items: baseline; gap: 14px; flex-wrap: wrap;
    border-bottom: 1px solid var(--line); padding-bottom: 8px;
  }}
  h2 {{ font-size: 16px; letter-spacing: 0.12em; text-transform: uppercase; margin: 0; font-weight: 600; }}
  .code {{ color: var(--accent); opacity: 0.6; margin-right: 6px; }}
  .boss, .outcome {{ margin: 0; color: var(--muted); font-size: 12px; }}
  .outcome {{ margin-left: auto; display: flex; gap: 6px; }}
  .grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(300px, 1fr)); gap: 14px; margin-top: 16px; }}
  .card {{ margin: 0; border: 1px solid var(--line); background: var(--panel); }}
  .card img {{ display: block; width: 100%; height: auto; image-rendering: pixelated; background: #000; }}
  .card figcaption {{
    display: flex; align-items: center; gap: 8px; padding: 8px 10px;
    font-size: 11px; color: var(--muted); flex-wrap: wrap;
  }}
  .caption {{ color: var(--paper); }}
  .badge {{ padding: 1px 6px; border: 1px solid var(--line); font-size: 10px; letter-spacing: 0.06em; }}
  .badge.ok {{ color: var(--ok); border-color: rgba(127, 242, 192, 0.35); }}
  .badge.bad {{ color: var(--bad); border-color: rgba(255, 122, 107, 0.5); }}
  .frames {{ margin-left: auto; opacity: 0.7; }}
  body[data-filter="portrait"] .card[data-orientation="landscape"],
  body[data-filter="landscape"] .card[data-orientation="portrait"] {{ display: none; }}
  footer {{
    max-width: 1180px; margin: 56px auto 0; color: var(--muted); font-size: 11px;
    border-top: 1px solid var(--line); padding-top: 12px;
  }}
  footer code {{ color: var(--accent); }}
</style>
</head>
<body data-filter="all">
<header class="top">
  <h1>Данжи — снимки прогона</h1>
  <p class="sub">Собрано {stamp} · {total} снимков · статусы режимов selftest ниже</p>
  <div class="chips">{status_chips(results)}</div>
  <div class="filters">
    <button data-filter="all" aria-pressed="true">Все</button>
    <button data-filter="portrait" aria-pressed="false">Портрет</button>
    <button data-filter="landscape" aria-pressed="false">Ландшафт</button>
  </div>
</header>
{chr(10).join(sections)}
<footer>
  Страница собирается <code>python3 tools/shots-site/build.py</code>, картинки берутся из
  <code>tools/selftest/shots</code>. Отдавать нужно корнем <code>tools/</code>:
  <code>python3 -m http.server 12001 --directory tools</code>.
</footer>
<script>
  document.querySelectorAll(".filters button").forEach((btn) => {{
    btn.addEventListener("click", () => {{
      document.body.dataset.filter = btn.dataset.filter;
      document.querySelectorAll(".filters button").forEach((b) => {{
        b.setAttribute("aria-pressed", String(b === btn));
      }});
    }});
  }});
</script>
</body>
</html>
'''
    SITE.mkdir(parents=True, exist_ok=True)
    (SITE / "index.html").write_text(page)
    print(f"index.html готов: {total} снимков, {len(sections)} данжей")


if __name__ == "__main__":
    build()
