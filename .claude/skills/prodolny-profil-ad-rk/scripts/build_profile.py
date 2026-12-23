#!/usr/bin/env python3
"""Продольный профиль АД по нормам РК: проверка, DXF, PDF, ведомости.

  python build_profile.py project.json -o out          всё сразу
  python build_profile.py project.json --check-only    только проверка (для подбора проектной линии)
Код выхода: 0 — готово, 1 — есть НАРУШЕНИЯ, 2 — ошибка исходных данных.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from profile_core import InputError, check, fmt, load_project  # noqa: E402


def report_md(p, findings, warnings) -> str:
    d, ch = p.design, p.ch
    out = [f"# Проверка продольного профиля\n\nКатегория {p.category}, участки: {p.terrain}, расчётная скорость {p.speed} км/ч.",
           f"Участок {ch.format(d.start)} – {ch.format(d.end)}, длина {fmt(d.end - d.start)} м.", f"Нормы: {p.norms['_source']}.\n"]
    for level in ("НАРУШЕНИЕ", "ЗАМЕЧАНИЕ", "НЕ ПРОВЕРЕНО"):
        rows = [f for f in findings if f.level == level]
        out.append(f"## {level}: {len(rows)}\n")
        if rows:
            out += ["| Где | Что | Пункт |", "|---|---|---|"] + [f"| {f.where} | {f.text} | {f.clause} |" for f in rows] + [""]
    if warnings:
        out += ["## Доработать на чертеже вручную\n"] + [f"- {w}" for w in dict.fromkeys(warnings)]
    return "\n".join(out) + "\n"


def write_xlsx(p, findings, path):
    from openpyxl import Workbook
    from openpyxl.styles import Font
    d, ch, wb = p.design, p.ch, Workbook()
    measured = {round(s, 2) for s, _ in p.ground.pts}

    def sheet(title, head, rows):
        ws = wb.create_sheet(title)
        ws.append(head)
        for c in ws[1]:
            c.font = Font(bold=True)
        for r in rows:
            ws.append(r)
        ws.freeze_panes = "A2"
        for col in ws.columns:
            ws.column_dimensions[col[0].column_letter].width = min(70, 2 + max(len(str(c.value or "")) for c in col))
    wb.remove(wb.active)
    sheet("Отметки", ["Пикет", "Расстояние, м", "Земля, м", "Земля: источник", "Проект, м", "Рабочая, м"],
          [[ch.format(s), round(s, 2), round(p.ground.z(s), 3), "замер" if round(s, 2) in measured else "интерполяция",
            round(d.z(s), 3), round(d.z(s) - p.ground.z(s), 3)] for s in p.stations()])
    sheet("Вертикальные кривые", ["Вершина", "Отметка вершины, м", "Вид", "i1, ‰", "i2, ‰", "R, м", "T, м", "K, м", "Б, м", "Начало", "Конец", "Точка i=0", "Отметка i=0, м"],
          [[ch.format(c.s), round(c.z, 3), "выпуклая" if c.crest else "вогнутая", round(c.i1 * 1000, 2), round(c.i2 * 1000, 2), c.r,
            round(c.tangent, 2), round(c.length, 2), round(c.bisector, 3), ch.format(c.start), ch.format(c.end),
            ch.format(c.zero) if c.zero is not None else "", round(d.z(c.zero), 3) if c.zero is not None else ""] for c in d.curves])
    sheet("Проверка норм", ["Уровень", "Где", "Что", "Пункт"], [[f.level, f.where, f.text, f.clause] for f in findings])
    wb.save(path)


def write_pdf(sheets, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from ezdxf.addons.drawing import Frontend, RenderContext
    from ezdxf.addons.drawing.config import BackgroundPolicy, ColorPolicy, Configuration
    from ezdxf.addons.drawing.matplotlib import MatplotlibBackend
    from matplotlib.backends.backend_pdf import PdfPages
    cfg = Configuration(background_policy=BackgroundPolicy.WHITE,
                        color_policy=ColorPolicy.COLOR if sheets[0].color_pdf else ColorPolicy.BLACK,
                        min_lineweight=0.35, lineweight_scaling=72 / 25.4)  # мм -> пункты
    with PdfPages(path) as pdf:
        for sh in sheets:
            fig = plt.figure(figsize=(sh.W / 25.4, sh.H / 25.4))
            ax = fig.add_axes([0, 0, 1, 1])
            Frontend(RenderContext(sh.doc), MatplotlibBackend(ax), config=cfg).draw_layout(sh.m, finalize=False)
            ax.set_axis_off()
            ax.set_aspect("auto")
            ax.set_xlim(0, sh.W)
            ax.set_ylim(0, sh.H)
            pdf.savefig(fig)
            plt.close(fig)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("project")
    ap.add_argument("-o", "--out", default="out")
    ap.add_argument("--check-only", action="store_true")
    ap.add_argument("--no-pdf", action="store_true")
    a = ap.parse_args()
    try:
        p = load_project(a.project)
        findings = check(p)
        if a.check_only:
            print(report_md(p, findings, []))
        else:
            import draw
            out = Path(a.out)
            out.mkdir(parents=True, exist_ok=True)
            shs = draw.sheets(p)
            for sh in shs:
                sh.draw().saveas(out / f"profile_list{sh.no}.dxf")
            write_xlsx(p, findings, out / "vedomosti.xlsx")
            if not a.no_pdf:
                write_pdf(shs, out / "profile.pdf")
            warns = [f"Лист {sh.no}: {w}" for sh in shs for w in dict.fromkeys(sh.warnings)]
            (out / "report.md").write_text(report_md(p, findings, warns), encoding="utf-8")
            for sh in shs:
                print(f"Лист {sh.no}: {p.ch.format(sh.a)} – {p.ch.format(sh.b)}, формат {sh.H}×{sh.W} мм")
            print(f"Готово: {out.resolve()}")
    except (InputError, KeyError, FileNotFoundError) as e:
        msg = f"нет обязательного поля {e}" if isinstance(e, KeyError) else str(e)
        print(f"ОШИБКА ИСХОДНЫХ ДАННЫХ: {msg}", file=sys.stderr)
        return 2
    count = {l: sum(f.level == l for f in findings) for l in ("НАРУШЕНИЕ", "ЗАМЕЧАНИЕ", "НЕ ПРОВЕРЕНО")}
    print(", ".join(f"{k}: {v}" for k, v in count.items()))
    return 1 if count["НАРУШЕНИЕ"] else 0


if __name__ == "__main__":
    sys.exit(main())
