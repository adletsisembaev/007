using System;
using System.Collections.Generic;
using System.Linq;
using Autodesk.AutoCAD.ApplicationServices;
using Autodesk.AutoCAD.DatabaseServices;
using Autodesk.AutoCAD.EditorInput;
using Autodesk.AutoCAD.Geometry;
using Autodesk.Civil.ApplicationServices;
using Autodesk.Civil.DatabaseServices;
using CivSurface = Autodesk.Civil.DatabaseServices.Surface;

namespace VedomostiRU.Reports
{
    /// <summary>Ведомости объёмов земляных работ и поверхностей.</summary>
    internal static class SurfaceReports
    {
        // =====================================================================
        //  8. Попикетная ведомость объёмов земляных работ
        // =====================================================================
        public static Report StationVolumes(Editor ed, Transaction tr)
        {
            var al = (Alignment)tr.GetObject(Pick.Alignment(ed, tr), OpenMode.ForRead);
            var eg = (CivSurface)tr.GetObject(Pick.Surface(ed, tr, "поверхность ЗЕМЛИ (существующую)"), OpenMode.ForRead);
            var fg = (CivSurface)tr.GetObject(Pick.Surface(ed, tr, "ПРОЕКТНУЮ поверхность (коридора / планировки)"), OpenMode.ForRead);
            if (eg.ObjectId == fg.ObjectId) throw new InvalidOperationException("Выбрана одна и та же поверхность.");

            string mode = "Step";
            ObjectId slgId = Pick.SampleLineGroup(ed, tr, al);
            if (!slgId.IsNull)
                mode = Pick.Keyword(ed, "Пикеты для расчёта [Шаг/Сечения]", "Sections", ("Step", "Шаг"), ("Sections", "Сечения"));

            var (from, to) = Pick.StationRange(ed, al.StartingStation, al.EndingStation);
            List<double> stations;
            if (mode == "Sections")
            {
                var slg = (SampleLineGroup)tr.GetObject(slgId, OpenMode.ForRead);
                stations = slg.GetSampleLineIds().Cast<ObjectId>()
                    .Select(id => ((SampleLine)tr.GetObject(id, OpenMode.ForRead)).Station)
                    .Where(s => s >= from - 1e-6 && s <= to + 1e-6)
                    .Distinct().OrderBy(s => s).ToList();
            }
            else
            {
                double step = Pick.Double(ed, "Шаг пикетов, м", 20, false, false, "vol_step");
                bool geom = Pick.YesNo(ed, "Добавить главные точки трассы?", false);
                stations = Geo.Stations(al, from, to, step, geom);
            }
            if (stations.Count < 2) throw new InvalidOperationException("Недостаточно пикетов для расчёта (нужно минимум 2).");

            double wl = Pick.Double(ed, "Ширина расчёта влево от оси, м", 25, false, false, "vol_wl");
            double wr = Pick.Double(ed, "Ширина расчёта вправо от оси, м", 25, false, false, "vol_wr");
            double dx = Pick.Double(ed, "Шаг интерполяции по поперечнику, м", 0.25, false, false, "vol_dx");

            var r = new Report("Попикетная ведомость объёмов земляных работ", "Объемы_по_пикетам",
                "ПК", "Расстояние, м", "Отметка\nземли\nпо оси, м", "Проектная\nотметка\nпо оси, м", "Рабочая\nотметка, м",
                "Площадь\nвыемки, м²", "Площадь\nнасыпи, м²", "Объём\nвыемки, м³", "Объём\nнасыпи, м³",
                "Выемка\nнарастающим\nитогом, м³", "Насыпь\nнарастающим\nитогом, м³")
            {
                Subtitle = $"Трасса: {al.Name}; земля: {eg.Name}; проект: {fg.Name}; ширина: {Fmt.N(wl, 1)} м влево, {Fmt.N(wr, 1)} м вправо"
            };

            int nOff = (int)Math.Ceiling((wl + wr) / dx);
            var offs = new double[nOff + 1];
            for (int k = 0; k <= nOff; k++) offs[k] = -wl + (wl + wr) * k / nOff;

            double prevS = double.NaN, prevCut = 0, prevFill = 0, sumCut = 0, sumFill = 0;
            foreach (double s in stations)
            {
                Point2d p0 = Geo.At(al, s);
                Vector2d nrm = Geo.LeftNormal(Geo.Tangent(al, s));
                var dz = new double[offs.Length];
                for (int k = 0; k < offs.Length; k++)
                {
                    Point2d p = p0 - nrm * offs[k]; // offs < 0 — слева
                    double ze = Geo.Elev(eg, p.X, p.Y);
                    double zf = double.IsNaN(ze) ? double.NaN : Geo.Elev(fg, p.X, p.Y);
                    dz[k] = (double.IsNaN(ze) || double.IsNaN(zf)) ? double.NaN : zf - ze;
                }
                var (cut, fill) = Geo.SectionAreas(offs, dz);

                double zeAxis = Geo.Elev(eg, p0.X, p0.Y), zfAxis = Geo.Elev(fg, p0.X, p0.Y);
                double h = (double.IsNaN(zeAxis) || double.IsNaN(zfAxis)) ? double.NaN : zfAxis - zeAxis;

                string vCut = "", vFill = "", dist = "";
                if (!double.IsNaN(prevS))
                {
                    double L = s - prevS;
                    double vc = (prevCut + cut) / 2 * L, vf = (prevFill + fill) / 2 * L;
                    sumCut += vc; sumFill += vf;
                    vCut = Fmt.N(vc, 1); vFill = Fmt.N(vf, 1); dist = Fmt.N(L, 2);
                }
                r.Add(Fmt.Pk(s), dist, Fmt.N(zeAxis, 2), Fmt.N(zfAxis, 2), Fmt.Signed(h, 2),
                    Fmt.N(cut, 2), Fmt.N(fill, 2), vCut, vFill, Fmt.N(sumCut, 1), Fmt.N(sumFill, 1));
                prevS = s; prevCut = cut; prevFill = fill;
            }
            r.AddTotal("Итого", Fmt.N(stations.Last() - stations.First(), 2), "", "", "", "", "", Fmt.N(sumCut, 1), Fmt.N(sumFill, 1));
            r.Notes.Add("Объёмы — методом средних площадей между соседними поперечниками.");
            r.Notes.Add("Площади — по разности проектной поверхности и поверхности земли в пределах заданной ширины.");
            return r;
        }

        // =====================================================================
        //  9. Ведомость объёмов планировки (между поверхностями, по площадкам)
        // =====================================================================
        public static void Grading(Document doc)
        {
            Editor ed = doc.Editor;
            Database db = doc.Database;
            ObjectId egId, fgId;
            List<(string name, Point3dCollection poly, double area)> areas = new List<(string, Point3dCollection, double)>();
            double kor;

            using (Transaction tr = db.TransactionManager.StartTransaction())
            {
                egId = Pick.Surface(ed, tr, "поверхность ЗЕМЛИ (существующую)");
                fgId = Pick.Surface(ed, tr, "ПРОЕКТНУЮ поверхность (планировки)");
                if (egId == fgId) throw new InvalidOperationException("Выбрана одна и та же поверхность.");

                ed.WriteMessage("\nВыберите замкнутые полилинии — границы площадок. Enter — вся площадь поверхностей.");
                List<ObjectId> plines = Pick.Many(ed, "\nВыберите границы площадок: ", true, "LWPOLYLINE", "POLYLINE");
                int n = 0;
                foreach (ObjectId id in plines)
                {
                    var c = (Autodesk.AutoCAD.DatabaseServices.Curve)tr.GetObject(id, OpenMode.ForRead);
                    List<Point2d> pts = Geo.Sample(c, 0.5);
                    if (pts.Count < 3) continue;
                    if (pts[0].GetDistanceTo(pts[pts.Count - 1]) > 1e-6) pts.Add(pts[0]);
                    var col = new Point3dCollection();
                    foreach (Point2d p in pts) col.Add(new Point3d(p.X, p.Y, 0));
                    n++;
                    areas.Add(($"Площадка {n} (слой {((Entity)c).Layer})", col, Geo.Area(pts.Take(pts.Count - 1).ToList())));
                }
                kor = Pick.Double(ed, "Коэффициент остаточного разрыхления грунта Кор", 1.0, false, false, "kor");
                tr.Commit();
            }

            // Временная поверхность для сравнения объёмов (средствами Civil 3D — точный расчёт по TIN)
            ObjectId volId;
            string egName, fgName;
            using (Transaction tr = db.TransactionManager.StartTransaction())
            {
                egName = ((CivSurface)tr.GetObject(egId, OpenMode.ForRead)).Name;
                fgName = ((CivSurface)tr.GetObject(fgId, OpenMode.ForRead)).Name;
                string tmp = "ВЕД_ВРЕМ_" + Guid.NewGuid().ToString("N").Substring(0, 8);
                volId = TinVolumeSurface.Create(tmp, egId, fgId);
                tr.Commit();
            }

            var r = new Report("Ведомость объёмов земляных работ по планировке", "Планировка",
                "№", "Площадка", "Площадь, м²", "Объём\nвыемки, м³", "Объём\nнасыпи, м³",
                "Выемка × Кор, м³", "Избыток (+) /\nнедостаток (−)\nгрунта, м³")
            { Subtitle = $"Земля: {egName}; проект: {fgName}; Кор = {Fmt.N(kor, 3)}" };

            try
            {
                using (Transaction tr = db.TransactionManager.StartTransaction())
                {
                    var vs = (TinVolumeSurface)tr.GetObject(volId, OpenMode.ForWrite);
                    double sA = 0, sC = 0, sF = 0;
                    if (areas.Count == 0)
                    {
                        VolumeSurfaceProperties vp = vs.GetVolumeProperties();
                        double c = vp.UnadjustedCutVolume, f = vp.UnadjustedFillVolume;
                        double a = double.NaN;
                        try
                        {
                            if (tr.GetObject(fgId, OpenMode.ForRead) is TinSurface tin) a = tin.GetTerrainProperties().SurfaceArea2D;
                        }
                        catch { }
                        r.Add("1", "Вся площадь", Fmt.N(a, 1), Fmt.N(c, 1), Fmt.N(f, 1), Fmt.N(c * kor, 1), Fmt.Signed(c * kor - f, 1));
                        sA = a; sC = c; sF = f;
                        r.Notes.Add("Площадь — площадь проектной поверхности в плане.");
                    }
                    else
                    {
                        int i = 0;
                        foreach (var ar in areas)
                        {
                            i++;
                            SurfaceVolumeInfo v = vs.GetBoundedVolumes(ar.poly);
                            r.Add(i.ToString(), ar.name, Fmt.N(ar.area, 1), Fmt.N(v.Cut, 1), Fmt.N(v.Fill, 1),
                                Fmt.N(v.Cut * kor, 1), Fmt.Signed(v.Cut * kor - v.Fill, 1));
                            sA += ar.area; sC += v.Cut; sF += v.Fill;
                        }
                    }
                    r.AddTotal("", "Итого", Fmt.N(sA, 1), Fmt.N(sC, 1), Fmt.N(sF, 1), Fmt.N(sC * kor, 1), Fmt.Signed(sC * kor - sF, 1));
                    vs.Erase();
                    tr.Commit();
                }
            }
            catch
            {
                // удаляем временную поверхность в любом случае
                using (Transaction tr = db.TransactionManager.StartTransaction())
                {
                    DBObject o = tr.GetObject(volId, OpenMode.ForWrite, true);
                    if (!o.IsErased) o.Erase();
                    tr.Commit();
                }
                throw;
            }
            r.Notes.Add("Объёмы рассчитаны средствами Civil 3D по TIN-поверхности сравнения (земля → проект).");
            Output.Emit(doc, r);
        }

        // =====================================================================
        //  10. Картограмма земляных масс (метод квадратов)
        // =====================================================================
        public static Report Cartogram(Editor ed, Transaction tr)
        {
            var eg = (CivSurface)tr.GetObject(Pick.Surface(ed, tr, "поверхность ЗЕМЛИ (черные отметки)"), OpenMode.ForRead);
            var fg = (CivSurface)tr.GetObject(Pick.Surface(ed, tr, "ПРОЕКТНУЮ поверхность (красные отметки)"), OpenMode.ForRead);
            double a = Pick.Double(ed, "Размер квадрата сетки, м", 20, false, false, "kart_a");

            ed.WriteMessage("\nВыберите замкнутую полилинию — границу картограммы. Enter — по границе проектной поверхности.");
            List<ObjectId> b = Pick.Many(ed, "\nВыберите границу: ", true, "LWPOLYLINE", "POLYLINE");
            List<Point2d> boundary = null;
            double x0, y0, x1, y1;
            if (b.Count > 0)
            {
                boundary = Geo.Sample(tr.GetObject(b[0], OpenMode.ForRead), 0.5);
                x0 = boundary.Min(p => p.X); y0 = boundary.Min(p => p.Y);
                x1 = boundary.Max(p => p.X); y1 = boundary.Max(p => p.Y);
            }
            else
            {
                GeneralSurfaceProperties gp = fg.GetGeneralProperties();
                x0 = gp.MinimumCoordinateX; y0 = gp.MinimumCoordinateY;
                x1 = gp.MaximumCoordinateX; y1 = gp.MaximumCoordinateY;
            }
            // привязка сетки к кратным координатам
            x0 = Math.Floor(x0 / a) * a; y0 = Math.Floor(y0 / a) * a;
            int nx = (int)Math.Ceiling((x1 - x0) / a), ny = (int)Math.Ceiling((y1 - y0) / a);
            if ((long)nx * ny > 200000) throw new InvalidOperationException("Слишком много квадратов — увеличьте размер квадрата.");
            bool draw = Pick.YesNo(ed, "Начертить сетку картограммы в чертеже?", true);

            // рабочие отметки в узлах
            var hE = new double[nx + 1, ny + 1];
            var hF = new double[nx + 1, ny + 1];
            for (int i = 0; i <= nx; i++)
                for (int j = 0; j <= ny; j++)
                {
                    double x = x0 + i * a, y = y0 + j * a;
                    hE[i, j] = Geo.Elev(eg, x, y);
                    hF[i, j] = double.IsNaN(hE[i, j]) ? double.NaN : Geo.Elev(fg, x, y);
                }

            var r = new Report("Ведомость объёмов земляных масс по картограмме", "Картограмма",
                "Квадрат\n(ряд-столбец)", "X центра", "Y центра", "Ср. отметка\nземли, м", "Ср. проектная\nотметка, м",
                "Ср. рабочая\nотметка, м", "Объём\nвыемки, м³", "Объём\nнасыпи, м³")
            { Subtitle = $"Земля: {eg.Name}; проект: {fg.Name}; квадрат {Fmt.N(a, 1)} × {Fmt.N(a, 1)} м" };

            BlockTableRecord btr = null;
            double th = a / 12.0;
            if (draw)
            {
                EnsureLayer(tr, eg.Database, "ВЕД_Картограмма", 8);
                btr = (BlockTableRecord)tr.GetObject(eg.Database.CurrentSpaceId, OpenMode.ForWrite);
            }

            double sumCut = 0, sumFill = 0;
            var drawnNodes = new HashSet<(int, int)>();
            for (int j = ny - 1; j >= 0; j--)          // ряды сверху вниз
                for (int i = 0; i < nx; i++)
                {
                    double cx = x0 + (i + 0.5) * a, cy = y0 + (j + 0.5) * a;
                    if (boundary != null && !Geo.Inside(boundary, cx, cy)) continue;
                    var corners = new[] { (i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1) };
                    if (corners.Any(c => double.IsNaN(hF[c.Item1, c.Item2]))) continue;

                    double[] h = corners.Select(c => hF[c.Item1, c.Item2] - hE[c.Item1, c.Item2]).ToArray();
                    double pos = h.Where(v => v > 0).Sum(), neg = -h.Where(v => v < 0).Sum();
                    double vf, vc;
                    if (neg == 0) { vf = a * a * pos / 4; vc = 0; }
                    else if (pos == 0) { vc = a * a * neg / 4; vf = 0; }
                    else
                    {   // переходный квадрат
                        vf = a * a * pos * pos / (4 * (pos + neg));
                        vc = a * a * neg * neg / (4 * (pos + neg));
                    }
                    sumCut += vc; sumFill += vf;

                    double me = corners.Average(c => hE[c.Item1, c.Item2]);
                    double mf = corners.Average(c => hF[c.Item1, c.Item2]);
                    string name = $"{ny - j}-{i + 1}";
                    r.Add(name, Fmt.N(cy, 2), Fmt.N(cx, 2), Fmt.N(me, 2), Fmt.N(mf, 2), Fmt.Signed(mf - me, 2), Fmt.N(vc, 1), Fmt.N(vf, 1));

                    if (draw)
                    {
                        var pl = new Polyline();
                        pl.AddVertexAt(0, new Point2d(x0 + i * a, y0 + j * a), 0, 0, 0);
                        pl.AddVertexAt(1, new Point2d(x0 + (i + 1) * a, y0 + j * a), 0, 0, 0);
                        pl.AddVertexAt(2, new Point2d(x0 + (i + 1) * a, y0 + (j + 1) * a), 0, 0, 0);
                        pl.AddVertexAt(3, new Point2d(x0 + i * a, y0 + (j + 1) * a), 0, 0, 0);
                        pl.Closed = true;
                        Add(tr, btr, pl, "ВЕД_Картограмма", 8);
                        if (vf > 0.05) AddText(tr, btr, new Point3d(cx, cy + th * 0.7, 0), "+" + Fmt.N(vf, 1), th, 1);
                        if (vc > 0.05) AddText(tr, btr, new Point3d(cx, cy - th * 0.7, 0), "−" + Fmt.N(vc, 1), th, 5);
                        foreach (var c in corners)
                        {
                            if (!drawnNodes.Add(c)) continue;
                            double hx = hF[c.Item1, c.Item2] - hE[c.Item1, c.Item2];
                            AddText(tr, btr, new Point3d(x0 + c.Item1 * a + th * 0.3, y0 + c.Item2 * a + th * 0.5, 0),
                                Fmt.Signed(hx, 2), th * 0.7, (short)(hx >= 0 ? 1 : 5), false);
                        }
                    }
                }
            r.AddTotal("Итого", "", "", "", "", "", Fmt.N(sumCut, 1), Fmt.N(sumFill, 1));
            r.Notes.Add("Объёмы по квадратам: полные — a²·Σh/4, переходные — a²·(Σh±)²/(4·Σ|h|).");
            r.Notes.Add("На картограмме: красным — насыпь (+), синим — выемка (−); в узлах — рабочие отметки.");
            return r;
        }

        private static void EnsureLayer(Transaction tr, Database db, string name, short color)
        {
            var lt = (LayerTable)tr.GetObject(db.LayerTableId, OpenMode.ForRead);
            if (lt.Has(name)) return;
            lt.UpgradeOpen();
            var l = new LayerTableRecord { Name = name, Color = Autodesk.AutoCAD.Colors.Color.FromColorIndex(Autodesk.AutoCAD.Colors.ColorMethod.ByAci, color) };
            lt.Add(l);
            tr.AddNewlyCreatedDBObject(l, true);
        }

        private static void Add(Transaction tr, BlockTableRecord btr, Entity e, string layer, short color)
        {
            e.Layer = layer;
            btr.AppendEntity(e);
            tr.AddNewlyCreatedDBObject(e, true);
        }

        private static void AddText(Transaction tr, BlockTableRecord btr, Point3d p, string text, double h, short color, bool center = true)
        {
            var t = new DBText { TextString = text, Height = h, Position = p, Layer = "ВЕД_Картограмма" };
            t.Color = Autodesk.AutoCAD.Colors.Color.FromColorIndex(Autodesk.AutoCAD.Colors.ColorMethod.ByAci, color);
            if (center)
            {
                t.HorizontalMode = TextHorizontalMode.TextCenter;
                t.VerticalMode = TextVerticalMode.TextVerticalMid;
                t.AlignmentPoint = p;
            }
            btr.AppendEntity(t);
            tr.AddNewlyCreatedDBObject(t, true);
            if (center) t.AdjustAlignment(btr.Database);
        }

        // =====================================================================
        //  11. Ведомость характеристик поверхностей
        // =====================================================================
        public static Report SurfaceStats(Editor ed, Transaction tr)
        {
            var r = new Report("Ведомость характеристик поверхностей", "Поверхности",
                "№", "Поверхность", "Тип", "Кол-во\nточек", "Кол-во\nтреугольников",
                "Отметка\nмин., м", "Отметка\nмакс., м", "Отметка\nсредняя, м",
                "Площадь\nв плане, м²", "Площадь\n3D, м²", "Выемка, м³\n(для объёмных)", "Насыпь, м³\n(для объёмных)");
            int n = 0;
            foreach (ObjectId id in CivilApplication.ActiveDocument.GetSurfaceIds())
            {
                var s = (CivSurface)tr.GetObject(id, OpenMode.ForRead);
                n++;
                string type = s is TinVolumeSurface ? "TIN-объёмная" : s is TinSurface ? "TIN" : s is GridSurface ? "Сеть (Grid)" : s.GetType().Name;
                string pts = "", tris = "", zmin = "", zmax = "", zmean = "", a2 = "", a3 = "", cut = "", fill = "";
                try
                {
                    GeneralSurfaceProperties g = s.GetGeneralProperties();
                    pts = g.NumberOfPoints.ToString(); zmin = Fmt.N(g.MinimumElevation, 2); zmax = Fmt.N(g.MaximumElevation, 2); zmean = Fmt.N(g.MeanElevation, 2);
                }
                catch { }
                try
                {
                    if (s is TinSurface tin)
                    {
                        tris = tin.GetTinProperties().NumberOfTriangles.ToString();
                        TerrainSurfaceProperties tp = tin.GetTerrainProperties();
                        a2 = Fmt.N(tp.SurfaceArea2D, 1); a3 = Fmt.N(tp.SurfaceArea3D, 1);
                    }
                    else if (s is TinVolumeSurface vs)
                    {
                        tris = vs.GetTinProperties().NumberOfTriangles.ToString();
                        VolumeSurfaceProperties vp = vs.GetVolumeProperties();
                        cut = Fmt.N(vp.UnadjustedCutVolume, 1); fill = Fmt.N(vp.UnadjustedFillVolume, 1);
                    }
                }
                catch { }
                r.Add(n.ToString(), s.Name, type, pts, tris, zmin, zmax, zmean, a2, a3, cut, fill);
            }
            return r;
        }
    }
}
