"""Чертёж продольного профиля в DXF по ГОСТ 21.701-2013. 1 единица чертежа = 1 мм листа."""
from __future__ import annotations

import math

import ezdxf
from ezdxf.enums import TextEntityAlignment as TA

from profile_core import InputError, Project, fmt, fmt_len, num

SIDE = 75.0            # ширина боковика, мм
SOIL_GAP = 20.0        # разрез грунтов рисуется со сдвигом вниз от линии земли, мм (как на рис. Е.1)
FRAME_L, FRAME = 20.0, 5.0
STAMP_W, STAMP_H = 185.0, 55.0
STYLE = "GOST"
WF = 0.8               # сжатие шрифта

# Ряды боковика сверху вниз: (ключ, подпись, высота). Формы 5 и 6 ГОСТ 21.701-2013.
FORM6 = [("situation", "Ситуационный план", 20), ("moisture", "Тип местности по увлажнению", 8),
         ("type_l", "слева", 8), ("type_r", "справа", 8),
         ("dl_lining", "Укрепление", 8), ("dl_slope", "Уклон, ‰; длина, м", 10), ("dl_z", "Отметка дна, м", 15),
         ("dr_lining", "Укрепление", 8), ("dr_slope", "Уклон, ‰; длина, м", 10), ("dr_z", "Отметка дна, м", 15),
         ("slope", "Уклон, ‰; вертикальная кривая, м", 10), ("z_design", "Отметка оси дороги, м", 15),
         ("z_ground", "Отметка рельефа, м", 15), ("dist", "Расстояние, м", 10), ("plan", "Пикет, элементы плана, километры", 20)]
FORM5 = [r for r in FORM6 if r[0] in ("moisture", "type_l", "type_r", "slope", "z_design", "z_ground", "dist", "plan")]

# Основные и производные форматы ГОСТ 2.301: высота -> ширины
FORMATS = {297: [420, 630, 841, 1051, 1261, 1471, 1682, 1892],
           420: [594, 891, 1189, 1486, 1783, 2080],
           594: [841, 1261, 1682, 2102], 841: [1189, 1783, 2378]}

LAYERS = {  # имя: (цвет, вес линии 1/100 мм, тип линии)
    "ПП_Проектная": (1, 70, "CONTINUOUS"), "ПП_Земля": (7, 25, "CONTINUOUS"),
    "ПП_Ординаты": (8, 18, "CONTINUOUS"), "ПП_Ординаты_проект": (7, 50, "CONTINUOUS"),
    "ПП_Сетка": (7, 50, "CONTINUOUS"), "ПП_Сетка_тонкая": (7, 25, "CONTINUOUS"),
    "ПП_План_трассы": (7, 50, "CONTINUOUS"),
    "ПП_Текст": (7, 25, "CONTINUOUS"), "ПП_Рабочие_отметки": (5, 25, "CONTINUOUS"),
    "ПП_Сооружения": (6, 35, "DASHED"), "ПП_Выноски": (7, 18, "CONTINUOUS"),
    "ПП_Грунты": (32, 25, "CONTINUOUS"), "ПП_УГВ": (5, 25, "DASHED"),
    "ПП_Рамка": (7, 50, "CONTINUOUS"), "ПП_Рамка_тонкая": (7, 25, "CONTINUOUS"),
}


def text_w(s: str, h: float) -> float:
    return len(s) * h * 0.88 * WF + 0.4


def spread(xs: list[float], gap: float, lo: float, hi: float) -> list[float]:
    """Раздвигает подписи до шага gap с наименьшим смещением, не выходя за [lo, hi]."""
    if not xs:
        return []
    gap = min(gap, (hi - lo) / max(1, len(xs) - 1)) if len(xs) > 1 else gap
    blocks: list[list[float]] = []           # [сумма целевых начал, число]
    for i, x in enumerate(xs):
        blocks.append([x - i * gap, 1])
        while len(blocks) > 1 and blocks[-2][0] / blocks[-2][1] > blocks[-1][0] / blocks[-1][1]:
            s, n = blocks.pop()
            blocks[-1][0] += s
            blocks[-1][1] += n
    out: list[float] = []
    top = hi - (len(xs) - 1) * gap
    for s, n in blocks:
        base = min(max(s / n, lo), max(top, lo))
        out += [base + (len(out) + j) * gap for j in range(int(n))]
    return out


class Sheet:
    datum_step, org = 5, False

    def __init__(self, p: Project, a: float, b: float, no: int, total: int):
        self.p, self.a, self.b, self.no, self.total = p, a, b, no, total
        sc = p.raw.get("scales") or {}
        built = (p.raw.get("road") or {}).get("territory") == "застроенная"
        self.mh = num(sc.get("horizontal", 2000 if built else 5000), "масштаб")
        self.mv = num(sc.get("vertical", self.mh / 10), "масштаб")
        self.ms = num(sc.get("soil", 100), "масштаб")
        self.rows = FORM5 if built else FORM6
        self.warnings: list[str] = []
        self.color_pdf = False
        self.doc = ezdxf.new("R2010", setup=True)
        self.doc.header["$INSUNITS"] = 4
        self.doc.header["$LTSCALE"] = 8
        st = self.doc.styles.new(STYLE, dxfattribs={"font": "isocpeur.ttf"})
        st.dxf.width = WF
        for name, (c, lw, lt) in LAYERS.items():
            self.doc.layers.add(name, color=c, lineweight=lw, linetype=lt)
        self.m = self.doc.modelspace()

    # примитивы
    def line(self, x1, y1, x2, y2, layer):
        self.m.add_line((x1, y1), (x2, y2), dxfattribs={"layer": layer})

    def poly(self, pts, layer, close=False):
        self.m.add_lwpolyline(pts, close=close, dxfattribs={"layer": layer})

    def text(self, s, x, y, h=2.5, rot=0, al=TA.MIDDLE_CENTER, layer="ПП_Текст", fit=None):
        s = str(s)
        w = WF
        if fit and text_w(s, h) > fit:
            w = max(0.45, WF * fit / text_w(s, h))
        t = self.m.add_text(s, height=h, rotation=rot, dxfattribs={"layer": layer, "style": STYLE, "width": w})
        t.set_placement((x, y), align=al)

    def x(self, s: float) -> float:
        return self.x0 + (s - self.a) * 1000 / self.mh

    def y(self, z: float) -> float:
        return self.yb + (z - self.datum) * 1000 / self.mv

    def inside(self, s: float) -> bool:
        return self.a - 1e-6 <= s <= self.b + 1e-6

    def soil_need(self, depth, z, low, mm):
        return SOIL_GAP + depth * 1000 / self.ms + 8     # разрез может пройти и под самой низкой точкой земли

    # компоновка
    def layout(self):
        p, d = self.p, self.p.design
        self.gpts = [(self.a, p.ground.z(self.a))] + [q for q in p.ground.pts if self.a + 0.005 < q[0] < self.b - 0.005] + [(self.b, p.ground.z(self.b))]
        self.stn = [s for s in p.stations() if self.inside(s)]
        step = max(1.0, self.mh / 1000)
        n = max(2, math.ceil((self.b - self.a) / step))
        ss = sorted({self.a + (self.b - self.a) * i / n for i in range(n + 1)} | set(self.stn) | {self.a, self.b})
        self.dpts = [(s, d.z(s)) for s in ss]
        zs = [z for _, z in self.gpts] + [z for _, z in self.dpts]
        self.wells = [w for w in p.items("boreholes") if self.inside(w["s"])]
        allw = p.items("boreholes")            # пары скважин, между которыми разрез попадает на лист
        self.pairs = [(u, v) for u, v in zip(allw, allw[1:]) if u["s"] < self.b and v["s"] > self.a]
        near = {id(w): w for w in self.wells + [w for q in self.pairs for w in q]}.values()
        low = min(zs)
        for q in p.items("structures"):
            if self.inside(q["s"]) and q.get("z_bottom") is not None:
                low = min(low, num(q["z_bottom"], "лоток"))
        for q in p.items("utilities"):
            if self.inside(q["s"]) and q.get("z") is not None and q.get("position") == "под":
                low = min(low, num(q["z"], "коммуникация"))
        mm = 1000 / self.mv
        need = 8.0
        for w in near:
            depth = max([num(l["bottom"], "подошва слоя") for l in w.get("layers") or []] or [0])
            need = max(need, self.soil_need(depth, p.ground.z(w["s"]), low, mm))
        self.datum = math.floor((low - need / mm) / self.datum_step) * self.datum_step
        body = (max(zs) - self.datum) * mm
        self.zmax = max(zs)
        self.table_h = sum(r[2] for r in self.rows)
        flags = self.headroom() if self.org else 48 if any(self.inside(q["s"]) for k in ("structures", "utilities", "benchmarks", "plan_marks") for q in p.items(k)) else 22
        width = (self.b - self.a) * 1000 / self.mh
        need_h = 2 * FRAME + self.table_h + body + flags
        need_w = FRAME_L + SIDE + 5 + width + 3 + STAMP_W + FRAME
        best = None
        for h, ws in FORMATS.items():
            w = next((w for w in ws if w >= need_w), None)
            if h >= need_h and w and (best is None or w * h < best[0] * best[1]):
                best = (w, h)
        if not best:
            raise InputError(f"Лист {self.no}: нужно {need_w:.0f}×{need_h:.0f} мм, такого формата нет. Уменьшите "
                             "sheet_length_m или примените допускаемый масштаб")
        self.W, self.H = best
        self.x0 = FRAME_L + SIDE + 5
        self.x1 = self.x0 + width
        self.yb = FRAME + self.table_h        # верх таблицы = линия условного горизонта
        self.ytop = self.y(max(zs))

    def draw(self):
        self.layout()
        self.frame()
        self.side()
        self.profile()
        self.soils()
        self.flags()
        for key, y0, y1 in self.ry:
            getattr(self, "row_" + key)(y0, y1)
        return self.doc

    def frame(self):
        r = "ПП_Рамка"
        self.poly([(0, 0), (self.W, 0), (self.W, self.H), (0, self.H)], "ПП_Рамка_тонкая", True)
        self.poly([(FRAME_L, FRAME), (self.W - FRAME, FRAME), (self.W - FRAME, self.H - FRAME), (FRAME_L, self.H - FRAME)], r, True)
        t = self.p.raw.get("title_block") or {}
        X, Y = self.W - FRAME - STAMP_W, FRAME
        self.poly([(X, Y), (X + STAMP_W, Y), (X + STAMP_W, Y + STAMP_H), (X, Y + STAMP_H)], r, True)
        xs = [0, 10, 20, 30, 40, 55, 65]
        for k in range(1, 11):
            self.line(X, Y + 5 * k, X + 65, Y + 5 * k, r if k in (5, 6) else "ПП_Рамка_тонкая")
        for k, x in enumerate(xs[1:], 1):
            self.line(X + x, Y if x in (20, 40, 55, 65) else Y + 25, X + x, Y + STAMP_H, r)
        for k, name in enumerate(("Изм.", "Кол.уч", "Лист", "№ док.", "Подп.", "Дата")):
            self.text(name, X + (xs[k] + xs[k + 1]) / 2, Y + 27.5, 2.2, fit=xs[k + 1] - xs[k] - 1)
        for k, s in enumerate((t.get("signers") or [])[:5]):
            y = Y + 22.5 - 5 * k
            self.text(s.get("role", ""), X + 1, y, 2.2, al=TA.MIDDLE_LEFT, fit=18)
            self.text(s.get("name", ""), X + 21, y, 2.2, al=TA.MIDDLE_LEFT, fit=18)
            self.text(s.get("date", ""), X + 60, y, 2, fit=9)
        for y in (15, 30, 45):
            self.line(X + 65, Y + y, X + STAMP_W, Y + y, r)
        self.line(X + 135, Y, X + 135, Y + 30, r)
        self.line(X + 135, Y + 25, X + STAMP_W, Y + 25, r)
        for x in (150, 165):
            self.line(X + x, Y + 15, X + x, Y + 30, r)
        for x, h, v in ((142.5, "Стадия", t.get("stage", "Р")), (157.5, "Лист", t.get("first_sheet", 1) + self.no - 1),
                        (175, "Листов", t.get("sheets", self.total) if self.no == 1 else "")):
            self.text(h, X + x, Y + 27.5, 2.2)
            self.text(v, X + x, Y + 20, 3.5)
        ch = self.p.ch
        self.text(t.get("code", ""), X + 125, Y + 50, 5, fit=116)
        self.wrap(t.get("object", ""), X + 125, Y + 37.5, 116, 3.5)
        self.wrap(t.get("road", ""), X + 100, Y + 22.5, 67, 3)
        self.wrap(f"Продольный профиль {ch.format(self.a)} – {ch.format(self.b)}", X + 100, Y + 7.5, 67, 3)
        self.wrap(t.get("company", ""), X + 160, Y + 7.5, 47, 3)

    def wrap(self, s, x, y, w, h):
        lines, cur = [], ""
        for word in str(s).split():
            if cur and text_w(cur + " " + word, h) > w:
                lines.append(cur)
                cur = word
            else:
                cur = (cur + " " + word).strip()
        lines.append(cur)
        for k, ln in enumerate(lines):
            self.text(ln, x, y + ((len(lines) - 1) / 2 - k) * h * 1.5, h, fit=w)

    def side(self):
        g, X = "ПП_Сетка", FRAME_L
        self.ry, y = [], self.yb
        for key, name, h in self.rows:
            self.ry.append((key, y - h, y))
            y -= h
        pos = {k: (a, b) for k, a, b in self.ry}
        self.poly([(X, y), (X + SIDE, y), (X + SIDE, self.yb), (X, self.yb)], g, True)
        self.poly([(self.x0, y), (self.x1, y), (self.x1, self.yb), (self.x0, self.yb)], g, True)
        for key, name, h in self.rows:
            a, b = pos[key]
            xl = X if key in ("situation", "moisture", "plan") else X + 10
            if key in ("type_l", "type_r"):
                xl = X + 55
            elif key[:3] in ("dl_", "dr_"):
                xl = X + 35
            self.line(xl, a, X + SIDE, a, g)
            self.line(self.x0, a, self.x1, a, g)
            if key == "plan":
                for k, s in enumerate(("Пикет,", "элементы плана,", "километры")):
                    self.text(s, X + 25, b - 5 - 5 * k, 3, al=TA.MIDDLE_LEFT)
            else:
                self.text(name, (xl + X + SIDE) / 2, (a + b) / 2, 3, fit=X + SIDE - xl - 2)

        def group(x1, x2, top, bot, label, rot):
            t, b = pos[top][1], pos[bot][0]
            self.poly([(X + x1, b), (X + x2, b), (X + x2, t), (X + x1, t)], g, True)
            self.text(label, X + (x1 + x2) / 2, (t + b) / 2, 3, rot, fit=(t - b if rot else x2 - x1) - 2)
        group(0, 10, "type_l", "z_design", "Проектные данные", 90)
        group(0, 10, "z_ground", "dist", "Фактические данные", 90)
        group(10, 55, "type_l", "type_r", "Тип поперечного профиля", 0)
        if "dl_z" in pos:
            group(10, 35, "dl_lining", "dl_z", "Левый кювет", 0)
            group(10, 35, "dr_lining", "dr_z", "Правый кювет", 0)
        y = self.yb + 5
        if self.wells or self.pairs:
            self.text(f"М 1:{self.ms:g} – по вертикали грунты", X + 2, y, 3, al=TA.MIDDLE_LEFT)
            y += 5
        self.text(f"М 1:{self.mv:g} – по вертикали", X + 2, y, 3, al=TA.MIDDLE_LEFT)
        self.text(f"М 1:{self.mh:g} – по горизонтали", X + 2, y + 5, 3, al=TA.MIDDLE_LEFT)
        used = {l["ige"] for w in self.p.items("boreholes") for l in w.get("layers") or []}
        soils = [s for s in self.p.raw.get("soils") or [] if s["ige"] in used]
        if soils:                              # форма 8
            y0 = y + 14
            top = y0 + 10 + 8 * len(soils)
            cols = (0, 15, 30, 70)
            for x in cols:
                self.line(X + 2 + x, y0, X + 2 + x, top, g)
            for k in range(len(soils) + 1):
                self.line(X + 2, y0 + 8 * k, X + 72, y0 + 8 * k, g)
            self.line(X + 2, top, X + 72, top, g)
            for c, (h1, h2) in enumerate((("Номер", "ИГЭ"), ("Группа", "грунта"), ("Наименование", "грунта"))):
                cx = X + 2 + (cols[c] + cols[c + 1]) / 2
                self.text(h1, cx, top - 3.2, 2.5)
                self.text(h2, cx, top - 7, 2.5)
            for k, s in enumerate(soils):
                yy = top - 14 - 8 * k
                self.text(s["ige"], X + 9.5, yy, 2.5)
                self.text(s.get("group", ""), X + 24.5, yy, 2.5)
                self.text(s.get("name", ""), X + 52, yy, 2.5, fit=38)
            self.soil_top = top

    def profile(self):
        p, d = self.p, self.p.design
        self.poly([(self.x(s), self.y(z)) for s, z in self.gpts], "ПП_Земля")
        self.poly([(self.x(s), self.y(z)) for s, z in self.dpts], "ПП_Проектная")
        for s, z in self.gpts:
            self.line(self.x(s), self.yb, self.x(s), self.y(z), "ПП_Ординаты")
        self.edges = sorted({e for el in d.elements() for e in (el["a"], el["b"]) if self.inside(e)})
        for s in self.edges:
            self.line(self.x(s), self.yb, self.x(s), self.y(d.z(s)), "ПП_Ординаты_проект")
        # шкала отметок у начала профиля
        zt, mm = self.datum, 1000 / self.mv
        dz = next(v for v in (1, 2, 5, 10, 20, 50) if v * mm >= 9.9)
        top = max(z for _, z in self.gpts + self.dpts)
        xr = self.x0 - 1.5
        while zt <= top + dz:
            self.line(xr - 2, self.y(zt), xr, self.y(zt), "ПП_Выноски")
            zt += dz
        self.line(xr, self.yb, xr, self.y(zt - dz), "ПП_Выноски")
        for k in range(int((zt - self.datum) / dz)):
            zz = self.datum + k * dz
            if self.y(zz) > getattr(self, "soil_top", 0) + 3 or k == 0:
                self.text(f"{zz:.0f}", xr - 2.5, self.y(zz) + (1.8 if k == 0 else 0), 2.5, al=TA.MIDDLE_RIGHT)
        # рабочие отметки: насыпь выше проектной линии, выемка ниже
        fill, cut = [], []
        for s in self.stn:
            h = d.z(s) - p.ground.z(s)
            (fill if h >= 0 else cut).append((s, h))
        for group, sgn in ((fill, 1), (cut, -1)):
            xs = spread([self.x(s) for s, _ in group], 3.0, self.x0, self.x1)
            for (s, h), x in zip(group, xs):
                y = self.y(d.z(s)) + 2 * sgn
                self.text(fmt(abs(h)), x, y, 2.5, 90, TA.MIDDLE_LEFT if sgn > 0 else TA.MIDDLE_RIGHT, "ПП_Рабочие_отметки")

    def soils(self):
        p, k = self.p, 1000 / self.ms
        if not self.wells and not self.pairs:
            return
        off = lambda s: self.y(p.ground.z(s)) - SOIL_GAP
        self.poly([(self.x(s), self.y(z) - SOIL_GAP) for s, z in self.gpts], "ПП_Грунты")
        ends = lambda w: [(l["ige"], num(l["bottom"], "подошва слоя")) for l in w.get("layers") or []]
        for w in self.wells:
            x, y0, prev = self.x(w["s"]), off(w["s"]), 0.0
            for ige, bot in ends(w):
                if bot <= prev:
                    raise InputError(f"Скважина {w.get('name', w['pk'])}: подошвы слоёв должны возрастать")
                self.poly([(x - 1, y0 - prev * k), (x + 1, y0 - prev * k), (x + 1, y0 - bot * k), (x - 1, y0 - bot * k)], "ПП_Грунты", True)
                self.text(fmt(bot), x + 1.6, y0 - bot * k + 1.6, 2.2, al=TA.MIDDLE_LEFT)
                cy = y0 - (prev + bot) / 2 * k
                cx = x - 5 if x - 9 > self.x0 else x + 14
                self.m.add_circle((cx, cy), 2.75, dxfattribs={"layer": "ПП_Грунты"})
                self.text(ige, cx, cy, 2.5, fit=4.5)
                prev = bot
            self.text(w.get("name", ""), x + 1.5, y0 + 2.5, 2.5, al=TA.MIDDLE_LEFT, layer="ПП_Грунты")
            if w.get("gwl_depth") is not None:
                g = num(w["gwl_depth"], "УГВ")
                y = y0 - g * k
                self.line(x - 9, y, x + 24, y, "ПП_УГВ")
                self.text(f"УГВ {fmt(p.ground.z(w['s']) - g)}", x + 12.5, y + 1.7, 2.2, layer="ПП_УГВ")
                self.text(w.get("gwl_date", "дата?"), x + 12.5, y - 1.8, 2.2, layer="ПП_УГВ")
        for u, v in self.pairs:
            a, b = ends(u), ends(v)
            if [i for i, _ in a] != [i for i, _ in b]:
                self.warnings.append(f"Между скважинами {u.get('name')} и {v.get('name')} разный набор ИГЭ: границы слоёв провести вручную")
                continue
            for (_, ba), (_, bb) in zip(a, b):
                pts = []
                for s in [max(u["s"], self.a)] + [s for s, _ in self.gpts if max(u["s"], self.a) < s < min(v["s"], self.b)] + [min(v["s"], self.b)]:
                    t = (s - u["s"]) / (v["s"] - u["s"])
                    pts.append((self.x(s), off(s) - (ba + (bb - ba) * t) * k))
                self.poly(pts, "ПП_Грунты")

    def flags(self):
        p, d, items = self.p, self.p.design, []
        for q in p.items("benchmarks"):
            items.append((q["s"], f"{q['name']}  {fmt(num(q['z'], 'репер'))}", q.get("note") or p.ch.format(q["s"])))
        for q in p.items("structures"):
            items.append((q["s"], q["name"], p.ch.format(q["s"])))
        for q in p.items("utilities"):
            if q.get("position") != "под":
                items.append((q["s"], q["name"], p.ch.format(q["s"])))
        items = sorted(i for i in items if self.inside(i[0]))
        xs = spread([self.x(i[0]) for i in items], 9, self.x0 + 4, self.x1)
        base = max([self.ytop + 14] + [self.y(d.z(s)) + 14 for s in self.stn])
        for (s, a, b), x in zip(items, xs):
            self.poly([(self.x(s), self.y(d.z(s))), (self.x(s), base - 3), (x, base), (x, base + 30)], "ПП_Выноски")
            self.text(a, x - 2, base + 1, 2.5, 90, TA.MIDDLE_LEFT, fit=29)
            self.text(b, x + 2, base + 1, 2.5, 90, TA.MIDDLE_LEFT, fit=29)
        for q in p.items("structures"):
            if not self.inside(q["s"]) or q.get("z_bottom") is None:
                continue
            x, y, zb = self.x(q["s"]), self.y(num(q["z_bottom"], "лоток")), num(q["z_bottom"], "лоток")
            if q.get("height"):
                hw = max(0.75, num(q.get("width", q["height"]), "ширина") * 500 / self.mh)
                h = num(q["height"], "высота") * 1000 / self.mv
                self.poly([(x - hw, y), (x + hw, y), (x + hw, y + h), (x - hw, y + h)], "ПП_Сооружения", True)
            self.text(f"лоток {fmt(zb)}", x + 2, y - 2, 2.2, al=TA.MIDDLE_LEFT, layer="ПП_Сооружения")
            if q.get("water_level") is not None:
                yw = self.y(num(q["water_level"], "ГВВ"))
                self.line(x - 12, yw, x + 12, yw, "ПП_УГВ")
                self.text(f"ГВВ {fmt(num(q['water_level'], 'ГВВ'))}", x + 13, yw, 2.2, al=TA.MIDDLE_LEFT, layer="ПП_УГВ")
        for q in p.items("utilities"):
            if q.get("position") == "под" and self.inside(q["s"]):
                if q.get("z") is None:
                    self.warnings.append(f"{q['name']} {q['pk']}: нет отметки, на профиле не показана")
                    continue
                x, y = self.x(q["s"]), self.y(num(q["z"], "коммуникация"))
                self.m.add_circle((x, y), 1, dxfattribs={"layer": "ПП_Выноски"})
                self.text(f"{q['name']} {fmt(num(q['z'], 'коммуникация'))}", x + 2, y, 2.2, al=TA.MIDDLE_LEFT)

    # строки таблицы
    def clip(self, key, sub=None):
        items = self.p.items(key) if sub is None else sub
        for q in items:
            a, b = max(q["a"], self.a), min(q["b"], self.b)
            if b - a > 0.005:
                yield q, a, b

    def intervals(self, y0, y1, items, name):
        for q, a, b in items:
            for s in (a, b):
                self.line(self.x(s), y0, self.x(s), y1, "ПП_Сетка_тонкая")
            if q.get(name) not in (None, ""):
                self.text(q[name], (self.x(a) + self.x(b)) / 2, (y0 + y1) / 2, 2.5, fit=self.x(b) - self.x(a) - 1)

    def _sided(self, key, side):
        whole = self.p.raw.get(key) or {}
        out = []
        for it in whole.get(side) or []:
            out.append({**it, "a": self.p.ch.parse(it["start"]), "b": self.p.ch.parse(it["end"])})
        return sorted(out, key=lambda q: q["a"])

    def row_situation(self, y0, y1):
        ym = (y0 + y1) / 2
        self.line(self.x0, ym, self.x1, ym, "ПП_План_трассы")
        for q, a, b in self.clip("situation"):
            y = y0 + 3 if q.get("side") == "справа" else y1 - 3
            for s in (a, b):
                self.line(self.x(s), ym, self.x(s), y0 if y < ym else y1, "ПП_Сетка_тонкая")
            self.text(q["name"], (self.x(a) + self.x(b)) / 2, y, 2.5, fit=self.x(b) - self.x(a) - 1)
        for q in self.p.items("crossings"):
            if self.inside(q["s"]):
                x = self.x(q["s"])
                self.line(x - 3, y0, x + 3, y1, "ПП_Сетка_тонкая")
                self.text(q["name"], x + 5, ym - 4, 2.2, al=TA.MIDDLE_LEFT)

    def row_moisture(self, y0, y1):
        self.intervals(y0, y1, self.clip("moisture"), "type")

    def row_type_l(self, y0, y1):
        self.intervals(y0, y1, self.clip("", self._sided("cross_sections", "left")), "type")

    def row_type_r(self, y0, y1):
        self.intervals(y0, y1, self.clip("", self._sided("cross_sections", "right")), "type")

    def _ditch(self, side, what, y0, y1):
        lab = []
        for q, a, b in self.clip("", self._sided("ditches", side)):
            z1, z2, L = num(q["z_start"], "дно"), num(q["z_end"], "дно"), q["b"] - q["a"]
            i = (z2 - z1) / L
            if what == "lining":
                self.intervals(y0, y1, [(q, a, b)], "lining")
            elif what == "slope":
                self.slope_cell(a, b, i, y0, y1)
            else:
                lab += [(s, z1 + i * (s - q["a"])) for s in (a, b)]
        if what == "z":
            uniq = [v for k, v in enumerate(lab) if k == 0 or abs(v[0] - lab[k - 1][0]) > 0.01 or abs(v[1] - lab[k - 1][1]) > 0.005]
            self.levels(uniq, y0, y1)

    def row_dl_lining(self, y0, y1): self._ditch("left", "lining", y0, y1)
    def row_dl_slope(self, y0, y1): self._ditch("left", "slope", y0, y1)
    def row_dl_z(self, y0, y1): self._ditch("left", "z", y0, y1)
    def row_dr_lining(self, y0, y1): self._ditch("right", "lining", y0, y1)
    def row_dr_slope(self, y0, y1): self._ditch("right", "slope", y0, y1)
    def row_dr_z(self, y0, y1): self._ditch("right", "z", y0, y1)

    def slope_cell(self, a, b, i, y0, y1):
        xa, xb = self.x(a), self.x(b)
        g = "ПП_Сетка_тонкая"
        for x in (xa, xb):
            self.line(x, y0, x, y1, g)
        up = i >= 0
        flat = abs(i) < 5e-5
        if flat:
            self.line(xa, (y0 + y1) / 2, xb, (y0 + y1) / 2, g)
        else:
            self.line(xa, y0 if up else y1, xb, y1 if up else y0, g)
        w, L = xb - xa, fmt_len(b - a)
        val = "0" if flat else f"{abs(i) * 1000:.1f}".rstrip("0").rstrip(".").replace(".", ",")
        if w < 4:
            self.warnings.append(f"Уклон {val}‰ на {L} м не помещается в графу: вынести вручную")
        elif flat:
            self.text(val, (xa + xb) / 2, y1 - 2.3, 2.5, fit=w - 1)
            self.text(L, (xa + xb) / 2, y0 + 2.3, 2.5, fit=w - 1)
        else:  # уклон над диагональю, длина под ней
            q1, q3 = xa + w * 0.27, xa + w * 0.73
            self.text(val, q1 if up else q3, y1 - 2.3, 2.5, fit=w * 0.45)
            self.text(L, q3 if up else q1, y0 + 2.3, 2.5, fit=w * 0.45)

    def row_slope(self, y0, y1):
        ch, g = self.p.ch, "ПП_Сетка_тонкая"
        marks = []
        for el in self.p.design.elements():
            a, b = max(el["a"], self.a), min(el["b"], self.b)
            if b - a <= 0.005:
                continue
            if el["kind"] == "line":
                self.slope_cell(a, b, el["i"], y0, y1)
            else:
                c, xa, xb = el["curve"], self.x(a), self.x(b)
                w = xb - xa
                e = min(3.0, w / 4)
                edge, base = (y0, y1 - 0.8) if c.crest else (y1, y0 + 0.8)
                for x in (xa, xb):
                    self.line(x, y0, x, y1, g)
                # на границе листа незаконченную кривую не закрываем
                pts = ([(xa, edge), (xa + e, base)] if a == el["a"] else [(xa, base)])
                pts += [(xb - e, base), (xb, edge)] if b == el["b"] else [(xb, base)]
                self.poly(pts, "ПП_План_трассы")
                sh = -0.6 if c.crest else 0.6
                l, rr = xa, xb                # подпись в большей части, чтобы не легла на точку i=0
                if c.zero is not None and a < c.zero < b and w >= 30:
                    xz = self.x(c.zero)
                    l, rr = (xa, xz) if xz - xa > xb - xz else (xz, xb)
                xm, fw = (l + rr) / 2, max(3, rr - l - 5)
                self.text(f"R={c.r:g}", xm, (y0 + y1) / 2 + 1.7 + sh, 2.2, fit=fw)
                self.text(f"K={fmt_len(c.length)}", xm, (y0 + y1) / 2 - 1.7 + sh, 2.2, fit=fw)
                if w < 14:
                    self.warnings.append(f"Кривая R={c.r:g} на {ch.format(c.s)} короче 14 мм на чертеже: проверить читаемость подписи")
                if c.zero is not None and a < c.zero < b:
                    self.line(self.x(c.zero), base, self.x(c.zero), base + (-3 if c.crest else 3), g)
                    marks.append((c.zero, "z"))
            marks += [(a, "e"), (b, "e")]
        seen = set()
        for s, _ in sorted(marks):
            pk, plus = ch.split(s)
            if round(s, 2) in seen or plus < 0.05 or not self.a + 0.01 < s < self.b - 0.01:
                continue
            seen.add(round(s, 2))
            self.text(fmt_len(round(plus, 2)), self.x(s) + 1.3, (y0 + y1) / 2, 1.8, 90, fit=9)

    def levels(self, pairs, y0, y1):
        xs = spread([self.x(s) for s, _ in pairs], 3.0, self.x0 + 1.3, self.x1 - 1.3)
        for (s, z), x in zip(pairs, xs):
            self.poly([(self.x(s), y1), (self.x(s), y1 - 0.7), (x, y1 - 2)], "ПП_Выноски")
            self.text(fmt(z), x, y0 + 1, 2.5, 90, TA.MIDDLE_LEFT, fit=11.5)
        if len(xs) > 1 and min(b - a for a, b in zip(xs, xs[1:])) < 2.6:
            self.warnings.append("Отметки в таблице стоят плотнее 2,6 мм: добавить таблицу по форме 9 или взять масштаб крупнее")

    def row_z_design(self, y0, y1):
        self.levels([(s, self.p.design.z(s)) for s in self.stn], y0, y1)

    def row_z_ground(self, y0, y1):
        self.levels(self.gpts, y0, y1)     # только измеренные точки (и границы листа)
        for s in (self.a, self.b):
            if all(abs(s - q) > 0.005 for q, _ in self.p.ground.pts):
                self.warnings.append(f"Отметка рельефа на границе листа {self.p.ch.format(s)} интерполирована, а не измерена")

    def row_dist(self, y0, y1):
        ch = self.p.ch
        pks = {round(s, 3) for _, s in ch.pickets(self.a, self.b)}
        pts = sorted({round(s, 3) for s, _ in self.gpts} | pks)
        for a, b in zip(pts, pts[1:]):
            xa, xb = self.x(a), self.x(b)
            for x in (xa, xb):
                self.line(x, y0, x, y1, "ПП_Сетка_тонкая")
            if a in pks and b in pks and abs(b - a - 100) < 0.005:
                continue                    # целый пикет без плюсов не подписывают
            if b - a < 0.05:
                continue
            s, w = fmt_len(round(b - a, 2)), xb - xa
            if text_w(s, 2.5) * 0.7 < w - 0.6:
                self.text(s, (xa + xb) / 2, (y0 + y1) / 2, 2.5, fit=w - 0.6)
            elif w >= 2.4:
                self.text(s, (xa + xb) / 2, (y0 + y1) / 2, 2.2, 90, fit=9)
            else:
                self.warnings.append(f"Расстояние {s} м у {ch.format(a)} не помещается: вынести в таблицу по форме 9")
        for pk, L in ch.broken.items():
            if self.inside(ch.start(pk)):
                xa, xb = self.x(ch.start(pk)), self.x(min(ch.start(pk) + L, self.b))
                self.line(xa, y0, xb, y1, "ПП_Выноски")
                self.line(xa, y1, xb, y0, "ПП_Выноски")
                self.warnings.append(f"Неправильный пикет ПК{pk}: длина {fmt_len(L)} м, перечёркнут в графе «Расстояние»")

    def row_plan(self, y0, y1):
        p, ch = self.p, self.p.ch
        for pk, s in ch.pickets(self.a, self.b):
            x = self.x(s)
            self.line(x, y1, x, y1 - 1.5, "ПП_Сетка_тонкая")
            self.text(pk if pk % 10 == 0 or s < self.a + 100 else pk % 10, min(max(x, self.x0 + 2), self.x1 - 1.5), y1 - 3.2, 2.5)
            if pk % 10 == 0:                # указатель километра
                yc = y0 + 2.4
                self.m.add_circle((x, yc), 1.8, dxfattribs={"layer": "ПП_План_трассы"})
                self.line(x, yc + 1.8, x, yc + 4, "ПП_План_трассы")
                self.text(f"{pk // 10} км", x + 2.8, yc, 2.2, al=TA.MIDDLE_LEFT)
        ym, t = y0 + 10.5, "ПП_План_трассы"
        pos = self.a
        for q, a, b in self.clip("plan", [q for q in p.items("plan") if "a" in q]):
            if a > pos + 0.01:
                self.warnings.append(f"План: нет элемента между {ch.format(pos)} и {ch.format(a)}")
            xa, xb = self.x(a), self.x(b)
            if q.get("type") == "кривая":
                right = q.get("turn", "право").startswith("прав")
                yy = ym + (3.5 if right else -3.5)
                l1, l2 = num(q.get("L1") or q.get("L") or 0, "L"), num(q.get("L2") or q.get("L") or 0, "L")
                pts = [(self.x(max(a, q["a"])), ym if a == q["a"] else yy)]
                if a == q["a"]:
                    pts.append((self.x(min(q["a"] + l1, b)), yy))
                if b == q["b"]:
                    pts += [(self.x(max(q["b"] - l2, a)), yy), (xb, ym)]
                else:
                    pts.append((xb, yy))
                self.poly(pts, t)
                lab = [f"У={q['angle']}" if q.get("angle") else "", f"R={q['R']}", f"L={fmt_len(l1)}" if l1 else "", f"К={fmt_len(q['b'] - q['a'])}"]
                self.text("  ".join(v for v in lab if v), (xa + xb) / 2, ym + (1 if right else -1), 2.2, fit=max(5, xb - xa - 2))
            else:
                self.line(xa, ym, xb, ym, t)
                self.text(" ".join(v for v in (fmt_len(q["b"] - q["a"]), q.get("azimuth", "")) if v), (xa + xb) / 2, ym + 1.9, 2.2, fit=max(4, xb - xa - 1))
            for s in (q["a"], q["b"]):
                if self.a < s < self.b:
                    plus = ch.split(s)[1]
                    if plus > 0.05:
                        self.text(fmt_len(round(plus, 2)), self.x(s) + 1.3, y0 + 4, 1.8, 90, fit=6)
            pos = b


def sheets(p: Project) -> list[Sheet]:
    d, cls, org = p.design, Sheet, p.raw.get("style", "gost") == "org"
    if org:
        from draw_org import OrgSheet as cls
    L = (p.raw.get("scales") or {}).get("sheet_length_m")
    if not L:
        mh = (p.raw.get("scales") or {}).get("horizontal") or (1000 if org else 2000 if (p.raw.get("road") or {}).get("territory") == "застроенная" else 5000)
        L = max(100, round(mh / 1000 * 1000 / 500) * 500)   # около метра чертежа
    cuts = [d.start]
    while d.end - cuts[-1] > L * 1.15:
        pk, plus = p.ch.split(cuts[-1] + L)
        nxt = p.ch.start(pk + (plus > p.ch.length(pk) / 2))   # режем по ближайшему пикету
        if nxt <= cuts[-1]:
            raise InputError("sheet_length_m меньше пикета")
        cuts.append(nxt)
    cuts.append(d.end)
    return [cls(p, a, b, k + 1, len(cuts) - 1) for k, (a, b) in enumerate(zip(cuts, cuts[1:]))]
