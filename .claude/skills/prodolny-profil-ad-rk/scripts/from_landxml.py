#!/usr/bin/env python3
"""LandXML из Civil 3D (команда LANDXMLOUT) -> заготовка project.json.

  python from_landxml.py file.xml --list
  python from_landxml.py file.xml -o project.json [--alignment ИМЯ] [--ground ИМЯ] [--design ИМЯ] [--style org]
Берёт план трассы, чёрный профиль (ProfSurf) и проектный (ProfAlign). Остальное дополнить вручную.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import xml.etree.ElementTree as ET


def tag(e):
    return e.tag.rsplit("}", 1)[-1]


def find(e, name):
    return [c for c in e.iter() if tag(c) == name]


def pick(items, name, what):
    if name:
        items = [i for i in items if i.get("name") == name]
    if len(items) != 1:
        names = ", ".join(str(i.get("name")) for i in items) or "нет"
        sys.exit(f"{what}: нужен ровно один, найдено: {names}. Укажите имя параметром")
    return items[0]


def dms(deg):
    s = round(abs(deg) * 3600)
    return f"{s // 3600}°{s % 3600 // 60:02d}'{s % 60:02d}\""


def rumb(p, q):
    """Румб по координатам LandXML: первая — север, вторая — восток."""
    dn, de = q[0] - p[0], q[1] - p[1]
    return f"{'С' if dn >= 0 else 'Ю'}{'В' if de >= 0 else 'З'} {dms(math.degrees(math.atan2(abs(de), abs(dn))))}"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("xml")
    ap.add_argument("-o", "--out", default="project.json")
    ap.add_argument("--list", action="store_true")
    for k in ("alignment", "ground", "design", "style"):
        ap.add_argument("--" + k)
    a = ap.parse_args()
    root = ET.parse(a.xml).getroot()
    als = find(root, "Alignment")
    if a.list:
        for al in als:
            print(f"Трасса «{al.get('name')}», длина {al.get('length')}, начало {al.get('staStart')}")
            for t, w in (("ProfSurf", "земля"), ("ProfAlign", "проект")):
                for p in find(al, t):
                    print(f"   {w}: «{p.get('name')}»")
        return
    al = pick(als, a.alignment, "Трасса")
    s0, warn = float(al.get("staStart", 0)), []
    if find(al, "StaEquation"):
        warn.append("в трассе есть рубленые пикеты (StaEquation): внести в broken_pickets вручную")

    def pk(s):
        s = round(s, 2)
        n = int(s // 100)
        return f"{n}+{s - n * 100:05.2f}"
    nums = lambda e: [float(v) for v in (e.text or "").split()]

    plan, s = [], s0
    geom = [g for g in al if tag(g) == "CoordGeom"]
    els = list(geom[0]) if geom else []
    k = 0
    while k < len(els):
        e, t = els[k], tag(els[k])
        pts = {tag(c): nums(c) for c in e if tag(c) in ("Start", "End", "Center", "PI")}
        if t == "Line":
            L = float(e.get("length") or math.dist(pts["Start"][:2], pts["End"][:2]))
            plan.append({"type": "прямая", "start": pk(s), "end": pk(s + L), "azimuth": rumb(pts["Start"], pts["End"])})
            s += L
        elif t in ("Curve", "Spiral"):          # переходная + круговая + переходная -> одна кривая
            a0, l1, l2, R, turn, delta = s, 0.0, 0.0, None, None, 0.0
            while k < len(els) and tag(els[k]) in ("Curve", "Spiral"):
                e, L = els[k], float(els[k].get("length"))
                if tag(e) == "Spiral":
                    if R is None:
                        l1 = L
                    else:
                        l2 = L
                    delta += abs(float(e.get("theta") or 0))
                else:
                    if R is not None:           # следом другая круговая
                        break
                    R = float(e.get("radius"))
                    delta += abs(float(e.get("delta") or math.degrees(L / R)))
                turn = "право" if e.get("rot") == "cw" else "лево"
                s += L
                k += 1
                if tag(e) == "Spiral" and R is not None:
                    break
            if R is None:
                sys.exit(f"План: переходная без круговой кривой у {pk(a0)}, внесите элемент вручную")
            c = {"type": "кривая", "name": f"Вуг.{sum(q['type'] == 'кривая' for q in plan) + 1}", "start": pk(a0), "end": pk(s),
                 "R": round(R, 2), "angle": dms(delta), "turn": turn}
            if l1 or l2:
                c.update(L1=round(l1, 2), L2=round(l2, 2))
            plan.append(c)
            continue
        else:
            warn.append(f"элемент плана {t} пропущен")
        k += 1
    kinks = []                                   # излом без кривой между двумя прямыми
    for u, v, q in zip(els, els[1:], range(len(els))):
        if tag(u) == tag(v) == "Line":
            d = []
            for e in (u, v):
                c = {tag(x): nums(x) for x in e if tag(x) in ("Start", "End")}
                d.append(math.atan2(c["End"][1] - c["Start"][1], c["End"][0] - c["Start"][0]))
            t = math.degrees((d[1] - d[0] + math.pi) % (2 * math.pi) - math.pi)
            if abs(t) > 0.01:
                at = s0 + sum(float(e.get("length") or 0) for e in els[:q + 1])
                kinks.append({"type": "угол", "pk": pk(at), "name": "ВУ", "angle": dms(t), "turn": "право" if t > 0 else "лево"})

    gr = pick(find(al, "ProfSurf"), a.ground, "Чёрный профиль")
    v = [x for e in find(gr, "PntList2D") for x in nums(e)]
    ground = [{"pk": pk(x), "z": round(z, 3)} for x, z in zip(v[::2], v[1::2])]
    ds, vertices = find(al, "ProfAlign"), []
    if ds:
        for e in pick(ds, a.design, "Проектный профиль"):
            t = tag(e)
            if t not in ("PVI", "ParaCurve", "CircCurve"):
                if t not in ("Feature",):
                    warn.append(f"элемент профиля {t} пропущен")
                continue
            x, z = nums(e)[:2]
            vertices.append([x, z, float(e.get("length") or 0) if t == "ParaCurve" else 0, float(e.get("radius") or 0)])
        for i in range(1, len(vertices) - 1):    # у параболы задана длина: R = L / |i2 - i1|
            (x0, z0, *_), (x, z, L, R), (x1, z1, *_) = vertices[i - 1:i + 2]
            dl = abs((z1 - z) / (x1 - x) - (z - z0) / (x - x0))
            if L and dl:
                vertices[i][3] = L / dl
    else:
        warn.append("проектного профиля нет: design.vertices заполнить")
    out = {"style": a.style or "gost", "title_block": {}, "road": {"category": "", "terrain": "основные", "territory": "незастроенная"},
           "ground": ground, "design": {"vertices": [{"pk": pk(x), "z": round(z, 4), **({"R": round(r, 2)} if r else {})} for x, z, _, r in vertices]},
           "plan": plan + kinks}
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print(f"{a.out}: земля {len(ground)} точек, вершин {len(vertices)}, элементов плана {len(plan)}, углов без кривой {len(kinks)}")
    for w in warn:
        print("ВНИМАНИЕ:", w)
    print("Заполнить: road.category, а также скважины, сооружения, типы поперечника")


if __name__ == "__main__":
    main()
