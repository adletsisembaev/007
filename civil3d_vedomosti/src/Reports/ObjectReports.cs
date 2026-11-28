using System;
using System.Collections.Generic;
using System.Linq;
using Autodesk.AutoCAD.DatabaseServices;
using Autodesk.AutoCAD.EditorInput;
using Autodesk.AutoCAD.Geometry;
using Autodesk.Civil.ApplicationServices;
using Autodesk.Civil.DatabaseServices;
using AcCurve = Autodesk.AutoCAD.DatabaseServices.Curve;

namespace VedomostiRU.Reports
{
    /// <summary>Ведомости по точкам, участкам, характерным линиям и трубопроводным сетям.</summary>
    internal static class ObjectReports
    {
        // =====================================================================
        //  12. Ведомость координат точек COGO
        // =====================================================================
        public static Report Points(Editor ed, Transaction tr)
        {
            string mode = Pick.Keyword(ed, "Какие точки включить [Все/Выбрать]", "All", ("All", "Все"), ("Select", "Выбрать"));
            IEnumerable<ObjectId> ids = mode == "All"
                ? CivilApplication.ActiveDocument.CogoPoints.Cast<ObjectId>()
                : Pick.Many(ed, "\nВыберите точки: ", false, "AECC_COGO_POINT");

            var pts = ids.Select(id => tr.GetObject(id, OpenMode.ForRead) as CogoPoint).Where(p => p != null)
                .OrderBy(p => p.PointNumber).ToList();
            if (pts.Count == 0) throw new InvalidOperationException("В чертеже нет точек COGO.");

            var r = new Report("Ведомость координат точек", "Точки",
                "№ точки", "Имя", "X", "Y", "Отметка, м", "Описание");
            foreach (CogoPoint p in pts)
                r.Add(p.PointNumber.ToString(), p.PointName ?? "", Fmt.N(p.Northing, 3), Fmt.N(p.Easting, 3),
                    Fmt.N(p.Elevation, 3), p.FullDescription ?? p.RawDescription ?? "");
            r.Notes.Add($"Всего точек: {pts.Count}. X — на север, Y — на восток.");
            return r;
        }

        // =====================================================================
        //  13. Ведомость площадей участков
        // =====================================================================
        public static Report Parcels(Editor ed, Transaction tr)
        {
            var r = new Report("Ведомость площадей участков", "Участки",
                "№", "Участок", "Площадка (Site)", "Площадь, м²", "Площадь, га", "Периметр, м");
            int n = 0; double sum = 0;
            foreach (ObjectId siteId in CivilApplication.ActiveDocument.GetSiteIds())
            {
                var site = (Site)tr.GetObject(siteId, OpenMode.ForRead);
                var parcels = site.GetParcelIds().Cast<ObjectId>()
                    .Select(id => (Parcel)tr.GetObject(id, OpenMode.ForRead))
                    .OrderBy(p => p.Number).ToList();
                foreach (Parcel p in parcels)
                {
                    n++;
                    double area = p.Area;
                    double per = double.NaN;
                    try { per = p.GetDistanceAtParameter(p.EndParam) - p.GetDistanceAtParameter(p.StartParam); } catch { }
                    sum += area;
                    r.Add(n.ToString(), p.Name, site.Name, Fmt.N(area, 2), Fmt.N(area / 10000.0, 4), Fmt.N(per, 2));
                }
            }
            if (n == 0) throw new InvalidOperationException("В чертеже нет участков (Parcels).");
            r.AddTotal("", "Итого", "", Fmt.N(sum, 2), Fmt.N(sum / 10000.0, 4));
            return r;
        }

        // =====================================================================
        //  14. Каталог координат (ведомость поворотных точек, длин сторон и дирекционных углов)
        // =====================================================================
        public static Report Catalog(Editor ed, Transaction tr)
        {
            ed.WriteMessage("\nВыберите контуры: полилинии, участки (Parcels), характерные линии.");
            List<ObjectId> ids = Pick.Many(ed, "\nВыберите контуры: ", false);
            int start = Pick.Integer(ed, "Начальный номер точки", 1, 0, int.MaxValue);

            var r = new Report("Каталог координат (ведомость поворотных точек)", "Каталог_координат",
                "№ точки", "X", "Y", "Длина\nлинии, м", "Дирекционный\nугол", "Румб");
            int num = start;
            int objects = 0;
            foreach (ObjectId id in ids)
            {
                if (!(tr.GetObject(id, OpenMode.ForRead) is AcCurve c) || c is Autodesk.Civil.DatabaseServices.Surface) continue;
                List<Point3d> v;
                try { v = Geo.Vertices(c); } catch { continue; }
                if (v.Count < 2) continue;
                objects++;
                bool closed = c.Closed || c is Parcel;

                r.Add(Geo.Name(c));
                for (int i = 0; i < v.Count; i++)
                {
                    bool hasNext = i < v.Count - 1 || closed;
                    string len = "", az = "", rumb = "";
                    if (hasNext)
                    {
                        Point3d a = v[i], b = v[(i + 1) % v.Count];
                        double ang = Fmt.Azimuth(b.X - a.X, b.Y - a.Y);
                        len = Fmt.N(new Point2d(a.X, a.Y).GetDistanceTo(new Point2d(b.X, b.Y)), 2);
                        az = Fmt.Dms(ang); rumb = Fmt.Rumb(ang);
                    }
                    r.Add(num.ToString(), Fmt.N(v[i].Y, 2), Fmt.N(v[i].X, 2), len, az, rumb);
                    num++;
                }
                var p2 = v.Select(p => new Point2d(p.X, p.Y)).ToList();
                double area = closed ? Geo.Area(p2) : double.NaN;
                double per = Geo.Perimeter(p2, closed);
                if (closed) r.Add($"S = {Fmt.N(area, 2)} м² ({Fmt.N(area / 10000.0, 4)} га)", "", "", $"P = {Fmt.N(per, 2)}");
                else r.Add("Длина", "", "", Fmt.N(per, 2));
            }
            if (objects == 0) throw new InvalidOperationException("Среди выбранных объектов нет контуров.");
            r.Notes.Add("Длина линии и дирекционный угол — от текущей точки к следующей. X — на север, Y — на восток.");
            r.Notes.Add("Дуговые сегменты контуров показаны хордами.");
            return r;
        }

        // =====================================================================
        //  15. Ведомость характерных линий (отметки и уклоны)
        // =====================================================================
        public static Report FeatureLines(Editor ed, Transaction tr)
        {
            List<ObjectId> ids = Pick.Many(ed, "\nВыберите характерные линии или 3D-полилинии: ", false, "AECC_FEATURE_LINE", "POLYLINE");
            var r = new Report("Ведомость характерных линий", "Характерные_линии",
                "№", "X", "Y", "Отметка, м", "Расстояние, м", "Расстояние\nот начала, м", "Уклон, ‰");
            int lines = 0;
            foreach (ObjectId id in ids)
            {
                DBObject o = tr.GetObject(id, OpenMode.ForRead);
                List<Point3d> pts;
                if (o is FeatureLine fl) pts = fl.GetPoints(Autodesk.Civil.FeatureLinePointType.AllPoints).Cast<Point3d>().ToList();
                else if (o is Polyline3d p3) pts = Geo.Vertices3d(p3);
                else continue;
                if (pts.Count == 0) continue;
                lines++;
                r.Add(Geo.Name(o));
                double acc = 0;
                for (int i = 0; i < pts.Count; i++)
                {
                    string d = "", g = "";
                    if (i > 0)
                    {
                        double l = new Point2d(pts[i].X, pts[i].Y).GetDistanceTo(new Point2d(pts[i - 1].X, pts[i - 1].Y));
                        acc += l;
                        d = Fmt.N(l, 2);
                        if (l > 1e-6) g = Fmt.Signed((pts[i].Z - pts[i - 1].Z) / l * 1000.0, 1);
                    }
                    r.Add((i + 1).ToString(), Fmt.N(pts[i].Y, 3), Fmt.N(pts[i].X, 3), Fmt.N(pts[i].Z, 3), d, Fmt.N(acc, 2), g);
                }
            }
            if (lines == 0) throw new InvalidOperationException("Не выбрано ни одной характерной линии.");
            r.Notes.Add("Уклон — от предыдущей точки к текущей, ‰.");
            return r;
        }

        // =====================================================================
        //  16–17. Трубопроводные сети: колодцы и трубы
        // =====================================================================
        private static List<Network> Networks(Editor ed, Transaction tr)
        {
            var nets = CivilApplication.ActiveDocument.GetPipeNetworkIds().Cast<ObjectId>()
                .Select(id => (Network)tr.GetObject(id, OpenMode.ForRead)).ToList();
            if (nets.Count == 0) throw new InvalidOperationException("В чертеже нет трубопроводных сетей.");
            if (nets.Count == 1) return nets;
            ed.WriteMessage("\nТрубопроводные сети:\n  0. Все сети");
            for (int i = 0; i < nets.Count; i++) ed.WriteMessage($"\n  {i + 1}. {nets[i].Name}");
            int n = Pick.Integer(ed, "Номер сети", 0, 0, nets.Count);
            return n == 0 ? nets : new List<Network> { nets[n - 1] };
        }

        public static Report Structures(Editor ed, Transaction tr)
        {
            var r = new Report("Ведомость колодцев", "Колодцы",
                "№", "Колодец", "Сеть", "X", "Y", "Отметка\nверха\n(люка), м", "Отметка\nдна, м", "Глубина, м",
                "Размер\n(диаметр), м", "Подключено\nтруб", "Описание");
            int n = 0;
            foreach (Network net in Networks(ed, tr))
            {
                var list = net.GetStructureIds().Cast<ObjectId>()
                    .Select(id => (Structure)tr.GetObject(id, OpenMode.ForRead))
                    .OrderBy(s => s.Name, StringComparer.CurrentCultureIgnoreCase).ToList();
                foreach (Structure s in list)
                {
                    n++;
                    double rim = s.RimElevation, sump = s.SumpElevation;
                    double size = double.NaN;
                    try { size = s.InnerDiameterOrWidth; } catch { }
                    r.Add(n.ToString(), s.Name, net.Name, Fmt.N(s.Location.Y, 3), Fmt.N(s.Location.X, 3),
                        Fmt.N(rim, 2), Fmt.N(sump, 2), Fmt.N(rim - sump, 2), Fmt.N(size, 2),
                        s.ConnectedPipesCount.ToString(), s.PartDescription ?? "");
                }
            }
            if (n == 0) throw new InvalidOperationException("В выбранных сетях нет колодцев.");
            return r;
        }

        public static Report Pipes(Editor ed, Transaction tr)
        {
            var r = new Report("Ведомость трубопроводов", "Трубы",
                "№", "Труба", "Сеть", "От колодца", "До колодца", "Диаметр\n(внутр.), мм",
                "Длина\nмежду центрами\nколодцев, м", "Длина\nтрубы, м", "Уклон, ‰",
                "Отметка лотка\nв начале, м", "Отметка лотка\nв конце, м", "Материал");
            int n = 0; double sumL = 0;
            foreach (Network net in Networks(ed, tr))
            {
                var list = net.GetPipeIds().Cast<ObjectId>()
                    .Select(id => (Pipe)tr.GetObject(id, OpenMode.ForRead))
                    .OrderBy(p => p.Name, StringComparer.CurrentCultureIgnoreCase).ToList();
                foreach (Pipe p in list)
                {
                    n++;
                    string from = StructName(tr, p.StartStructureId), to = StructName(tr, p.EndStructureId);
                    double inner = p.InnerHeight;
                    double inv0 = p.StartPoint.Z - inner / 2, inv1 = p.EndPoint.Z - inner / 2;
                    double lcc = p.Length2DCenterToCenter, l = p.Length2D;
                    sumL += lcc;
                    double slope = l > 1e-6 ? (inv1 - inv0) / l : double.NaN;
                    string mat = "";
                    try { mat = p.Material ?? ""; } catch { }
                    r.Add(n.ToString(), p.Name, net.Name, from, to, Fmt.N(p.InnerDiameterOrWidth * 1000.0, 0),
                        Fmt.N(lcc, 2), Fmt.N(l, 2), Fmt.Signed(slope * 1000.0, 1), Fmt.N(inv0, 2), Fmt.N(inv1, 2), mat);
                }
            }
            if (n == 0) throw new InvalidOperationException("В выбранных сетях нет труб.");
            r.AddTotal("", "Итого", "", "", "", "", Fmt.N(sumL, 2));
            r.Notes.Add("Диаметр в мм при единицах чертежа — метры. Уклон — по лоткам от начала трубы к концу.");
            return r;
        }

        private static string StructName(Transaction tr, ObjectId id)
        {
            if (id.IsNull) return "—";
            try { return ((Structure)tr.GetObject(id, OpenMode.ForRead)).Name; }
            catch { return "—"; }
        }
    }
}
