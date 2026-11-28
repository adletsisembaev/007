using System;
using System.Collections.Generic;
using System.Linq;
using Autodesk.AutoCAD.DatabaseServices;
using Autodesk.AutoCAD.EditorInput;
using Autodesk.AutoCAD.Geometry;
using Autodesk.Civil.DatabaseServices;
using CivSurface = Autodesk.Civil.DatabaseServices.Surface;

namespace VedomostiRU.Reports
{
    /// <summary>Ведомости по продольному профилю.</summary>
    internal static class ProfileReports
    {
        private static string Permille(double grade) => double.IsNaN(grade) ? "" : Fmt.Signed(grade * 1000.0, 1);

        private static double Safe(Func<double> f)
        {
            try { double v = f(); return (double.IsInfinity(v) || Math.Abs(v) > 1e9) ? double.NaN : v; }
            catch { return double.NaN; }
        }

        // =====================================================================
        //  6. Ведомость элементов проектного профиля (вертикальных кривых)
        // =====================================================================
        public static Report VerticalCurves(Editor ed, Transaction tr)
        {
            var al = (Alignment)tr.GetObject(Pick.Alignment(ed, tr), OpenMode.ForRead);
            var prof = (Profile)tr.GetObject(Pick.Profile(ed, tr, al, "проектный профиль", false, ProfileType.FG), OpenMode.ForRead);

            var r = new Report("Ведомость элементов продольного профиля", "Элементы_профиля",
                "№\nВВУ", "ПК\nВВУ", "Отметка\nВВУ, м", "Уклон\nдо, ‰", "Уклон\nпосле, ‰", "Тип\nкривой",
                "R, м", "K\n(длина), м", "T, м", "Б, м", "НВК ПК", "КВК ПК", "Расстояние\nдо след.\nВВУ, м")
            { Subtitle = $"Трасса: {al.Name}; профиль: {prof.Name}" };

            var pvis = new List<ProfilePVI>();
            foreach (ProfilePVI p in prof.PVIs) pvis.Add(p);
            pvis.Sort((a, b) => a.RawStation.CompareTo(b.RawStation));

            double sumK = 0;
            for (int i = 0; i < pvis.Count; i++)
            {
                ProfilePVI p = pvis[i];
                double gin = i == 0 ? double.NaN : Safe(() => p.GradeIn);
                double gout = i == pvis.Count - 1 ? double.NaN : Safe(() => p.GradeOut);
                string type = "", rad = "", len = "", t = "", b = "", s0 = "", s1 = "";

                ProfileEntity vc = null;
                try { vc = p.VerticalCurve; } catch { vc = null; }
                if (vc != null && vc.EntityType != ProfileEntityType.Tangent)
                {
                    double L = vc.Length;
                    sumK += L;
                    len = Fmt.N(L, 2);
                    t = Fmt.N(L / 2, 2);
                    s0 = Fmt.Pk(vc.StartStation);
                    s1 = Fmt.Pk(vc.EndStation);
                    switch (vc)
                    {
                        case ProfileCircular c:
                            type = "круговая"; rad = Fmt.N(c.Radius, 0); b = Fmt.N(Safe(() => c.M), 3);
                            break;
                        case ProfileParabolaSymmetric ps:
                            type = "парабола"; rad = Fmt.N(ps.Radius, 0); b = Fmt.N(Safe(() => ps.M), 3);
                            break;
                        default:
                            type = "несимм. парабола";
                            break;
                    }
                    // выпуклая / вогнутая по изменению уклона
                    if (!double.IsNaN(gin) && !double.IsNaN(gout))
                        type += gout < gin ? ", выпуклая" : ", вогнутая";
                }
                string dist = i < pvis.Count - 1 ? Fmt.N(pvis[i + 1].RawStation - p.RawStation, 2) : "";
                r.Add((i + 1).ToString(), Fmt.Pk(p.RawStation), Fmt.N(p.Elevation, 2), Permille(gin), Permille(gout),
                    type, rad, len, t, b, s0, s1, dist);
            }
            r.AddTotal("Итого", "", "", "", "", "", "", Fmt.N(sumK, 2));
            r.Notes.Add("Уклоны в промилле: «+» — подъём, «−» — спуск по ходу пикетажа.");
            return r;
        }

        // =====================================================================
        //  7. Попикетная ведомость отметок (земля / проект / рабочие)
        // =====================================================================
        public static Report Elevations(Editor ed, Transaction tr)
        {
            var al = (Alignment)tr.GetObject(Pick.Alignment(ed, tr), OpenMode.ForRead);
            ObjectId egId = Pick.Profile(ed, tr, al, "профиль земли", true, ProfileType.EG);
            Profile eg = egId.IsNull ? null : (Profile)tr.GetObject(egId, OpenMode.ForRead);
            CivSurface egSurf = null;
            if (eg == null)
                egSurf = (CivSurface)tr.GetObject(Pick.Surface(ed, tr, "поверхность земли"), OpenMode.ForRead);
            var fg = (Profile)tr.GetObject(Pick.Profile(ed, tr, al, "проектный профиль", false, ProfileType.FG), OpenMode.ForRead);

            var (from, to) = Pick.StationRange(ed, Math.Max(al.StartingStation, fg.StartingStation), Math.Min(al.EndingStation, fg.EndingStation));
            double step = Pick.Double(ed, "Шаг пикетов, м", 20, false, false, "otm_step");
            bool geom = Pick.YesNo(ed, "Добавить главные точки трассы и переломы профиля?", true);

            List<double> stations = Geo.Stations(al, from, to, step, geom);
            if (geom)
            {
                foreach (ProfilePVI p in fg.PVIs)
                    if (p.RawStation > from + 1e-6 && p.RawStation < to - 1e-6) stations.Add(Math.Round(p.RawStation, 4));
                stations = stations.Distinct().OrderBy(x => x).ToList();
            }

            var r = new Report("Попикетная ведомость отметок", "Отметки",
                "ПК", "Расстояние, м", "Отметка\nземли, м", "Проектная\nотметка, м", "Рабочая\nотметка, м",
                "Проектный\nуклон, ‰", "Насыпь /\nвыемка")
            { Subtitle = $"Трасса: {al.Name}; земля: {(eg != null ? eg.Name : egSurf.Name)}; проект: {fg.Name}" };

            double prev = double.NaN;
            double maxFill = 0, maxCut = 0;
            foreach (double s in stations)
            {
                double ze;
                if (eg != null) ze = Geo.Elev(eg, s);
                else { Point2d p = Geo.At(al, s); ze = Geo.Elev(egSurf, p.X, p.Y); }
                double zf = Geo.Elev(fg, s);
                double h = (double.IsNaN(ze) || double.IsNaN(zf)) ? double.NaN : zf - ze;
                double g = Safe(() => fg.GradeAt(s));
                string kind = double.IsNaN(h) ? "" : (h > 0.005 ? "насыпь" : (h < -0.005 ? "выемка" : "нулевая"));
                if (!double.IsNaN(h)) { maxFill = Math.Max(maxFill, h); maxCut = Math.Max(maxCut, -h); }
                r.Add(Fmt.Pk(s), double.IsNaN(prev) ? "" : Fmt.N(s - prev, 2), Fmt.N(ze, 2), Fmt.N(zf, 2), Fmt.Signed(h, 2), Permille(g), kind);
                prev = s;
            }
            r.Notes.Add($"Максимальная высота насыпи: {Fmt.N(maxFill, 2)} м; максимальная глубина выемки: {Fmt.N(maxCut, 2)} м.");
            r.Notes.Add("Рабочая отметка = проектная − отметка земли («+» — насыпь, «−» — выемка).");
            return r;
        }
    }
}
