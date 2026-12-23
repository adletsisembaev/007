import copy
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import draw  # noqa: E402
from profile_core import Chainage, DesignLine, InputError, check, load_project  # noqa: E402

EX = json.loads((ROOT / "assets/example.json").read_text(encoding="utf-8"))


def make(tmp_path, **over):
    raw = copy.deepcopy(EX)
    raw.update(over)
    f = tmp_path / "p.json"
    f.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
    return load_project(f)


def flat(tmp_path, vertices, road=None, length=60, z=100, **over):
    base = {k: [] for k in ("plan", "structures", "utilities", "benchmarks", "boreholes", "control_points", "situation",
                            "crossings", "moisture")}
    base.update(cross_sections={}, ditches={}, ground=[{"pk": 0, "z": z}, {"pk": length, "z": z}],
                design={"vertices": vertices}, road={"category": "III", "terrain": "основные", **(road or {})})
    base.update(over)
    return make(tmp_path, **base)


def hits(p, level, part):
    return [f for f in check(p) if f.level == level and part in f.text + f.clause]


def test_crest_curve_geometry():
    d = DesignLine([(0, 100, 0), (500, 110, 10000), (1000, 100, 0)])   # +20 / -20 ‰
    c = d.curves[0]
    assert (round(c.length, 6), round(c.tangent, 6), round(c.bisector, 6)) == (400, 200, 2)
    assert c.zero == pytest.approx(500)
    assert d.z(500) == pytest.approx(108)
    assert d.z(300) == pytest.approx(106) and d.z(700) == pytest.approx(106)


def test_sag_curve_and_zero_point():
    d = DesignLine([(0, 100, 0), (500, 90, 8000), (1000, 95, 0)])      # -20 / +10 ‰
    c = d.curves[0]
    assert c.length == pytest.approx(240) and c.zero == pytest.approx(540)
    assert min((d.z(s / 10), s / 10) for s in range(3800, 6201))[1] == pytest.approx(540, abs=0.2)


def test_elements_cover_route_without_gaps():
    d = DesignLine([(0, 100, 0), (500, 110, 10000), (1000, 100, 8000), (1500, 104, 0)])
    e = d.elements()
    assert e[0]["a"] == 0 and e[-1]["b"] == 1500
    assert all(x["b"] == pytest.approx(y["a"]) for x, y in zip(e, e[1:]))


def test_broken_pickets_roundtrip():
    ch = Chainage([{"pk": 5, "length": 87.4}, {"pk": 9, "length": 112}])
    assert ch.parse("6+00") == pytest.approx(587.4)
    assert ch.parse("9+110") - ch.parse("9+00") == pytest.approx(110)
    assert ch.parse("10+00") == pytest.approx(999.4)
    for s in ("5+80", "6+00", "9+110", "12+34.5"):
        assert ch.parse(ch.format(ch.parse(s))) == pytest.approx(ch.parse(s), abs=0.006)
    with pytest.raises(InputError):
        ch.parse("5+90")


def test_example_has_no_violations(tmp_path):
    assert not [f for f in check(make(tmp_path)) if f.level == "НАРУШЕНИЕ"]


def test_grade_and_radius(tmp_path):
    p = flat(tmp_path, [{"pk": 0, "z": 100}, {"pk": 10, "z": 151, "R": 9000}, {"pk": 30, "z": 101}])
    assert p.speed == 100
    assert hits(p, "НАРУШЕНИЕ", "Уклон 51,0‰") and hits(p, "НАРУШЕНИЕ", "9000 м меньше 10000")


def test_curve_overlap_and_missing_radius(tmp_path):
    v = [{"pk": 0, "z": 100}, {"pk": 5, "z": 120, "R": 10000}, {"pk": 8, "z": 108, "R": 5000}, {"pk": 20, "z": 144}]
    assert hits(flat(tmp_path, v), "НАРУШЕНИЕ", "перекрываются")
    del v[1]["R"]
    assert hits(flat(tmp_path, v), "ЗАМЕЧАНИЕ", "без вертикальной кривой")


def test_mountain_long_grade(tmp_path):
    v = [{"pk": 0, "z": 1500}, {"pk": 20, "z": 1620, "R": 3000}, {"pk": 40, "z": 1640}]    # 60 ‰, 2000 м
    p = flat(tmp_path, v, {"terrain": "горная"}, z=1490)
    assert p.speed == 50 and not hits(p, "НАРУШЕНИЕ", "Затяжной")
    v[1] = {"pk": 23, "z": 1638, "R": 3000}
    assert hits(flat(tmp_path, v, {"terrain": "горная"}, z=1490), "НАРУШЕНИЕ", "предел 2200")


def test_extra_lane_and_grade_reduction(tmp_path):
    v = [{"pk": 0, "z": 100}, {"pk": 6, "z": 127, "R": 10000}, {"pk": 30, "z": 127}]
    assert hits(flat(tmp_path, v), "ЗАМЕЧАНИЕ", "дополнительная полоса")
    v = [{"pk": 0, "z": 100}, {"pk": 6, "z": 153}]
    p = flat(tmp_path, v, {"category": "V", "terrain": "горная"}, plan=[{"type": "кривая", "start": "1+00", "end": "1+50", "R": 45}])
    assert hits(p, "НАРУШЕНИЕ", "снижена до 85")


def test_snow_water_control(tmp_path):
    v = [{"pk": 0, "z": 100.9}, {"pk": 10, "z": 100.9}]
    p = flat(tmp_path, v, {"snow_height_5pct": 0.4, "edge_drop": 0.2, "subgrade_soil": "суглинок легкий", "climate_zone": "IV"},
             boreholes=[{"pk": 5, "layers": [], "gwl_depth": 0.3}], control_points=[{"pk": 5, "z_min": 101}])
    assert hits(p, "ЗАМЕЧАНИЕ", "незаносимая H=1,00") and hits(p, "НАРУШЕНИЕ", "УГВ на 1,20") and hits(p, "НАРУШЕНИЕ", "ниже контрольной")


def test_junction_on_crest_and_unverified_edition(tmp_path):
    v = [{"pk": 0, "z": 100}, {"pk": 10, "z": 120, "R": 10000}, {"pk": 20, "z": 100}]
    p = flat(tmp_path, v, structures=[{"pk": 10, "kind": "примыкание", "name": "Съезд"}])
    assert hits(p, "НАРУШЕНИЕ", "Примыкание") and hits(p, "НЕ ПРОВЕРЕНО", "редакции")


def test_straight_insert_table15(tmp_path):
    v = [{"pk": 0, "z": 120}, {"pk": 10, "z": 100, "R": 6000}, {"pk": 20, "z": 120}]     # Δ=40 ‰ -> 320 м
    assert len(hits(flat(tmp_path, v), "ЗАМЕЧАНИЕ", "длиннее 320 м")) == 2


@pytest.mark.parametrize("bad", ["12+", "abc", "1+200", "-1"])
def test_bad_picket(bad):
    with pytest.raises(InputError):
        Chainage().parse(bad)


def test_ground_from_csv(tmp_path):
    (tmp_path / "g.csv").write_text("ПК;Отметка\n0+00;412,3\n15+00;417,6\n", encoding="utf-8")
    assert make(tmp_path, ground="g.csv").ground.pts == [(0, 412.3), (1500, 417.6)]


def test_spread_keeps_gap_and_bounds():
    xs = draw.spread([0, 1, 1.5, 50, 99, 100], 3, 0, 100)
    assert xs[0] >= 0 and xs[-1] <= 100 and all(b - a >= 3 - 1e-9 for a, b in zip(xs, xs[1:]))


def test_forms_match_gost():
    assert sum(r[2] for r in draw.FORM6) == 180 and sum(r[2] for r in draw.FORM5) == 94


def test_drawing_multisheet(tmp_path):
    p = make(tmp_path, scales={"horizontal": 2000, "vertical": 200, "sheet_length_m": 500},
             broken_pickets=[{"pk": 3, "length": 104}])
    shs = draw.sheets(p)
    assert len(shs) == 3 and shs[0].b == shs[1].a and shs[-1].b == p.design.end
    for sh in shs:
        doc = sh.draw()
        assert not doc.audit().has_errors
        for e in sh.m.query("LWPOLYLINE"):
            assert all(-0.1 <= x <= sh.W + 0.1 and -0.1 <= y <= sh.H + 0.1 for x, y, *_ in e.get_points())
