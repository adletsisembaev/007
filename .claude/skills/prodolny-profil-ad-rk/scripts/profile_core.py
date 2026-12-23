"""Геометрия продольного профиля: пикетаж, земля, проектная линия, проверки норм РК.

Уклоны внутри — безразмерные (0.030), наружу — промилле. Длины и отметки — метры.
"""
from __future__ import annotations

import bisect
import csv
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

NORMS_PATH = Path(__file__).resolve().parent.parent / "assets" / "norms_rk.json"
INDUSTRIAL = "промышленная"     # подъезды к скважинам и площадкам: СП РК 3.03-122, таблиц в навыке нет
IVV = "IV-в"                    # вспомогательные дороги предприятий, подъезды к отдельным скважинам
CATEGORIES = ("I-а", "I-б", "II", "III", "IV", "V", IVV, INDUSTRIAL)
TERRAINS = ("основные", "пересеченная", "горная")
EPS = 1e-6


class InputError(ValueError):
    """Ошибка исходных данных; текст предназначен инженеру."""


def fmt(v: float, n: int = 2) -> str:
    s = f"{v:.{n}f}"
    if float(s) == 0:
        s = f"{0:.{n}f}"
    return s.replace(".", ",")


def fmt_len(v: float) -> str:
    """Длина без лишних нулей: 100; 87,4; 33,25."""
    s = f"{v:.2f}".rstrip("0").rstrip(".")
    return s.replace(".", ",")


def num(v, what: str) -> float:
    if isinstance(v, bool) or v is None or v == "":
        raise InputError(f"{what}: нет числа")
    try:
        return float(str(v).replace(",", ".").replace("\xa0", "").strip())
    except ValueError:
        raise InputError(f"{what}: «{v}» не число") from None


class Chainage:
    """Перевод ПК+ в непрерывное расстояние с учётом неправильных (рубленых) пикетов."""

    def __init__(self, broken: list[dict] | None = None):
        self.broken: dict[int, float] = {}
        for b in broken or []:
            length = num(b["length"], f"длина ПК {b['pk']}")
            if length <= 0:
                raise InputError(f"ПК {b['pk']}: длина пикета должна быть больше нуля")
            self.broken[int(b["pk"])] = length

    def length(self, pk: int) -> float:
        return self.broken.get(pk, 100.0)

    def start(self, pk: int) -> float:
        return pk * 100.0 + sum(l - 100.0 for p, l in self.broken.items() if p < pk)

    def parse(self, value) -> float:
        """'12+34,50', 'ПК12+34.5', 12 (целый пикет) -> расстояние от ПК0."""
        s = str(value).upper().replace("ПК", "").replace("PK", "").replace(" ", "").replace(",", ".")
        m = re.fullmatch(r"(\d+)(?:\+(\d+(?:\.\d+)?))?", s)
        if not m:
            raise InputError(f"Не понимаю пикет «{value}». Нужен вид 12+34.50 (или 12 для целого пикета)")
        pk, plus = int(m[1]), float(m[2] or 0)
        if plus > self.length(pk) + EPS:
            raise InputError(
                f"ПК {pk}+{plus:g}: плюс больше длины пикета ({self.length(pk):g} м). "
                "Если пикет неправильный, укажите его в broken_pickets")
        return self.start(pk) + plus

    def split(self, s: float) -> tuple[int, float]:
        pk = max(0, int(s // 100) - len(self.broken) - 2)
        while self.start(pk + 1) <= s + 0.005:
            pk += 1
        return pk, max(0.0, s - self.start(pk))

    def format(self, s: float) -> str:
        pk, plus = self.split(s)
        return f"ПК{pk}+{plus:05.2f}".replace(".", ",")

    def pickets(self, a: float, b: float) -> list[tuple[int, float]]:
        pk, _ = self.split(a)
        out = []
        while self.start(pk) <= b + EPS:
            if self.start(pk) >= a - EPS:
                out.append((pk, self.start(pk)))
            pk += 1
        return out


class Ground:
    def __init__(self, pts: list[tuple[float, float]]):
        if len(pts) < 2:
            raise InputError("Чёрный профиль: нужно не меньше двух точек")
        for (a, _), (b, _) in zip(pts, pts[1:]):
            if b <= a + EPS:
                raise InputError(f"Чёрный профиль: точки не по возрастанию или повторяются около {a:.2f} и {b:.2f} м")
        self.pts = pts
        self._s = [p[0] for p in pts]

    def z(self, s: float) -> float:
        if s < self._s[0] - 1e-3 or s > self._s[-1] + 1e-3:
            raise InputError(f"Нет отметки земли на расстоянии {s:.2f} м: чёрный профиль не покрывает трассу")
        i = min(max(bisect.bisect_right(self._s, s) - 1, 0), len(self.pts) - 2)
        (a, za), (b, zb) = self.pts[i], self.pts[i + 1]
        return za + (zb - za) * (s - a) / (b - a)


@dataclass
class VCurve:
    s: float          # перелом (вершина)
    z: float          # отметка перелома по тангентам
    r: float
    i1: float
    i2: float

    @property
    def delta(self) -> float:
        return self.i2 - self.i1

    @property
    def crest(self) -> bool:
        return self.delta < 0

    @property
    def length(self) -> float:
        return self.r * abs(self.delta)

    @property
    def tangent(self) -> float:
        return self.length / 2

    @property
    def bisector(self) -> float:
        return self.tangent ** 2 / (2 * self.r) if self.r else 0.0

    @property
    def start(self) -> float:
        return self.s - self.tangent

    @property
    def end(self) -> float:
        return self.s + self.tangent

    @property
    def zero(self) -> float | None:
        """Точка с нулевым уклоном, если уклоны разного знака."""
        if self.r and self.i1 * self.i2 < 0:
            return self.start + self.r * abs(self.i1)
        return None


class DesignLine:
    def __init__(self, vertices: list[tuple[float, float, float]]):
        if len(vertices) < 2:
            raise InputError("Проектная линия: нужны хотя бы начало и конец")
        for a, b in zip(vertices, vertices[1:]):
            if b[0] <= a[0] + EPS:
                raise InputError("Проектная линия: вершины не по возрастанию пикетажа")
        self.v = vertices
        self.grades = [(b[1] - a[1]) / (b[0] - a[0]) for a, b in zip(vertices, vertices[1:])]
        self.curves = [VCurve(vertices[k][0], vertices[k][1], vertices[k][2], self.grades[k - 1], self.grades[k])
                       for k in range(1, len(vertices) - 1)]

    @property
    def start(self) -> float:
        return self.v[0][0]

    @property
    def end(self) -> float:
        return self.v[-1][0]

    def z(self, s: float) -> float:
        if s < self.start - 1e-3 or s > self.end + 1e-3:
            raise InputError(f"Точка {s:.2f} м вне проектной линии")
        for c in self.curves:
            if c.r and c.start - EPS <= s <= c.end + EPS:
                x = s - c.start
                z0 = c.z - c.i1 * c.tangent
                return z0 + c.i1 * x + (1 if c.delta > 0 else -1) * x * x / (2 * c.r)
        k = min(max(bisect.bisect_right([v[0] for v in self.v], s) - 1, 0), len(self.grades) - 1)
        return self.v[k][1] + self.grades[k] * (s - self.v[k][0])

    def elements(self) -> list[dict]:
        """Чередование прямых и кривых для графы «Уклон; вертикальная кривая»."""
        out, pos = [], self.start
        for k, c in enumerate(self.curves):
            if c.start > pos + 0.005:
                out.append({"kind": "line", "a": pos, "b": c.start, "i": self.grades[k]})
            if c.length > 0.005:
                out.append({"kind": "curve", "a": max(pos, c.start), "b": c.end, "curve": c})
            pos = max(pos, c.end)
        if self.end > pos + 0.005:
            out.append({"kind": "line", "a": pos, "b": self.end, "i": self.grades[-1]})
        return out


@dataclass
class Project:
    raw: dict
    ch: Chainage
    ground: Ground
    design: DesignLine
    category: str
    terrain: str
    speed: int
    base: Path
    norms: dict = field(repr=False, default_factory=dict)

    def items(self, key: str) -> list[dict]:
        """Интервальные и точечные записи с добавленными s / a / b в метрах."""
        out = []
        for it in self.raw.get(key) or []:
            d = dict(it)
            if "pk" in d:
                d["s"] = self.ch.parse(d["pk"])
            if "start" in d:
                d["a"], d["b"] = self.ch.parse(d["start"]), self.ch.parse(d["end"])
                if d["b"] <= d["a"]:
                    raise InputError(f"{key}: конец {d['end']} не дальше начала {d['start']}")
            out.append(d)
        return sorted(out, key=lambda d: d.get("s", d.get("a", 0)))

    def stations(self) -> list[float]:
        """Точки рабочих отметок: переломы земли, пикеты, переломы и границы кривых (п. 7.2 ГОСТ)."""
        pts = [s for s, _ in self.ground.pts] + [s for _, s in self.ch.pickets(self.design.start, self.design.end)]
        pts += [self.design.start, self.design.end]
        for c in self.design.curves:
            pts += [c.start, c.s, c.end]
        out: list[float] = []
        for s in sorted(p for p in pts if self.design.start - EPS <= p <= self.design.end + EPS):
            if not out or s - out[-1] > 0.01:
                out.append(s)
        return out


def _read_table(path: Path) -> list[tuple]:
    if path.suffix.lower() in (".xlsx", ".xlsm"):
        from openpyxl import load_workbook
        ws = load_workbook(path, read_only=True, data_only=True).active
        rows = [r[:2] for r in ws.iter_rows(values_only=True) if r and len(r) > 1 and r[0] is not None]
    else:
        text = path.read_text(encoding="utf-8-sig")
        sep = ";" if ";" in text else ("\t" if "\t" in text else ",")
        rows = [tuple(r[:2]) for r in csv.reader(text.splitlines(), delimiter=sep) if len(r) > 1 and r[0].strip()]
    if rows and not re.search(r"\d", str(rows[0][0])):
        rows = rows[1:]
    return rows


def load_project(path: str | Path) -> Project:
    path = Path(path)
    raw = json.loads(path.read_text(encoding="utf-8-sig"))
    norms = json.loads(NORMS_PATH.read_text(encoding="utf-8"))
    road = raw.get("road") or {}
    category, terrain = road.get("category"), road.get("terrain", "основные")
    if str(category).replace("-", "").replace(" ", "").lower() in ("ivв", "4в", "ivb", "4b"):
        category = IVV
    if category not in CATEGORIES:
        raise InputError(f"road.category: нужно одно из {', '.join(CATEGORIES)} (кириллица «а», «б»)")
    if terrain not in TERRAINS:
        raise InputError(f"road.terrain: нужно одно из {', '.join(TERRAINS)}")
    if road.get("territory", "незастроенная") not in ("незастроенная", "застроенная"):
        raise InputError("road.territory: «незастроенная» или «застроенная»")
    if category in (INDUSTRIAL, IVV) and not road.get("design_speed"):
        raise InputError("Для промышленной дороги укажите road.design_speed из задания")
    speed = road.get("design_speed") or norms["table3_design_speed"][category][TERRAINS.index(terrain)]
    if category == IVV and str(speed) not in norms["industrial_IVv"]["min_by_speed"]:
        raise InputError(f"road.design_speed {speed}: для IV-в в навыке есть 30, 40, 50, 60")
    if str(speed) not in norms["table8_geometry"]:
        raise InputError(f"road.design_speed {speed}: в таблице 8 СП такой скорости нет")
    ch = Chainage(raw.get("broken_pickets"))
    g = raw.get("ground")
    if isinstance(g, str):
        rows = _read_table(path.parent / g)
    else:
        rows = [(p["pk"], p["z"]) for p in g or []]
    ground = Ground([(ch.parse(pk), num(z, f"земля {pk}")) for pk, z in rows])
    vs = (raw.get("design") or {}).get("vertices") or []
    vertices = [(ch.parse(v["pk"]), num(v["z"], f"вершина {v['pk']}"), num(v.get("R") or 0, f"R {v['pk']}")) for v in vs]
    if any(v[2] < 0 for v in vertices):
        raise InputError("Радиус вертикальной кривой задаётся положительным; знак определяется по уклонам")
    p = Project(raw, ch, ground, DesignLine(vertices), category, terrain, int(speed), path.parent, norms)
    if p.design.start < ground.pts[0][0] - 0.01 or p.design.end > ground.pts[-1][0] + 0.01:
        raise InputError("Проектная линия выходит за пределы чёрного профиля")
    return p


# --- проверки -------------------------------------------------------------

@dataclass
class Finding:
    level: str    # НАРУШЕНИЕ / ЗАМЕЧАНИЕ / НЕ ПРОВЕРЕНО / СПРАВКА
    where: str
    text: str
    clause: str


def _interp(xs: list[float], ys: list, x: float):
    """Линейная интерполяция внутри таблицы; None вне её или рядом с прочерком."""
    for (x0, y0), (x1, y1) in zip(zip(xs, ys), list(zip(xs, ys))[1:]):
        if x0 - EPS <= x <= x1 + EPS:
            if abs(x - x0) < EPS:
                return y0
            if abs(x - x1) < EPS:
                return y1
            return None if y0 is None or y1 is None else y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return None


def _runs(d: DesignLine, lo: float) -> list[tuple[float, float, float, float]]:
    """Непрерывные участки одного знака с |i| >= lo ‰: (a, b, средний |i|, знак)."""
    out: list[list[float]] = []
    for k, i in enumerate(d.grades):
        a, b, pm = d.v[k][0], d.v[k + 1][0], abs(i) * 1000
        if pm < lo - 0.05:
            continue
        sign = 1 if i > 0 else -1
        if out and abs(out[-1][1] - a) < EPS and out[-1][3] == sign:
            r = out[-1]
            r[2] = (r[2] * (r[1] - r[0]) + pm * (b - a)) / (b - r[0])
            r[1] = b
        else:
            out.append([a, b, pm, sign])
    return [tuple(r) for r in out]


def _check_ivv(p, t, rsag_main, own, base, plan_curves, add):
    """IV-в: отступления от основных норм, которые допустимы, но требуют обоснования."""
    d, pk, b = p.design, p.ch.format, t["basic"]
    usual = max(v for k, v in t["speeds"].items())
    if p.speed > usual:
        add("ЗАМЕЧАНИЕ", "нормы", f"{p.speed} км/ч выше расчётной скорости IV-в по табл. 45 (до {usual} км/ч): скорость подтвердить заданием", "СНиП 2.05.07-91* табл. 45")
    for k, i in enumerate(d.grades):
        pm, g = abs(i) * 1000, t["grades"]
        if "i_max" not in own and g["основные"] + 0.05 < pm <= g["особо трудные"] + 0.05:
            tier = "трудных" if pm <= g["трудные"] + 0.05 else "особо трудных"
            add("ЗАМЕЧАНИЕ", f"{pk(d.v[k][0])} – {pk(d.v[k + 1][0])}", f"Уклон {fmt(pm, 1)}‰ больше основного {g['основные']}‰: допустим только в {tier} условиях, обосновать", base)
    for c in plan_curves:
        r, where = num(c["R"], "радиус в плане"), f"{pk(c['a'])} – {pk(c['b'])}"
        if "R_plan" not in own and t["min_by_speed"][str(p.speed)][0] <= r < b["R_plan"]:
            add("ЗАМЕЧАНИЕ", where, f"Радиус в плане {r:g} м меньше основного {b['R_plan']} м, но не ниже минимума для {p.speed} км/ч: обосновать", base)
        red = [v for q, v in t["grade_reduction"].items() if r <= float(q)]
        if red:
            m = max(2, int((c["b"] - c["a"]) / 2) + 1)
            xs = [max(d.start, c["a"]) + (min(d.end, c["b"]) - max(d.start, c["a"])) * k / m for k in range(m + 1)]
            pm = max((abs(d.z(v) - d.z(u)) / (v - u) for u, v in zip(xs, xs[1:]) if v > u), default=0) * 1000
            lim = t["grade_4x2"] - max(red)
            if pm > lim + 0.05:
                add("ЗАМЕЧАНИЕ", where, f"Уклон до {fmt(pm, 1)}‰ на кривой R={r:g} м; для автомобилей 4×2 в трудных условиях {lim}‰, проверить по расчётному автомобилю", "СНиП 2.05.07-91* табл. 52, 53")
    for c in d.curves:
        key, lim = ("R_crest", b["R_crest"]) if c.crest else ("R_sag", max(b["R_sag"], rsag_main))
        low = t["min_by_speed"][str(p.speed)][1 if c.crest else 3]
        if c.r and key not in own and low <= c.r < lim:
            add("ЗАМЕЧАНИЕ", pk(c.s), f"Радиус {'выпуклой' if c.crest else 'вогнутой'} кривой {c.r:g} м меньше основного {lim} м: обосновать", base)


def check(p: Project) -> list[Finding]:
    n, d, F = p.norms, p.design, []
    imax, _, _, rplan, rplan_m, rcrest, rsag, rsag_m = n["table8_geometry"][str(p.speed)]
    mountain = p.terrain == "горная"
    if mountain:
        rplan, rsag = rplan_m, rsag_m
    own = (p.raw.get("road") or {}).get("limits") or {}
    imax, rplan = own.get("i_max", imax), own.get("R_plan", rplan)
    rcrest, rsag = own.get("R_crest", rcrest), own.get("R_sag", rsag)
    base = own.get("source", "СП РК 3.03-101 табл. 8")
    ivv = p.category == IVV
    if ivv:                                  # не ниже табл. 51 — обязательно, ниже табл. 50 — обосновать
        t = n["industrial_IVv"]
        rp, rc, rs, rs_hard = t["min_by_speed"][str(p.speed)]
        imax, rplan = own.get("i_max", t["grades"]["особо трудные"]), own.get("R_plan", rp)
        rcrest, rsag = own.get("R_crest", rc), own.get("R_sag", rs_hard)
        base = own.get("source", "СНиП 2.05.07-91* табл. 50, 51")
    add = lambda *a: F.append(Finding(*a))
    pk = p.ch.format
    span = lambda a, b: f"{pk(a)} – {pk(b)}"
    plan_curves = [c for c in p.items("plan") if c.get("type") == "кривая"]

    if not n.get("edition_verified"):
        add("НЕ ПРОВЕРЕНО", "нормы", f"Таблицы взяты из редакции {n['edition']}; сверить с действующей", "СП РК 3.03-101-2013")

    if p.category == INDUSTRIAL and not own:
        add("НЕ ПРОВЕРЕНО", "нормы", f"Дорога промышленная: пределы условно взяты из табл. 8 СП 3.03-101 для {p.speed} км/ч. "
            "Внести пределы из СП РК 3.03-122 или задания в road.limits", "СП РК 3.03-122-2013")

    if ivv:
        add("НЕ ПРОВЕРЕНО", "нормы", "Пределы IV-в взяты из СНиП 2.05.07-91*; сверить с СП РК 3.03-122-2013", "СП РК 3.03-122-2013")
        _check_ivv(p, t, rs, own, base, plan_curves, add)

    # уклоны
    for k, i in enumerate(d.grades):
        a, b, pm = d.v[k][0], d.v[k + 1][0], abs(i) * 1000
        if pm > imax + 0.05:
            add("НАРУШЕНИЕ", span(a, b), f"Уклон {fmt(pm, 1)}‰ больше допустимого {imax}‰ при {p.speed} км/ч", base)
        for c in [] if ivv else plan_curves:
            r = num(c["R"], "радиус в плане")
            red = [v for rr, v in n["table10_grade_reduction"].items() if r <= float(rr)]
            if red and c["a"] < b and c["b"] > a and imax - max(red) + 0.05 < pm <= imax + 0.05:
                add("НАРУШЕНИЕ", span(max(a, c["a"]), min(b, c["b"])),
                    f"Уклон {fmt(pm, 1)}‰ на кривой в плане R={r:g} м; норма снижена до {imax - max(red)}‰", "СП РК 3.03-101 п. 5.2.3, табл. 10")

    for c in plan_curves:
        if num(c["R"], "радиус в плане") < rplan:
            add("НАРУШЕНИЕ", span(c["a"], c["b"]), f"Радиус в плане {c['R']} м меньше {rplan} м", base)

    # вертикальные кривые
    for c in d.curves:
        dm = abs(c.delta) * 1000
        if dm < 0.05:
            continue
        kind, rmin = ("выпуклой", rcrest) if c.crest else ("вогнутой", rsag)
        if not c.r and ivv:
            if dm >= t["break_without_curve"]:
                add("НАРУШЕНИЕ", pk(c.s), f"Перелом {fmt(dm, 1)}‰ без вертикальной кривой; она нужна от {t['break_without_curve']}‰", "СНиП 2.05.07-91* п. 5.45")
            continue
        if not c.r:
            add("ЗАМЕЧАНИЕ", pk(c.s), f"Перелом {fmt(dm, 1)}‰ без вертикальной кривой. Порога, до которого это допустимо, "
                "в разд. 5.2 СП нет: решение за инженером", "СП РК 3.03-101 разд. 5.2")
            continue
        if c.r < rmin:
            add("НАРУШЕНИЕ", pk(c.s), f"Радиус {kind} кривой {c.r:g} м меньше {rmin} м при {p.speed} км/ч", base)
        if c.start < d.start - 0.005 or c.end > d.end + 0.005:
            add("НАРУШЕНИЕ", pk(c.s), f"Кривая R={c.r:g} (T={fmt(c.tangent)}) выходит за границы трассы", "геометрия")
    turns = [q for q in p.items("plan") if q.get("type") == "угол"]
    for q in turns:
        add("ЗАМЕЧАНИЕ", pk(q["s"]), f"Угол поворота {q.get('angle', '')} без кривой в плане", base)
    for c1, c2 in zip(d.curves, d.curves[1:]):
        if c1.end > c2.start + 0.005:
            add("НАРУШЕНИЕ", span(c1.s, c2.s), f"Соседние вертикальные кривые перекрываются на {fmt(c1.end - c2.start)} м", "геометрия")

    # прямые вставки у вогнутых кривых
    group = "I-II" if p.category in ("I-а", "I-б", "II") else "III-IV" if p.category in ("III", "IV") else None
    if group:
        t = n["table15_straight_insert"]
        radii = [float(r) for r in t[group]]
        bounds = [d.start] + [x for c in d.curves for x in (c.start, c.end)] + [d.end]
        for k, c in enumerate(d.curves):
            if c.crest or not c.r:
                continue
            lim = _interp(radii, [_interp(t["_delta"], row, abs(c.delta) * 1000) for row in t[group].values()], c.r)
            if lim is None:
                continue
            for a, b in ((bounds[2 * k], bounds[2 * k + 1]), (bounds[2 * k + 2], bounds[2 * k + 3])):
                if b - a > lim + 0.5:
                    add("ЗАМЕЧАНИЕ", span(a, b), f"Прямая вставка {fmt(b - a, 0)} м у вогнутой кривой R={c.r:g} длиннее {lim:.0f} м", "СП РК 3.03-101 п. 5.3.6, табл. 15")

    # затяжные уклоны и дополнительная полоса
    if mountain:
        t = n["table11_long_grade"]
        slopes = [60, 70, 80, 90]
        for a, b, pm, _ in _runs(d, 60):
            alt = max(d.z(a), d.z(b))
            col = next((j for j, h in enumerate(t["_altitudes"]) if alt <= h), None)
            row = next((s for s in slopes if pm <= s + 0.05), None)
            lim = t[str(row)][col] if row and col is not None else None
            if lim is None:
                add("НЕ ПРОВЕРЕНО", span(a, b), f"Затяжной уклон {fmt(pm, 1)}‰ на высоте {alt:.0f} м вне таблицы 11", "СП РК 3.03-101 п. 5.2.5")
            elif b - a > lim:
                add("НАРУШЕНИЕ", span(a, b), f"Затяжной уклон {fmt(pm, 1)}‰ длиной {b - a:.0f} м; предел {lim} м "
                    f"(строка {row}‰, высота до {t['_altitudes'][col]} м)", "СП РК 3.03-101 п. 5.2.5, табл. 11")
    if p.category in ("II", "III"):
        steep = [r for r in _runs(d, 40) if r[1] - r[0] > 500]
        for a, b, pm, sg in steep + [r for r in _runs(d, 30) if r[1] - r[0] > 1000
                                     and not any(q[0] < r[1] and q[1] > r[0] for q in steep)]:
            add("ЗАМЕЧАНИЕ", span(a, b), f"Подъём {fmt(pm, 1)}‰ длиной {b - a:.0f} м ({'прямое' if sg > 0 else 'обратное'} направление): "
                "при смешанном потоке нужна дополнительная полоса", "СП РК 3.03-101 п. 5.1.1")

    # сочетание с планом
    for c in d.curves:
        if not (c.r and c.crest):
            continue
        for q in plan_curves:
            if q["a"] < c.end and q["b"] > c.start and (q["a"] > c.start - 20 or q["b"] < c.end + 20):
                add("ЗАМЕЧАНИЕ", pk(c.s), f"Кривая в плане {span(q['a'], q['b'])} должна начинаться раньше выпуклой кривой "
                    "не менее чем на 20–100 м с каждой стороны", "СП РК 3.03-101 п. 5.3.2")
        for q in p.items("structures"):
            if q.get("kind") in ("пересечение", "примыкание") and c.start <= q["s"] <= c.end:
                add("НАРУШЕНИЕ", pk(q["s"]), f"{q['kind'].capitalize()} на выпуклом переломе профиля", "СН РК 3.03-01 п. 7.1.2")

    # контрольные точки
    for q in p.items("control_points"):
        z = d.z(q["s"])
        if "z_min" in q and z < num(q["z_min"], "z_min") - 0.005:
            add("НАРУШЕНИЕ", pk(q["s"]), f"Проектная {fmt(z)} ниже контрольной {fmt(num(q['z_min'], 'z_min'))}: {q.get('reason', '')}", "задание")
        if "z_max" in q and z > num(q["z_max"], "z_max") + 0.005:
            add("НАРУШЕНИЕ", pk(q["s"]), f"Проектная {fmt(z)} выше контрольной {fmt(num(q['z_max'], 'z_max'))}: {q.get('reason', '')}", "задание")

    # снегонезаносимость
    road = p.raw.get("road") or {}
    hs, drop = road.get("snow_height_5pct"), road.get("edge_drop")
    if p.category in (INDUSTRIAL, IVV):
        add("НЕ ПРОВЕРЕНО", "вся трасса", "Снегонезаносимость: Δh для промышленной дороги не задан", "СП РК 3.03-122-2013")
    elif hs is None or drop is None:
        add("НЕ ПРОВЕРЕНО", "вся трасса", "Снегонезаносимость: нужны road.snow_height_5pct (hs, 5%) и road.edge_drop (бровка ниже оси, м)", "СП РК 3.03-101 п. 7.3.11")
    else:
        hs, drop = num(hs, "snow_height_5pct"), num(drop, "edge_drop")
        need, bad = hs + n["snow_dh"][p.category], []
        for s in p.stations():
            h = d.z(s) - p.ground.z(s) - drop
            if 0 < h < need - 0.005:
                bad.append((s, h))
        if bad:
            groups, st = [[bad[0]]], p.stations()
            for x in bad[1:]:
                (groups[-1].append(x) if st.index(x[0]) == st.index(groups[-1][-1][0]) + 1 else groups.append([x]))
            for g in groups:
                add("ЗАМЕЧАНИЕ", span(g[0][0], g[-1][0]) if len(g) > 1 else pk(g[0][0]),
                    f"Насыпь по бровке от {fmt(min(h for _, h in g))} м, незаносимая H={fmt(need)} м (для открытой местности)", "СП РК 3.03-101 п. 7.3.11")
        if hs > 1:
            add("НЕ ПРОВЕРЕНО", "вся трасса", "hs > 1 м: нужна проверка Δhsc по условию снегоочистки, формула (2)", "СП РК 3.03-101 п. 7.3.12")

    # возвышение над грунтовыми водами
    wells = [b for b in p.items("boreholes") if b.get("gwl_depth") is not None]
    sub, zone = road.get("subgrade_soil"), road.get("climate_zone")
    t23 = n["table23_above_groundwater"]
    if not p.items("boreholes"):
        add("НЕ ПРОВЕРЕНО", "вся трасса", "Возвышение над грунтовыми водами: нет скважин", "СП РК 3.03-101 табл. 23")
    elif wells and (sub not in t23 or str(sub).startswith("_") or zone not in t23["_columns"]):
        add("НЕ ПРОВЕРЕНО", "вся трасса", "Возвышение над грунтовыми водами: нужны road.subgrade_soil и road.climate_zone (III/IV/V)", "СП РК 3.03-101 табл. 23")
    else:
        for b in wells:
            if d.start <= b["s"] <= d.end:
                need = t23[sub][t23["_columns"].index(zone)]
                h = d.z(b["s"]) - (p.ground.z(b["s"]) - num(b["gwl_depth"], "gwl_depth"))
                if h < need - 0.005:
                    add("НАРУШЕНИЕ", pk(b["s"]), f"Покрытие выше УГВ на {fmt(h)} м, нужно {fmt(need)} м "
                        "(по замеренному, а не расчётному уровню)", "СП РК 3.03-101 табл. 23")

    add("НЕ ПРОВЕРЕНО", "трубы и мосты", "Отметка бровки на подходах к водопропускным сооружениям, засыпка труб", "СП РК 3.03-101 п. 7.6.4, СН РК 3.03-12")
    add("НЕ ПРОВЕРЕНО", "вся трасса", "Фактическая видимость (табл. 8) отдельным расчётом", "СП РК 3.03-101 табл. 8")
    order = {"НАРУШЕНИЕ": 0, "ЗАМЕЧАНИЕ": 1, "НЕ ПРОВЕРЕНО": 2}
    return sorted(F, key=lambda f: order[f.level])
