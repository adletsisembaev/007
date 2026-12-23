"""Стиль организации ("style": "org"): листы 1:1000 / 1:100, боковик 80 мм с номерами граф.

Размеры сняты с двух выпущенных листов комплекта АД, слои взяты из шаблонов Civil 3D (ГП_Вид.Профиля.*).
"""
from __future__ import annotations

import math
import re

from ezdxf.enums import TextEntityAlignment as TA

import draw
from profile_core import fmt, num

ROWS_FULL = [("situation", "Развернутый план дороги", 20), ("moisture", "Тип местности по увлажнению", 5),
             ("type", "Тип поперечного профиля", 5),
             ("dl_lining", "Укрепление", 5), ("dl_slope", "Уклон, ‰, длина, м", 10), ("dl_z", "Отметка дна, м", 15),
             ("dr_lining", "Укрепление", 5), ("dr_slope", "Уклон, ‰, длина, м", 10), ("dr_z", "Отметка дна, м", 15),
             ("slope", "Уклон, ‰, вертикальная кривая, м", 10), ("z_design", "Отметка оси дороги, м", 15),
             ("z_ground", "Отметка земли, м", 15), ("dist", "Расстояние, м", 10), ("plan", "", 35)]
ROWS_SHORT = [r for r in ROWS_FULL if r[0][:3] not in ("dl_", "dr_")]     # без кюветов

DES, EXI, VIEW = "ГП_Вид.Профиля.Проектные.Данные", "ГП_Вид.Профиля.Существующие.Данные", "ГП_Вид.Профиля"
MAP = {"ПП_Проектная": DES, "ПП_Ординаты_проект": DES, "ПП_Рабочие_отметки": DES, "ПП_Сооружения": DES, "ПП_План_трассы": DES,
       "ПП_Земля": EXI, "ПП_Ординаты": EXI, "ПП_Грунты": EXI, "ПП_УГВ": EXI}
HATCHES = [("растит", "DOTS", 1.5, (0, 200, 0)), ("суглин", "ANSI31", 1.2, (200, 165, 80)), ("супес", "ANSI33", 1.2, (200, 165, 80)),
           ("глин", "ANSI37", 1.2, (180, 120, 60)), ("пес", "DOTS", 0.6, (200, 165, 80))]


class OrgSheet(draw.Sheet):
    datum_step, org = 1, True

    def headroom(self):
        """Сколько мм нужно над самой высокой точкой профиля: рабочие отметки, флажки, выноски."""
        p, mm = self.p, 1000 / self.mv
        need = 17.0
        for q in p.items("structures"):
            if self.inside(q["s"]) and q.get("kind") in ("примыкание", "пересечение"):
                need = max(need, 52 - (self.zmax - max(p.design.z(q["s"]), p.ground.z(q["s"]))) * mm)
        other = [q for k in ("structures", "utilities", "benchmarks") for q in p.items(k)
                 if q.get("kind") not in ("примыкание", "пересечение") and q.get("position") != "под"]
        return max(need, 48) if any(self.inside(q["s"]) for q in other) else need

    def __init__(self, p, a, b, no, total):
        super().__init__(p, a, b, no, total)
        sc = p.raw.get("scales") or {}
        self.mh = num(sc.get("horizontal", 1000), "масштаб")
        self.mv = num(sc.get("vertical", self.mh / 10), "масштаб")
        ditches = p.raw.get("ditches") or {}
        self.rows = ROWS_FULL if ditches.get("left") or ditches.get("right") else ROWS_SHORT
        self.doc.layers.add(DES, color=1, lineweight=30)
        self.doc.layers.add(EXI, color=7, lineweight=25)
        self.doc.layers.add(VIEW, color=7, lineweight=25)
        self.doc.styles.get(draw.STYLE).dxf.font = "CS_Gost2304.shx"
        self.color_pdf = True

    def draw(self):
        doc = super().draw()
        for e in self.m:
            old = e.dxf.layer
            if old == "ПП_Проектная":
                e.dxf.lineweight = 50
            if old.startswith("ПП_Рамка"):
                continue
            e.dxf.layer = MAP.get(old, VIEW if old.startswith("ПП_") else old)
        for name in draw.LAYERS:
            if not name.startswith("ПП_Рамка"):
                doc.layers.remove(name)
        return doc

    def text(self, s, *a, **k):               # десятичная точка вместо запятой
        super().text(re.sub(r"(?<=\d),(?=\d)", ".", str(s)), *a, **k)

    def frame(self):
        super().frame()
        x, y, r = draw.FRAME_L, draw.FRAME, "ПП_Рамка"
        for h, name in ((25, "Инв. N подл."), (35, "Подпись и дата"), (25, "Взам. инв. N")):
            self.poly([(x - 12, y), (x, y), (x, y + h), (x - 12, y + h)], r, True)
            self.line(x - 7, y, x - 7, y + h, r)
            self.text(name, x - 9.5, y + h / 2, 2.5, 90, fit=h - 2)
            y += h
        names = {(297, 420): "А3", (420, 594): "А2", (594, 841): "А1", (841, 1189): "А0"}
        base = {297: ("А4", 210), 420: ("А3", 297), 594: ("А2", 420), 841: ("А1", 594)}[self.H]
        f = names.get((self.H, self.W)) or f"{base[0]}х{round(self.W / base[1])}"
        self.text(f"Формат {f}", self.W - 5, 2.5, 2.5, al=TA.MIDDLE_RIGHT)

    # боковик
    def side(self):
        g, X = "ПП_Сетка", draw.FRAME_L
        W = draw.SIDE
        self.ry, y = [], self.yb
        for key, _, h in self.rows:
            self.ry.append((key, y - h, y))
            y -= h
        pos = {k: (a, b) for k, a, b in self.ry}
        self.poly([(X, y), (self.x1, y), (self.x1, self.yb), (X, self.yb)], g, True)
        self.line(X + W, y, X + W, self.yb, g)
        self.line(X + W + 5, y, X + W + 5, self.yb, g)
        for n, (key, name, h) in enumerate(self.rows, 1):
            a, b = pos[key]
            xl = X if key in ("situation", "moisture", "plan") else X + (35 if key[:3] in ("dl_", "dr_") else 10)
            self.line(xl, a, self.x1, a, g)
            self.text(n, X + W + 2.5, (a + b) / 2, 2.5, fit=4)
            if key == "plan":
                for t, dy in (("Пикет", 11), ("Элементы плана", 17), ("Километры", 23)):
                    self.text(t, X + W / 2, b - dy, 2.5)
            else:
                self.text(name, (xl + X + W) / 2, (a + b) / 2, 2.5, fit=X + W - xl - 2)

        def group(x1, x2, top, bot, l1, l2, rot):
            t, b = pos[top][1], pos[bot][0]
            self.poly([(X + x1, b), (X + x2, b), (X + x2, t), (X + x1, t)], g, True)
            cx, cy = X + (x1 + x2) / 2, (t + b) / 2
            if rot:
                self.text(l1, cx - 2, cy, 2.5, 90, fit=t - b - 1)
                self.text(l2, cx + 2, cy, 2.5, 90, fit=t - b - 1)
            else:
                self.text(l1, cx, cy + 2, 2.5)
                self.text(l2, cx, cy - 2, 2.5)
        group(0, 10, "type", "z_design", "Проектные", "данные", 90)
        group(0, 10, "z_ground", "dist", "Фактические", "данные", 90)
        if "dl_z" in pos:
            group(10, 35, "dl_lining", "dl_z", "Левый", "кювет", 0)
            group(10, 35, "dr_lining", "dr_z", "Правый", "кювет", 0)
        y = self.yb + 45
        for s in ("Масштабы:", f"М 1:{self.mh:g} по горизонтали", f"М 1:{self.mv:g} по вертикали",
                  f"М 1:{self.ms:g} по вертикали-грунты" if self.wells or self.pairs else ""):
            self.text(s, X + 2, y, 2.5, al=TA.MIDDLE_LEFT)
            y -= 5
        self.text("Условный горизонт", X + 2, self.yb + 12, 2.5, al=TA.MIDDLE_LEFT)
        self.text(fmt(self.datum), X + 48, self.yb + 12, 2.5)
        self.poly([(X + 42, self.yb + 10), (X + 55, self.yb + 10), (X + 55, self.yb)], g)
        self.poly([(X + 52.8, self.yb + 2.5), (X + 55, self.yb), (X + 57.2, self.yb + 2.5)], g)

    # грунты: глубина подошвы слоя j на расстоянии s
    def _layers(self, w):
        return [(l["ige"], num(l["bottom"], "подошва слоя")) for l in w.get("layers") or []]

    def spans(self):
        """Участки листа, где разрез определён: (a, b, функция глубин подошв, список ИГЭ)."""
        if hasattr(self, "_spans"):
            return self._spans
        out, wells = [], self.p.items("boreholes")
        for u, v in self.pairs:
            lu, lv = self._layers(u), self._layers(v)
            if [i for i, _ in lu] != [i for i, _ in lv]:
                self.warnings.append(f"Между скважинами {u.get('name')} и {v.get('name')} разный набор ИГЭ: границы слоёв провести вручную")
                continue

            def f(s, u=u, v=v, lu=lu, lv=lv):
                t = (s - u["s"]) / (v["s"] - u["s"])
                return [a + (b - a) * t for (_, a), (_, b) in zip(lu, lv)]
            out.append((max(u["s"], self.a), min(v["s"], self.b), f, [i for i, _ in lu]))
        if self.p.raw.get("soil_extrapolate") and wells:
            for w, a, b in ((wells[0], self.a, min(wells[0]["s"], self.b)), (wells[-1], max(wells[-1]["s"], self.a), self.b)):
                if b - a > 0.01 and self._layers(w):
                    out.append((a, b, lambda s, w=w: [d for _, d in self._layers(w)], [i for i, _ in self._layers(w)]))
                    self.warnings.append(f"Грунты за скважиной {w.get('name')} продлены условно, выработок там нет")
        self._spans = out
        return out

    def ordinate(self, s, ztop, layer):
        """Ордината с разрывом на толщину разреза грунтов."""
        x, y0, y1 = self.x(s), self.yb, self.y(ztop)
        for a, b, f, _ in self.spans():
            if a - 1e-6 <= s <= b + 1e-6:
                t = self.y(self.p.ground.z(s)) - draw.SOIL_GAP
                self.line(x, y0, x, t - f(s)[-1] * 1000 / self.ms, layer)
                y0 = t
                break
        self.line(x, y0, x, y1, layer)

    def profile(self):
        p, d = self.p, self.p.design
        self.poly([(self.x(s), self.y(z)) for s, z in self.gpts], "ПП_Земля")
        self.poly([(self.x(s), self.y(z)) for s, z in self.dpts], "ПП_Проектная")
        bounds = sorted({e for el in d.elements() for e in (el["a"], el["b"]) if self.a + 0.01 < e < self.b - 0.01})
        for s, z in self.gpts:
            self.ordinate(s, max(z, d.z(s)) if s in (self.a, self.b) else z, "ПП_Ординаты")
        for s in bounds:
            self.ordinate(s, d.z(s), "ПП_Ординаты_проект")
        # чёрно-белая линейка через 10 мм
        top = max(z for _, z in self.gpts + self.dpts)
        n, step = math.ceil((self.y(top) - self.yb) / 10) + 1, 10 * self.mv / 1000
        x = self.x0 - 6
        for k in range(n):
            q = [(x, self.yb + 10 * k), (x + 1, self.yb + 10 * k), (x + 1, self.yb + 10 * k + 10), (x, self.yb + 10 * k + 10)]
            self.poly(q, "ПП_Выноски", True)
            if k % 2 == 0:
                self.m.add_solid([q[0], q[1], q[3], q[2]], dxfattribs={"layer": "ПП_Выноски"})
            if k:
                self.text(f"{self.datum + k * step:g}", x - 1.5, self.yb + 10 * k, 2.5, al=TA.MIDDLE_RIGHT)
        # рабочие отметки: все над линиями, выемка со знаком минус
        xs = draw.spread([self.x(s) for s in self.stn], 2.8, self.x0, self.x1)
        for s, x in zip(self.stn, xs):
            h = d.z(s) - p.ground.z(s)
            self.text(fmt(h), x, self.y(max(d.z(s), p.ground.z(s))) + 6, 2.5, 90, TA.MIDDLE_LEFT, "ПП_Рабочие_отметки")
        marks = p.raw.get("route_marks") or {}
        for s, key, x in ((d.start, "start", self.x0 - 2.5), (d.end, "end", self.x1 + 2.5)):
            if marks.get(key) and self.inside(s):
                self.text(f"{p.ch.format(s)} {marks[key]}", x, self.yb + 2, 2.5, 90, TA.MIDDLE_LEFT)

    def soils(self):
        p, k = self.p, 1000 / self.ms
        if not self.wells and not self.spans():
            return
        off = lambda s: self.y(p.ground.z(s)) - draw.SOIL_GAP
        info = {s["ige"]: s for s in p.raw.get("soils") or []}
        labelled = set()
        for a, b, f, iges in sorted(self.spans(), key=lambda q: q[0] - q[1]):
            ss = [a] + [s for s, _ in self.gpts if a < s < b] + [b]
            prev = [(self.x(s), off(s)) for s in ss]
            self.poly(prev, "ПП_Грунты")
            for j, ige in enumerate(iges):
                cur = [(self.x(s), off(s) - f(s)[j] * k) for s in ss]
                name = info.get(ige, {}).get("name", "")
                self.hatch(prev + cur[::-1], name)
                self.poly(cur, "ПП_Грунты")
                m = (a + b) / 2
                low = off(m) - f(m)[j] * k
                high = off(m) - (f(m)[j - 1] * k if j else 0)
                cy = (low + high) / 2
                xc = self.x(a + (b - a) * 0.25)
                yc = off(a + (b - a) * 0.25) - ((f(a + (b - a) * 0.25)[j - 1] if j else 0) + f(a + (b - a) * 0.25)[j]) / 2 * k
                if self.x(b) - self.x(a) > 25:
                    self.label_circle(ige, xc, yc)
                if ige not in labelled and name:
                    labelled.add(ige)
                    w = min(65.0, (self.x(b) - self.x(a)) * 0.45)
                    t = self.m.add_mtext(name, dxfattribs={"layer": "ПП_Грунты", "style": draw.STYLE, "char_height": 2.5, "width": w, "attachment_point": 5})
                    t.set_location((self.x(m), cy))
                    t.set_bg_color((255, 255, 255), scale=1.1)
                prev = cur
        for w in self.wells:
            x, y0, lays = self.x(w["s"]), off(w["s"]), self._layers(w)
            bot = max([b for _, b in lays] or [0]) * k
            self.poly([(x - 1, y0), (x + 1, y0), (x + 1, y0 - bot), (x - 1, y0 - bot)], "ПП_Грунты", True)
            for i in range(1, int(bot)):
                self.line(x - 1, y0 - i, x + 1, y0 - i, "ПП_Грунты")
            left = x + 12 > self.x1
            for _, b in lays:
                self.text(f"{b:.1f}", x + (-1.8 if left else 1.8), y0 - b * k - 1.8, 2.5, al=TA.MIDDLE_RIGHT if left else TA.MIDDLE_LEFT)
            self.text(w.get("name", ""), x + (-1 if left else 0), y0 + 2.5, 2.5, al=TA.MIDDLE_RIGHT if left else TA.MIDDLE_CENTER)
            if w.get("gwl_depth") is not None:
                g = num(w["gwl_depth"], "УГВ")
                self.line(x - 9, y0 - g * k, x + 24, y0 - g * k, "ПП_УГВ")
                self.text(f"УГВ {fmt(p.ground.z(w['s']) - g)}", x + 13, y0 - g * k + 1.8, 2.5)
                self.text(w.get("gwl_date", "дата?"), x + 13, y0 - g * k - 1.8, 2.5)
        self.legend(info)

    def label_circle(self, s, x, y):
        self.m.add_circle((x, y), 2, dxfattribs={"layer": "ПП_Грунты"})
        self.text(s, x, y, 2.5, fit=3.4)

    def hatch(self, pts, name):
        spec = next((h for h in HATCHES if h[0] in name.lower()), None)
        if not spec:
            if name:
                self.warnings.append(f"Нет штриховки для грунта «{name}»: добавить в draw_org.HATCHES или вручную")
            return
        h = self.m.add_hatch(dxfattribs={"layer": "ПП_Грунты"})
        h.set_pattern_fill(spec[1], scale=spec[2])
        h.rgb = spec[3]
        h.paths.add_polyline_path(pts, is_closed=True)

    def legend(self, info):
        used = [i for i in info if any(i in q[3] for q in self.spans()) or any(i == j for w in self.wells for j, _ in self._layers(w))]
        if not used:
            return
        X, y, g = self.W - draw.FRAME - draw.STAMP_W, self.H - draw.FRAME - 15, "ПП_Сетка"
        top = y
        self.text("УСЛОВНЫЕ ОБОЗНАЧЕНИЯ", X + 92.5, y + 4, 3.5)
        for x1, x2, t in ((0, 40, "ОБОЗНАЧЕНИЕ"), (40, 185, "НАИМЕНОВАНИЕ")):
            self.text(t, X + (x1 + x2) / 2, y - 5, 2.5)
        self.line(X, y, X + 185, y, g)
        y -= 10
        self.line(X, y, X + 185, y, g)
        for i in used:
            q = [(X + 12, y - 9), (X + 28, y - 9), (X + 28, y - 3), (X + 12, y - 3)]
            self.poly(q, g, True)
            self.hatch(q, info[i].get("name", ""))
            self.label_circle(i, X + 20, y - 6)
            self.text(info[i].get("name", ""), X + 43, y - 6, 2.5, al=TA.MIDDLE_LEFT, fit=139)
            y -= 12
            self.line(X, y, X + 185, y, g)
        self.poly([(X + 19, y - 13), (X + 21, y - 13), (X + 21, y - 2), (X + 19, y - 2)], g, True)
        for i in range(1, 11):
            self.line(X + 19, y - 2 - i, X + 21, y - 2 - i, g)
        self.text("Скважина. Глубина подошвы слоя, м", X + 43, y - 7.5, 2.5, al=TA.MIDDLE_LEFT)
        y -= 15
        self.line(X, y, X + 185, y, g)
        for x in (0, 40, 185):
            self.line(X + x, y, X + x, top, g)

    def flags(self):
        keep = self.p.raw.get("structures")
        junction = [q for q in self.p.items("structures") if q.get("kind") in ("примыкание", "пересечение") and self.inside(q["s"])]
        self.p.raw["structures"] = [q for q in keep or [] if q.get("kind") not in ("примыкание", "пересечение")]
        super().flags()
        self.p.raw["structures"] = keep
        for q in junction:                    # блоки ВП_Съезд… из шаблона: мачта 34 мм с флажком
            x = self.x(q["s"])
            s = q["s"]
            y = self.y(max(self.p.design.z(s), self.p.ground.z(s))) + 16
            self.line(x, y, x, y + 34, "ПП_Выноски")
            for sgn in ((-1, 1) if q["kind"] == "пересечение" else (-1,) if q.get("side", "слева") == "слева" else (1,)):
                self.poly([(x, y + 34), (x + 5 * sgn, y + 31.5), (x, y + 29)], "ПП_Выноски")
            self.text(q["name"], x - 2.2, y + 3, 2.5, 90, TA.MIDDLE_LEFT, fit=25)
            self.text(self.p.ch.format(s), x + 2.2, y + 3, 2.5, 90, TA.MIDDLE_LEFT, fit=25)

    # строки
    def row_type(self, y0, y1):
        left, right = self._sided("cross_sections", "left"), self._sided("cross_sections", "right")
        key = lambda rows: [(q["a"], q["b"], str(q["type"])) for q in rows]
        if right and key(left) != key(right):
            self.warnings.append("Типы поперечника слева и справа разные, а графа одна: показан левый")
        self.intervals(y0, y1, self.clip("", left or right), "type")

    def intervals(self, y0, y1, items, name):
        for q, a, b in items:
            for s in (a, b):
                if self.a + 0.01 < s < self.b - 0.01:
                    self.line(self.x(s), y0, self.x(s), y1, "ПП_План_трассы" if name == "lining" else "ПП_Сетка_тонкая")
            if q.get(name) not in (None, ""):
                self.text(q[name], (self.x(a) + self.x(b)) / 2, (y0 + y1) / 2, 2.5, fit=self.x(b) - self.x(a) - 1,
                          layer="ПП_План_трассы" if name == "lining" else "ПП_Текст")

    @staticmethod
    def permille(i):
        v = abs(i) * 1000
        return f"{v:.0f}" if v >= 0.95 or v < 0.05 else f"{v:.1f}"

    def slope_cell(self, a, b, i, y0, y1, ditch=True):
        xa, xb, g = self.x(a), self.x(b), "ПП_План_трассы"
        w = xb - xa
        self.line(xa, y0, xa, y1, g)
        self.line(xb, y0, xb, y1, g)
        flat = abs(i) < 5e-5
        up = i > 0
        ym = (y0 + y1) / 2
        self.line(xa, ym if flat else y0 if up else y1, xb, ym if flat else y1 if up else y0, g)
        val = f"{abs(i) * 1000:.1f}‰" if ditch else self.permille(i)
        L = f"{b - a:.2f}" if ditch else f"{b - a:.0f}"
        if w < 9:
            self.warnings.append(f"Уклон {val} на {L} м не помещается в графу: вынести вручную")
            return
        e, pad = min(w * 0.45, 14), 1 if ditch else 3.4
        self.text(val, xa + 1.2 if up or flat else xb - 1.2, y1 - 2.6, 2.5, al=TA.MIDDLE_LEFT if up or flat else TA.MIDDLE_RIGHT, layer=g, fit=e)
        self.text(L, xb - pad if up or flat else xa + pad, y0 + 2.6, 2.5, al=TA.MIDDLE_RIGHT if up or flat else TA.MIDDLE_LEFT, layer=g, fit=e)

    def row_slope(self, y0, y1):
        ch, g, ym = self.p.ch, "ПП_План_трассы", (y0 + y1) / 2
        for el in self.p.design.elements():
            a, b = max(el["a"], self.a), min(el["b"], self.b)
            if b - a <= 0.005:
                continue
            if el["kind"] == "line":
                self.slope_cell(a, b, el["i"], y0, y1, ditch=False)
                continue
            c, xa, xb = el["curve"], self.x(a), self.x(b)
            e = min(8.0, (xb - xa) / 4)
            pts = [(xa, y0 if c.i1 > 0 else y1), (xa + e, ym)] if a == el["a"] else [(xa, ym)]
            pts += [(xb - e, ym), (xb, y1 if c.i2 > 0 else y0)] if b == el["b"] else [(xb, ym)]
            self.poly(pts, g)
            for s, x, side in ((el["a"], xa, 1), (el["b"], xb, -1)):
                if self.a < s < self.b:
                    self.line(x, y0, x, y1, g)
                    self.text(f"{ch.split(s)[1]:05.2f}", x + 1.7 * side, ym, 2.2, 90, layer=g, fit=9)
            xm, wide = (xa + xb) / 2, xb - xa - 8
            self.text(f"R-{c.r:g} K-{c.length:.0f}", xm, ym + 2, 2.5, layer=g, fit=max(4, wide))
            if a < c.s < b:                    # стрелка: вершина перелома
                x = self.x(c.s)
                self.line(x, y0, x, ym, g)
                self.poly([(x - 0.9, ym - 1.7), (x, ym), (x + 0.9, ym - 1.7)], g)
                self.text(f"{ch.split(c.s)[1]:05.2f}", x + 1, y0 + 2.4, 2.5, al=TA.MIDDLE_LEFT, layer=g, fit=max(3, wide / 2))

    def levels(self, pairs, y0, y1, layer="ПП_План_трассы"):
        xs = draw.spread([self.x(s) for s, _ in pairs], 2.8, self.x0 + 1.4, self.x1 - 1.4)
        for (_, z), x in zip(pairs, xs):
            self.text(fmt(z), x, y0 + 2.5, 2.5, 90, TA.MIDDLE_LEFT, layer, fit=11.5)
        if len(xs) > 1 and min(b - a for a, b in zip(xs, xs[1:])) < 2.5:
            self.warnings.append("Отметки в таблице стоят плотнее 2,5 мм: проверить читаемость")

    def row_z_ground(self, y0, y1):
        self.levels(self.gpts, y0, y1, "ПП_Земля")
        for s in (self.a, self.b):
            if all(abs(s - q) > 0.005 for q, _ in self.p.ground.pts):
                self.warnings.append(f"Отметка земли на границе листа {self.p.ch.format(s)} интерполирована, а не измерена")

    def row_dist(self, y0, y1):
        pks = [s for _, s in self.p.ch.pickets(self.a, self.b)]
        pts = sorted({round(s, 3) for s in [s for s, _ in self.gpts] + pks})
        for a, b in zip(pts, pts[1:]):
            if b - a < 0.015:
                continue
            xa, xb, w = self.x(a), self.x(b), self.x(b) - self.x(a)
            self.line(xb, y0, xb, y1, "ПП_Сетка_тонкая")
            s = f"{b - a:.2f}"
            if w > draw.text_w(s, 2.5) * 0.75:
                self.text(s, (xa + xb) / 2, (y0 + y1) / 2, 2.5, fit=w - 0.5)
            elif w >= 2:
                self.text(s, (xa + xb) / 2, (y0 + y1) / 2, 2.5, 90, fit=9)
            else:
                self.warnings.append(f"Расстояние {s} м у {self.p.ch.format(a)} не помещается: подписать вручную")
        for pk, L in self.p.ch.broken.items():
            if self.inside(self.p.ch.start(pk)):
                self.warnings.append(f"Неправильный пикет ПК{pk}: длина {fmt(L)} м, отметить на чертеже")

    def row_plan(self, y0, y1):
        p, ch, t, ym = self.p, self.p.ch, "ПП_План_трассы", y1 - 15
        for pk, s in ch.pickets(self.a, self.b):
            if self.a + 0.5 < s < self.b - 0.5:
                self.text(pk, self.x(s), y1 - 2.6, 2.5)
            if pk % 10 == 0 and pk:
                x = self.x(s)
                self.line(x, y0, x, y0 + 5, t)
                self.m.add_circle((x, y0 + 7), 2, dxfattribs={"layer": t})
                self.text(f"{pk // 10} км", x + 3, y0 + 7, 2.5, al=TA.MIDDLE_LEFT)
        for q, a, b in self.clip("plan", [q for q in p.items("plan") if "a" in q]):
            xa, xb = self.x(a), self.x(b)
            if q.get("type") != "кривая":
                self.line(xa, ym, xb, ym, t)
                self.text(q.get("azimuth", ""), (xa + xb) / 2, ym + 2, 2.5, fit=xb - xa - 1)
                self.text(f"L-{q['b'] - q['a']:.2f}", (xa + xb) / 2, ym + (-2 if q.get("azimuth") else 2), 2.5, layer=t, fit=max(4, xb - xa - 1))
                continue
            sg = 1 if q.get("turn", "право").startswith("прав") else -1
            r = min(5.0, (xb - xa) / 2)
            arc = [(r * (1 - math.cos(u)), 5 * math.sin(u)) for u in [k * math.pi / 16 for k in range(9)]]
            pts = [(xa + dx, ym + sg * dy) for dx, dy in arc] if a == q["a"] else [(xa, ym + 5 * sg)]
            pts += [(xb - dx, ym + sg * dy) for dx, dy in arc[::-1]] if b == q["b"] else [(xb, ym + 5 * sg)]
            self.poly(pts, t)
            for s, x, side in ((q["a"], xa, -1), (q["b"], xb, 1)):
                if self.a < s < self.b:
                    self.line(x, ym, x, ym - 10 * sg, t)
                    self.text(f"{ch.split(s)[1]:05.2f}", x + 2 * side, ym - 5 * sg, 2.5, 90, layer=t)
            xm, w = (xa + xb) / 2, xb - xa
            self.text(f"{q.get('name', 'Вуг.')} α={q.get('angle', '?')} R={q['R']}", xm, ym + 2.4 * sg, 2.5, layer=t, fit=max(8, w - 4))
            el = self.curve_elements(q)
            if el:
                self.text("Т={:.2f} К={:.2f} Д={:.2f} Б={:.2f}".format(*el), xm, ym + 8 * sg, 2.5, layer=t, fit=max(30, w + 10))
        for q in p.items("plan"):
            if q.get("type") == "угол" and self.inside(q["s"]):
                x, sg = self.x(q["s"]), 1 if q.get("turn", "право").startswith("прав") else -1
                self.line(x, ym, x, ym + 10 * sg, t)
                self.poly([(x - 2, ym + 8 * sg), (x, ym + 10 * sg), (x + 2, ym + 8 * sg)], t)
                self.text(q.get("name", "ВУ"), x - 2, ym - 2.5 * sg, 2.5, al=TA.MIDDLE_RIGHT)
                self.text(q.get("angle", ""), x - 2, ym + 3.5 * sg, 2.5, al=TA.MIDDLE_RIGHT)

    def curve_elements(self, q):
        """Т, К, Д, Б круговой кривой. С переходными не считаем: нужны данные разбивки."""
        m = re.match(r"\s*(\d+)\s*°\s*(\d*)\D*(\d*)", str(q.get("angle", "")))
        if not m or q.get("L") or q.get("L1") or q.get("L2"):
            return None
        al = math.radians(int(m[1]) + int(m[2] or 0) / 60 + int(m[3] or 0) / 3600)
        R = num(q["R"], "радиус в плане")
        T, K = R * math.tan(al / 2), R * al
        if abs(K - (q["b"] - q["a"])) > 0.1:
            self.warnings.append(f"Кривая в плане {self.p.ch.format(q['a'])}: К по углу {fmt(K)} м, по пикетажу {fmt(q['b'] - q['a'])} м")
        return T, K, 2 * T - K, R * (1 / math.cos(al / 2) - 1)
