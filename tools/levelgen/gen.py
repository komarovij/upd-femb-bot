"""Генератор карт данжей: сетка + хелперы, проверка проходимости, печать в JS.

    python3 tools/levelgen/gen.py            # печатает блок ROOMS и пишет tools/levelgen/rooms.js
    python3 tools/levelgen/gen.py --write    # сразу вставляет блок в webapp/js/dungeons.js

Проходимость проверяется BFS-ем по стойкам: прыжок героя ~3 вверх и ~5 в сторону,
односторонние платформы («=») не считаются потолком.
"""
import argparse
import json
import pathlib
import random

ALLOWED = set(".#=^v~PDBXL|dfshbwCMVGTKSRU")
W, H = 48, 18
SHAFT_W, SHAFT_H = 26, 24


class Room:
    def __init__(self, w=W, h=H, floor_row=15, name=""):
        self.w, self.h, self.floor_row, self.name = w, h, floor_row, name
        self.g = [["."] * w for _ in range(h)]
        for y in range(floor_row, h):
            for x in range(w):
                self.g[y][x] = "#"
        for x in range(w):
            self.g[0][x] = "#"

    def fill(self, row, x0, x1, ch):
        for x in range(x0, x1 + 1):
            self.g[row][x] = ch
        return self

    def plat(self, row, x0, x1):
        return self.fill(row, x0, x1, "=")

    def spikes(self, row, x0, x1):
        return self.fill(row, x0, x1, "^")

    def ceil_spikes(self, row, x0, x1):
        return self.fill(row, x0, x1, "v")

    def acid(self, x0, x1, depth=2):
        # яма с разливом: убираем пол и кладём кислоту на дно ямы
        for y in range(self.floor_row, self.h):
            for x in range(x0, x1 + 1):
                self.g[y][x] = "."
        for x in range(x0, x1 + 1):
            self.g[self.h - 1][x] = "~"
        return self

    def pit(self, x0, x1):
        # бездонная яма: убираем пол до низа комнаты
        for y in range(self.floor_row, self.h):
            for x in range(x0, x1 + 1):
                self.g[y][x] = "."
        return self

    def put(self, row, col, s):
        for i, ch in enumerate(s):
            self.g[row][col + i] = ch
        return self

    def stand(self, row, col, ch):
        # ставим существо на поверхность снизу от row
        self.g[row][col] = ch
        return self

    def rows(self):
        out = []
        for y in range(self.h):
            line = "".join(self.g[y])
            bad = set(line) - ALLOWED
            assert not bad, f"{self.name}: строка {y} содержит {bad}"
            out.append(line)
        return out


def steps(room, seed):
    """Пара ступеней в полу: ровная линия пола читается как коробка.
    Ставим только на чистом полу — ямы, шипы и лужи не трогаем."""
    rnd = random.Random(seed)
    if any("X" in row for row in room.g):
        return room
    cols = list(range(7, room.w - 7))
    rnd.shuffle(cols)
    placed = 0
    for x in cols:
        if placed >= 3:
            break
        if any(ch in "^~" for ch in (room.g[room.floor_row - 1][x], room.g[room.floor_row][x])):
            continue
        ok = True
        for dx in (-2, -1, 0, 1, 2):
            cx = x + dx
            if room.g[room.floor_row][cx] != "#" or room.g[room.floor_row - 1][cx] != ".":
                ok = False
        if not ok:
            continue
        for dx in (0, 1):
            for y in range(room.floor_row - 1, room.floor_row + 1):
                room.g[y][x + dx] = "#"
        placed += 1
    return room


def resnap(room):
    """После уступов существа могли остаться в воздухе — ставим их на пол."""
    ents = []
    for y in range(room.h):
        for x in range(room.w):
            if room.g[y][x] in "dfshbw":
                ents.append((x, room.g[y][x]))
                room.g[y][x] = "."
    for x, ch in ents:
        for y in range(room.h - 2, 0, -1):
            if room.g[y][x] == "." and room.g[y + 1][x] == "#":
                room.g[y][x] = ch
                break
    return room


def compact(room, cut=2):
    # зал на 18 тайлов давал над сценой полосу пустого неба: режем верх,
    # но сначала переносим содержимое верхних рядов (прессы висят под потолком)
    for y in range(cut):
        for x in range(room.w):
            ch = room.g[y][x]
            if ch not in "#.":
                room.g[cut + 1][x] = ch
    room.g = room.g[cut:]
    room.h -= cut
    room.floor_row -= cut
    for x in range(room.w):
        room.g[0][x] = "#"
    return room


def hall(name, floor_row=15):
    return Room(W, H, floor_row, name)


def shaft(name):
    room = Room(SHAFT_W, SHAFT_H, SHAFT_H - 3, name)
    # над выходом — камень: иначе герой улетает в угол под потолок и не находит дверь
    for y in range(0, 5):
        for x in range(room.w):
            room.g[y][x] = "#"
    return room


def shaft_ledges(r, rows=(18, 15, 12, 9, 7)):
    # ступени держим у правой стены (бот и герой уверенно лезут по ним),
    # но ширину и сдвиг меняем — прямая лестница выглядела как стремянка
    spans = [(12, 24), (14, 24), (11, 23), (15, 24), (3, 24)]
    for (x0, x1), row in zip(spans, rows):
        r.plat(row, x0, x1)


def shaft_door(r, row=6, col=22):
    r.put(row, col, "D")


# ------------------------------------------------------------------ E
# Тренировочный двор: пол-шипы, простые уступы, вход в шахты.
E = []
r = hall("E0")
r.plat(12, 16, 24).plat(9, 26, 32)
r.spikes(15, 33, 36)
r.put(11, 18, "L")
r.put(14, 2, "P").put(14, 44, "D")
r.stand(14, 10, "d").stand(11, 20, "d").stand(8, 28, "d")
E.append(r)

r = hall("E1")
r.pit(21, 24).pit(34, 36)
r.plat(12, 8, 13).plat(9, 14, 19).plat(6, 20, 27)
r.spikes(15, 29, 31)
r.put(5, 24, "L")
r.put(14, 2, "P").put(14, 45, "D")
r.stand(14, 16, "d").stand(5, 22, "f").stand(11, 10, "d")
E.append(r)

r = shaft("E2")
r.put(20, 2, "P")
shaft_ledges(r)
shaft_door(r)
r.put(13, 20, "L")
E.append(r)

r = hall("E3")
r.plat(12, 6, 12).plat(12, 34, 40).plat(9, 18, 26)
r.spikes(15, 16, 17).spikes(15, 28, 29)
r.put(14, 3, "B").put(14, 40, "G").put(3, 42, "L")
r.put(14, 2, "P").put(14, 45, "D")
r.stand(14, 20, "d").stand(14, 31, "h").stand(11, 8, "d")
E.append(r)

r = hall("E4")
r.plat(12, 6, 12).plat(12, 34, 40).plat(9, 19, 27)
r.put(14, 3, "P").put(14, 45, "D").put(14, 24, "X").put(4, 24, "L")
E.append(r)

# ------------------------------------------------------------------ D
# Затонувший сад: разливы, качающиеся платформы, бомбардиры.
D = []
r = hall("D0")
r.acid(15, 21, 2).acid(31, 37, 2)
r.plat(12, 13, 21).plat(12, 29, 37).plat(9, 22, 28)
r.put(11, 24, "L")
r.put(14, 2, "P").put(14, 44, "D")
r.stand(14, 8, "b").stand(11, 18, "b").stand(11, 33, "b")
D.append(r)

r = hall("D1")
r.acid(16, 31, 2)
r.put(12, 21, "MM")
r.plat(12, 13, 18).plat(12, 33, 38).plat(9, 23, 29)
r.put(5, 26, "L")
r.put(14, 2, "P").put(14, 45, "D")
r.stand(14, 7, "d").stand(11, 36, "s").stand(8, 26, "f")
D.append(r)

r = shaft("D2")
r.put(20, 2, "P")
shaft_ledges(r)
r.acid(16, 19, 1)
shaft_door(r)
r.put(13, 20, "L")
D.append(r)

r = hall("D3")
r.acid(20, 24, 2)
r.plat(12, 6, 12).plat(12, 16, 19).plat(12, 25, 28).plat(12, 34, 40).plat(9, 19, 26)
r.put(14, 3, "B").put(14, 40, "G").put(3, 42, "L")
r.put(14, 2, "P").put(14, 45, "D")
r.stand(14, 14, "b").stand(14, 31, "b").stand(11, 8, "d")
D.append(r)

r = hall("D4")
r.acid(12, 15, 2).acid(31, 34, 2)
r.plat(12, 8, 14).plat(12, 32, 38).plat(9, 19, 27)
r.put(14, 4, "P").put(14, 45, "D").put(14, 23, "X").put(4, 23, "L")
D.append(r)

# ------------------------------------------------------------------ C
# Кристальные шахты: потолочные шипы, ткачи, вертикаль.
C = []
r = hall("C0")
r.plat(12, 10, 16).plat(12, 30, 36).plat(9, 20, 28)
r.ceil_spikes(10, 20, 28)
r.put(8, 6, "L")
r.put(14, 2, "P").put(14, 44, "D")
r.stand(14, 24, "d").stand(8, 14, "w").stand(8, 33, "w")
C.append(r)

r = hall("C1")
r.pit(22, 26)
r.plat(12, 6, 11).plat(12, 14, 18).plat(9, 19, 25).plat(12, 27, 31).plat(12, 35, 39)
r.ceil_spikes(8, 19, 25)
r.put(5, 34, "L")
r.put(14, 2, "P").put(14, 45, "D")
r.stand(14, 16, "h").stand(11, 29, "s").stand(8, 22, "w")
C.append(r)

r = shaft("C2")
r.put(20, 2, "P")
shaft_ledges(r)
r.put(5, 12, "VV")
shaft_door(r)
r.put(13, 4, "L")
C.append(r)

r = hall("C3")
r.plat(12, 6, 12).plat(12, 34, 40).plat(9, 18, 26)
r.ceil_spikes(10, 18, 26)
r.put(14, 3, "B").put(14, 40, "G").put(3, 42, "L")
r.put(14, 2, "P").put(14, 45, "D")
r.stand(14, 15, "d").stand(14, 30, "w").stand(8, 22, "w")
C.append(r)

r = hall("C4")
r.plat(12, 6, 13).plat(12, 33, 40).plat(9, 19, 27)
r.ceil_spikes(6, 14, 32)
r.put(14, 4, "P").put(14, 45, "D").put(14, 24, "X").put(4, 23, "L")
C.append(r)

# ------------------------------------------------------------------ B
# Кузня бездны: прессы, тараны, тяжёлый металл.
B = []
r = hall("B0")
r.put(5, 12, "CC").put(5, 26, "CC").put(5, 38, "CC")
r.plat(12, 8, 15).plat(12, 29, 37).plat(9, 18, 25)
r.put(11, 34, "L")
r.put(14, 2, "P").put(14, 44, "D")
r.stand(14, 20, "h").stand(14, 33, "d").stand(8, 21, "b")
B.append(r)

r = hall("B1")
r.put(5, 10, "CC").put(5, 22, "CC").put(5, 34, "CC")
r.pit(17, 20)
r.plat(12, 9, 16).plat(9, 18, 24).plat(12, 26, 31).plat(12, 36, 41)
r.put(8, 40, "L")
r.put(14, 2, "P").put(14, 45, "D")
r.stand(14, 7, "h").stand(8, 21, "b").stand(11, 28, "h")
B.append(r)

r = shaft("B2")
r.put(20, 2, "P")
shaft_ledges(r)
shaft_door(r)
r.put(13, 5, "L")
B.append(r)

r = hall("B3")
r.plat(12, 6, 12).plat(12, 34, 40).plat(9, 18, 26)
r.put(5, 20, "CC").put(5, 30, "CC")
r.put(14, 3, "B").put(14, 40, "G").put(3, 42, "L")
r.put(14, 2, "P").put(14, 45, "D")
r.stand(14, 15, "h").stand(14, 31, "b").stand(8, 22, "d")
B.append(r)

r = hall("B4")
r.plat(12, 6, 13).plat(12, 33, 40).plat(9, 19, 27)
r.put(5, 15, "CC").put(5, 33, "CC")
r.put(14, 4, "P").put(14, 45, "D").put(14, 24, "X").put(4, 23, "L")
B.append(r)

# ------------------------------------------------------------------ A
# Пепельный трон: всё сразу, самый злой зал.
A = []
r = hall("A0")
r.pit(23, 26)
r.put(12, 23, "MM")
r.plat(12, 8, 15).plat(12, 30, 37).plat(9, 18, 24)
r.put(8, 33, "L")
r.put(14, 2, "P").put(14, 44, "D")
r.stand(14, 31, "b").stand(8, 31, "w").stand(11, 12, "d")
A.append(r)

r = hall("A1")
r.acid(13, 18, 2).acid(31, 36, 2)
r.plat(12, 12, 19).plat(12, 30, 37).plat(9, 21, 28)
r.ceil_spikes(8, 21, 28)
r.put(5, 40, "L")
r.put(14, 2, "P").put(14, 45, "D")
r.stand(14, 8, "h").stand(8, 24, "d").stand(11, 34, "w")
A.append(r)

r = shaft("A2")
r.put(20, 2, "P")
shaft_ledges(r)
r.put(9, 14, "VV")
shaft_door(r)
r.put(13, 4, "L")
A.append(r)

r = hall("A3")
r.plat(12, 6, 12).plat(12, 34, 40).plat(9, 18, 26)
r.spikes(15, 17, 18).spikes(15, 28, 29)
r.ceil_spikes(10, 18, 26)
r.put(14, 3, "B").put(14, 40, "G").put(3, 42, "L")
r.put(14, 2, "P").put(14, 45, "D")
r.stand(14, 15, "h").stand(14, 31, "b").stand(8, 22, "w")
A.append(r)

r = hall("A4")
r.plat(12, 6, 10).plat(12, 34, 40).plat(9, 19, 27)
r.ceil_spikes(4, 16, 31)
r.put(14, 4, "P").put(14, 45, "D").put(14, 23, "X").put(4, 23, "L")
A.append(r)

DECOR = {"E": "S", "D": "T", "C": "K", "B": "R", "A": "U"}


def dress(r, ch, cols=(6, 11, 37, 42)):
    """Реквизит данжа на полу: штандарт, корни, друза, горн или урна."""
    row = r.floor_row - 1
    for col in cols:
        if not 0 < col < r.w - 1:
            continue
        if r.g[row][col] != "." or r.g[row + 1][col] not in "#=":
            continue
        r.g[row][col] = ch


DUNGEONS = dict(E=E, D=D, C=C, B=B, A=A)

for _code, _rooms in DUNGEONS.items():
    for _room in _rooms:
        dress(_room, DECOR[_code])


def check():
    problems = []
    for code, rooms in DUNGEONS.items():
        for i, r in enumerate(rooms):
            rows = r.rows()
            w = max(len(x) for x in rows)
            txt = "\n".join(rows)
            for ch in "PD":
                if txt.count(ch) != 1:
                    problems.append(f"{code}/{i}: {ch} встречается {txt.count(ch)} раз")
            if "X" not in txt and i == len(rooms) - 1:
                problems.append(f"{code}/{i}: нет босса")
            # существа не должны висеть в воздухе без опоры
            for y in range(r.h):
                for x in range(w):
                    ch = rows[y][x]
                    if ch in "dfshbwPDB":
                        below = []
                        for yy in range(y + 1, r.h):
                            below.append(rows[yy][x])
                        if not any(c in "#=" for c in below):
                            problems.append(f"{code}/{i}: {ch} в ({x},{y}) без опоры под ногами")
            # высоты уступов: не выше 3 тайлов между опорами
            # проходимость: от старта до двери и до каждого врага
            start = None
            en = []
            door = None
            for y in range(r.h):
                for x in range(w):
                    ch = rows[y][x]
                    if ch == "P":
                        start = (x, y)
                    elif ch == "D":
                        door = (x, y)
                    elif ch in "dfshbw":
                        en.append(((x, y), ch))
            # летуны и ткачи сами летят к игроку — путь к ним не проверяем
            targets = [t for t, c in en if c not in "fw"] + ([door] if door else [])
            res = reachable(rows, w, r.h, start, targets)
            for t, ok in res.items():
                if not ok:
                    problems.append(f"{code}/{i}: нет пути до {t}")
            print(f"{code}/{i}: {r.w}x{r.h}, врагов {len(en)}")
    print("\n".join(problems) if problems else "геометрия ок")
    return problems


def stands(rows, w, h, x, y):
    if not (0 <= x < w and 1 <= y < h):
        return False
    if rows[y][x] in "#=^v~":
        return False
    return rows[y + 1][x] in "#=" if y + 1 < h else False


def reachable(rows, w, h, start, targets):
    """Грубая проверка проходимости: прыжок на 3 тайла вверх и 5 в сторону."""
    from collections import deque
    seen = {start}
    q = deque([start])
    while q:
        x, y = q.popleft()
        for dx in range(-5, 6):
            for dy in range(-3, 7):
                nx, ny = x + dx, y + dy
                if (nx, ny) in seen or not stands(rows, w, h, nx, ny):
                    continue
                # односторонняя платформа не мешает прыжку снизу, только камень
                if dy < 0 and (rows[y - 1][x] == "#" or rows[y - 2][x] == "#"):
                    continue
                seen.add((nx, ny))
                q.append((nx, ny))
    return {t: (t in seen) for t in targets}


def fragment():
    out = []
    for code in "EDCBA":
        out.append(f"    {code}: [")
        for r in DUNGEONS[code]:
            out.append("      [")
            for line in r.rows():
                out.append(f'        "{line}",')
            out.append("      ],")
        out.append("    ],")
    return "\n".join(out)


def write_into_bundle(text):
    bundle = pathlib.Path(__file__).resolve().parents[2] / "webapp" / "js" / "dungeons.js"
    lines = bundle.read_text().splitlines()
    start = next(i for i, line in enumerate(lines) if line.strip().startswith("const ROOMS = {"))
    end = next(i for i in range(start + 1, len(lines)) if lines[i] == "  };")
    bundle.write_text("\n".join(lines[:start + 1] + text.splitlines() + lines[end:]) + "\n")
    print(f"dungeons.js обновлён: строки {start + 1}..{end}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true", help="вставить блок ROOMS в dungeons.js")
    args = parser.parse_args()
    for code in DUNGEONS:
        DUNGEONS[code] = [compact(r) if r.h == H else r for r in DUNGEONS[code]]
    for code in DUNGEONS:
        for r in DUNGEONS[code]:
            if r.h != H - 2:
                continue
            resnap(r)
    check()
    text = fragment()
    here = pathlib.Path(__file__).resolve().parent / "rooms.js"
    here.write_text(text + "\n")
    print(f"rooms.js готов: {len(text.splitlines())} строк")
    if args.write:
        write_into_bundle(text)
