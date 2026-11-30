using System;
using System.Collections.Generic;
using System.Linq;
using Autodesk.AutoCAD.DatabaseServices;
using Autodesk.AutoCAD.EditorInput;
using Autodesk.AutoCAD.Geometry;
using Autodesk.Civil.DatabaseServices;

namespace VedomostiRU.Reports
{
    /// <summary>Ведомости по трассам (план).</summary>
    internal static class AlignmentReports
    {
        // =====================================================================
        //  Разбор трассы на углы поворота
        // =====================================================================

        /// <summary>Кривая в вершине угла поворота (переходная + круговая + переходная).</summary>
        internal sealed class Curve
        {
            public double S0, S1;          // ПК начала и конца кривой (НК / КК)
            public double R = double.NaN;  // радиус круговой кривой
            public double L1, L2;          // длины переходных кривых
            public bool HasArc;
            public int SpiralsBefore, SpiralsAfter;

            // вычисляемые
            public double Theta;           // угол поворота, рад (+ влево, − вправо)
            public Point2d Pi;             // вершина угла
            public bool PiValid;
            public double T1, T2, K, B, D, PiStation;
            public double AzIn, AzOut;     // дирекционные углы входящей и исходящей прямых, рад
        }

        internal static List<Curve> Curves(Alignment al)
        {
            var list = new List<Curve>();
            Curve cur = null;

            foreach (AlignmentSubEntity se in Geo.SubEntities(al))
            {
                switch (se.SubEntityType)
                {
                    case AlignmentSubEntityType.Line:
                        cur = null;
                        break;

                    case AlignmentSubEntityType.Arc:
                        if (cur == null || cur.HasArc) { cur = new Curve { S0 = se.StartStation }; list.Add(cur); }
                        cur.HasArc = true;
                        cur.R = ((AlignmentSubEntityArc)se).Radius;
                        cur.S1 = se.EndStation;
                        break;

                    case AlignmentSubEntityType.Spiral:
                        {
                            bool startNew = cur == null
                                            || (cur.HasArc && cur.SpiralsAfter >= 1)
                                            || (!cur.HasArc && cur.SpiralsBefore >= 2);
                            if (startNew) { cur = new Curve { S0 = se.StartStation }; list.Add(cur); }
                            var sp = (AlignmentSubEntitySpiral)se;
                            if (!cur.HasArc && cur.SpiralsBefore == 0) { cur.L1 += se.Length; cur.SpiralsBefore++; }
                            else if (!cur.HasArc) { cur.L2 += se.Length; cur.SpiralsBefore++; }
                            else { cur.L2 += se.Length; cur.SpiralsAfter++; }
                            if (!cur.HasArc)
                            {
                                double r = Math.Min(Finite(sp.RadiusIn), Finite(sp.RadiusOut));
                                if (!double.IsInfinity(r)) cur.R = double.IsNaN(cur.R) ? r : Math.Min(cur.R, r);
                            }
                            cur.S1 = se.EndStation;
                        }
                        break;
                }
            }

            foreach (Curve c in list) Compute(al, c);
            return list;
        }

        private static double Finite(double r) => (double.IsNaN(r) || r <= 0 || r > 1e9) ? double.PositiveInfinity : r;

        private static void Compute(Alignment al, Curve c)
        {
            Vector2d d1 = Geo.Tangent(al, c.S0, -1);
            Vector2d d2 = Geo.Tangent(al, c.S1, +1);
            Point2d p0 = Geo.At(al, c.S0), p1 = Geo.At(al, c.S1);
            c.AzIn = Fmt.Azimuth(d1.X, d1.Y);
            c.AzOut = Fmt.Azimuth(d2.X, d2.Y);
            c.Theta = Fmt.NormPi(Math.Atan2(d2.Y, d2.X) - Math.Atan2(d1.Y, d1.X));
            c.K = c.S1 - c.S0;

            Point2d? pi = Math.Abs(c.Theta) > 1e-7 ? Geo.LineLine(p0, d1, p1, d2) : null;
            if (pi.HasValue)
            {
                c.PiValid = true;
                c.Pi = pi.Value;
                c.T1 = p0.GetDistanceTo(c.Pi);
                c.T2 = c.Pi.GetDistanceTo(p1);
            }
            else
            {
                c.Pi = Geo.At(al, (c.S0 + c.S1) / 2);
                c.T1 = c.T2 = c.K / 2;
            }
            c.D = c.T1 + c.T2 - c.K;
            c.PiStation = c.S0 + c.T1;

            // Биссектриса — расстояние от вершины до кривой
            c.B = double.NaN;
            if (c.PiValid)
            {
                try
                {
                    double s = 0, o = 0;
                    al.StationOffset(c.Pi.X, c.Pi.Y, ref s, ref o);
                    c.B = Math.Abs(o);
                }
                catch
                {
                    c.B = c.Pi.GetDistanceTo(Geo.At(al, (c.S0 + c.S1) / 2));
                }
            }
        }

        // X — на север (Northing), Y — на восток (Easting): принятая в РФ геодезическая система.
        private static string X(Point2d p) => Fmt.N(p.Y, 3);
        private static string Y(Point2d p) => Fmt.N(p.X, 3);

        private static string Subtitle(Alignment al) =>
            $"Трасса: {al.Name}; L = {Fmt.N(al.EndingStation - al.StartingStation, 2)} м; {Fmt.Pk(al.StartingStation)} — {Fmt.Pk(al.EndingStation)}";

        // =====================================================================
        //  1. Ведомость углов поворота, прямых и кривых
        // =====================================================================
        public static Report AnglesStraightsCurves(Editor ed, Transaction tr)
        {
            var al = (Alignment)tr.GetObject(Pick.Alignment(ed, tr), OpenMode.ForRead);
            List<Curve> curves = Curves(al);

            var r = new Report("Ведомость углов поворота, прямых и кривых", "Углы_поворота",
                "№\nвершины", "Положение\nвершины\nПК", "X", "Y",
                "Угол\nповорота\nлево", "Угол\nповорота\nправо",
                "R, м", "T, м", "K, м", "Б, м", "Д, м", "L1\nперех.,\nм", "L2\nперех.,\nм",
                "Начало\nкривой\nПК", "Конец\nкривой\nПК",
                "Прямая\nвставка,\nм", "Расстояние\nмежду\nвершинами, м",
                "Дирекционный\nугол", "Румб")
            { Subtitle = Subtitle(al) };

            // вершины: НТ, ВУ1..n, КТ
            var pts = new List<Point2d> { Geo.At(al, al.StartingStation) };
            pts.AddRange(curves.Select(c => c.Pi));
            pts.Add(Geo.At(al, al.EndingStation));

            double sumLeft = 0, sumRight = 0, sumT = 0, sumK = 0, sumD = 0, sumStraight = 0, sumDist = 0;
            for (int i = 0; i < pts.Count; i++)
            {
                bool first = i == 0, last = i == pts.Count - 1;
                Curve c = (!first && !last) ? curves[i - 1] : null;

                // участок после вершины
                double straightFrom = first ? al.StartingStation : (c?.S1 ?? al.EndingStation);
                double straightTo = i < curves.Count ? curves[i].S0 : al.EndingStation;
                string straight = "", dist = "", az = "", rumb = "";
                if (!last)
                {
                    double l = straightTo - straightFrom;
                    double s = pts[i].GetDistanceTo(pts[i + 1]);
                    double a = Fmt.Azimuth(pts[i + 1].X - pts[i].X, pts[i + 1].Y - pts[i].Y);
                    straight = Fmt.N(l, 2); dist = Fmt.N(s, 2); az = Fmt.Dms(a); rumb = Fmt.Rumb(a);
                    sumStraight += l; sumDist += s;
                }

                if (c == null)
                {
                    r.Add(first ? "НТ" : "КТ", Fmt.Pk(first ? al.StartingStation : al.EndingStation), X(pts[i]), Y(pts[i]),
                        "", "", "", "", "", "", "", "", "", "", "", straight, dist, az, rumb);
                    continue;
                }

                double ang = Math.Abs(c.Theta);
                bool left = c.Theta > 0;
                if (left) sumLeft += ang; else sumRight += ang;
                sumT += c.T1 + c.T2; sumK += c.K; sumD += c.D;
                string t = Math.Abs(c.T1 - c.T2) < 0.005 ? Fmt.N(c.T1, 2) : Fmt.N(c.T1, 2) + " / " + Fmt.N(c.T2, 2);

                r.Add("ВУ" + i, Fmt.Pk(c.PiStation), X(c.Pi), Y(c.Pi),
                    left ? Fmt.Dms(ang) : "", left ? "" : Fmt.Dms(ang),
                    Fmt.N(c.R, 2), t, Fmt.N(c.K, 2), Fmt.N(c.B, 2), Fmt.N(c.D, 2),
                    c.L1 > 0 ? Fmt.N(c.L1, 2) : "", c.L2 > 0 ? Fmt.N(c.L2, 2) : "",
                    Fmt.Pk(c.S0), Fmt.Pk(c.S1), straight, dist, az, rumb);
            }

            r.AddTotal("Итого", "", "", "", Fmt.Dms(sumLeft), Fmt.Dms(sumRight), "", Fmt.N(sumT, 2), Fmt.N(sumK, 2), "", Fmt.N(sumD, 2),
                "", "", "", "", Fmt.N(sumStraight, 2), Fmt.N(sumDist, 2), "", "");

            double len = al.EndingStation - al.StartingStation;
            r.Notes.Add($"Проверка: ΣK + Σпрямых = {Fmt.N(sumK + sumStraight, 2)} м; длина трассы = {Fmt.N(len, 2)} м.");
            r.Notes.Add($"Проверка: ΣS − ΣД = {Fmt.N(sumDist - sumD, 2)} м (должно равняться длине трассы).");
            r.Notes.Add($"Проверка: Σлево − Σправо = {Fmt.Dms(sumLeft - sumRight)}.");
            r.Notes.Add("X — на север, Y — на восток. Пикетаж без учёта уравнений пикетажа.");
            return r;
        }

        // =====================================================================
        //  2. Ведомость кривых
        // =====================================================================
        public static Report CurvesReport(Editor ed, Transaction tr)
        {
            var al = (Alignment)tr.GetObject(Pick.Alignment(ed, tr), OpenMode.ForRead);
            List<Curve> curves = Curves(al);

            var r = new Report("Ведомость кривых", "Кривые",
                "№\nкривой", "Вершина\nугла ПК", "X\nвершины", "Y\nвершины", "Угол\nповорота", "Направление",
                "R, м", "L1\nперех., м", "L2\nперех., м", "T1, м", "T2, м", "K, м", "Б, м", "Д, м",
                "НК ПК", "КК ПК", "Длина\nкруговой\nкривой, м",
                "Дирекционный\nугол входящей\nпрямой", "Дирекционный\nугол исходящей\nпрямой", "Румб\nисходящей\nпрямой")
            { Subtitle = Subtitle(al) };

            int n = 0; double sumK = 0;
            foreach (Curve c in curves)
            {
                n++;
                double kc = c.K - c.L1 - c.L2;
                sumK += c.K;
                r.Add(n.ToString(), Fmt.Pk(c.PiStation), X(c.Pi), Y(c.Pi), Fmt.Dms(Math.Abs(c.Theta)), c.Theta > 0 ? "лево" : "право",
                    Fmt.N(c.R, 2), c.L1 > 0 ? Fmt.N(c.L1, 2) : "", c.L2 > 0 ? Fmt.N(c.L2, 2) : "",
                    Fmt.N(c.T1, 2), Fmt.N(c.T2, 2), Fmt.N(c.K, 2), Fmt.N(c.B, 2), Fmt.N(c.D, 2),
                    Fmt.Pk(c.S0), Fmt.Pk(c.S1), c.HasArc ? Fmt.N(kc, 2) : "",
                    Fmt.Dms(c.AzIn), Fmt.Dms(c.AzOut), Fmt.Rumb(c.AzOut));
            }
            r.AddTotal("Итого", "", "", "", "", "", "", "", "", "", "", Fmt.N(sumK, 2));
            r.Notes.Add("Дирекционные углы — по касательным (прямым) до и после кривой, от севера по часовой стрелке. X — на север, Y — на восток.");
            return r;
        }

        // =====================================================================
        //  3. Ведомость элементов трассы
        // =====================================================================
        public static Report Elements(Editor ed, Transaction tr)
        {
            var al = (Alignment)tr.GetObject(Pick.Alignment(ed, tr), OpenMode.ForRead);
            var r = new Report("Ведомость элементов трассы", "Элементы_трассы",
                "№", "Элемент", "Начало ПК", "Конец ПК", "Длина, м", "R, м", "Параметр\nклотоиды A",
                "Поворот", "Дирекционный\nугол в начале", "X начала", "Y начала")
            { Subtitle = Subtitle(al) };

            double lLine = 0, lArc = 0, lSpiral = 0;
            int n = 0;
            foreach (AlignmentSubEntity se in Geo.SubEntities(al))
            {
                n++;
                Vector2d t = Geo.Tangent(al, se.StartStation, +1);
                double az = Fmt.Azimuth(t.X, t.Y);
                string type, rad = "", a = "", turn = "";
                switch (se.SubEntityType)
                {
                    case AlignmentSubEntityType.Arc:
                        var arc = (AlignmentSubEntityArc)se;
                        type = "Круговая кривая"; rad = Fmt.N(arc.Radius, 2); turn = arc.Clockwise ? "право" : "лево";
                        lArc += se.Length;
                        break;
                    case AlignmentSubEntityType.Spiral:
                        var sp = (AlignmentSubEntitySpiral)se;
                        type = "Переходная кривая";
                        rad = RadText(sp.RadiusIn) + " → " + RadText(sp.RadiusOut);
                        a = Fmt.N(sp.A, 2);
                        double th = Fmt.NormPi(Math.Atan2(Geo.Tangent(al, se.EndStation, -1).Y, Geo.Tangent(al, se.EndStation, -1).X) - Math.Atan2(t.Y, t.X));
                        turn = th > 0 ? "лево" : "право";
                        lSpiral += se.Length;
                        break;
                    default:
                        type = "Прямая";
                        lLine += se.Length;
                        break;
                }
                Point2d p = se.StartPoint;
                r.Add(n.ToString(), type, Fmt.Pk(se.StartStation), Fmt.Pk(se.EndStation), Fmt.N(se.Length, 2),
                    rad, a, turn, Fmt.Dms(az), X(p), Y(p));
            }
            r.AddTotal("", "Прямые", "", "", Fmt.N(lLine, 2));
            r.AddTotal("", "Круговые кривые", "", "", Fmt.N(lArc, 2));
            r.AddTotal("", "Переходные кривые", "", "", Fmt.N(lSpiral, 2));
            r.AddTotal("", "Всего", "", "", Fmt.N(lLine + lArc + lSpiral, 2));
            return r;
        }

        private static string RadText(double r) => (double.IsNaN(r) || double.IsInfinity(r) || r <= 0 || r > 1e9) ? "∞" : Fmt.N(r, 2);

        // =====================================================================
        //  4. Разбивочная ведомость (координаты пикетов и главных точек)
        // =====================================================================
        public static Report Stakeout(Editor ed, Transaction tr)
        {
            var al = (Alignment)tr.GetObject(Pick.Alignment(ed, tr), OpenMode.ForRead);
            var (from, to) = Pick.StationRange(ed, al.StartingStation, al.EndingStation);
            double step = Pick.Double(ed, "Шаг пикетов, м", 20, false, false, "razb_step");
            bool geom = Pick.YesNo(ed, "Добавить главные точки трассы (НК, КК, НПК, КПК)?", true);

            Dictionary<double, string> marks = MainPoints(al);
            var r = new Report("Разбивочная ведомость трассы", "Разбивочная",
                "№", "ПК", "Расстояние\nот начала, м", "X", "Y", "Дирекционный\nугол", "Точка")
            { Subtitle = Subtitle(al) };

            int n = 0;
            foreach (double s in Geo.Stations(al, from, to, step, geom))
            {
                n++;
                Point2d p = Geo.At(al, s);
                Vector2d t = Geo.Tangent(al, s, +1);
                string mark = marks.Where(kv => Math.Abs(kv.Key - s) < 0.006).Select(kv => kv.Value).FirstOrDefault() ?? "";
                r.Add(n.ToString(), Fmt.Pk(s), Fmt.N(s - al.StartingStation, 2), X(p), Y(p), Fmt.Dms(Fmt.Azimuth(t.X, t.Y)), mark);
            }
            r.Notes.Add("X — на север, Y — на восток.");
            return r;
        }

        /// <summary>Главные точки трассы с обозначениями по пикетажу.</summary>
        internal static Dictionary<double, string> MainPoints(Alignment al)
        {
            var d = new Dictionary<double, string>();
            List<AlignmentSubEntity> subs = Geo.SubEntities(al);
            d[al.StartingStation] = "НТ";
            for (int i = 1; i < subs.Count; i++)
            {
                AlignmentSubEntityType a = subs[i - 1].SubEntityType, b = subs[i].SubEntityType;
                string m;
                if (a == AlignmentSubEntityType.Line && b == AlignmentSubEntityType.Arc) m = "НК";
                else if (a == AlignmentSubEntityType.Arc && b == AlignmentSubEntityType.Line) m = "КК";
                else if (a == AlignmentSubEntityType.Line && b == AlignmentSubEntityType.Spiral) m = "НПК";
                else if (a == AlignmentSubEntityType.Spiral && b == AlignmentSubEntityType.Line) m = "КПК";
                else if (a == AlignmentSubEntityType.Spiral && b == AlignmentSubEntityType.Arc) m = "КПК / НКК";
                else if (a == AlignmentSubEntityType.Arc && b == AlignmentSubEntityType.Spiral) m = "ККК / НПК";
                else if (a == AlignmentSubEntityType.Arc && b == AlignmentSubEntityType.Arc) m = "ТСК";
                else if (a == AlignmentSubEntityType.Spiral && b == AlignmentSubEntityType.Spiral) m = "ТСП";
                else continue;
                d[subs[i].StartStation] = m;
            }
            d[al.EndingStation] = "КТ";
            return d;
        }

        // =====================================================================
        //  5. Ведомость размеров (расстояний от оси до кромок/границ) по пикетам
        // =====================================================================
        public static Report Widths(Editor ed, Transaction tr)
        {
            var al = (Alignment)tr.GetObject(Pick.Alignment(ed, tr), OpenMode.ForRead);

            ed.WriteMessage("\nВыберите линии кромок/границ (полилинии, характерные линии, смещённые трассы, отрезки)." +
                            "\nEnter без выбора — взять смещённые трассы, привязанные к оси.");
            List<ObjectId> ids = Pick.Many(ed, "\nВыберите линии: ", true);
            ids.Remove(al.ObjectId);
            if (ids.Count == 0)
            {
                ids = al.GetChildOffsetAlignmentIds().Cast<ObjectId>().ToList();
                if (ids.Count == 0) throw new InvalidOperationException("Не выбраны линии, и у трассы нет смещённых трасс.");
            }

            var edges = new List<(string name, List<Point2d> pts)>();
            foreach (ObjectId id in ids)
            {
                DBObject o = tr.GetObject(id, OpenMode.ForRead);
                if (!(o is Autodesk.AutoCAD.DatabaseServices.Curve) || o is Autodesk.Civil.DatabaseServices.Surface) continue;
                List<Point2d> pts = Geo.Sample(o);
                if (pts.Count >= 2) edges.Add((Geo.Name(o), pts));
            }
            if (edges.Count == 0) throw new InvalidOperationException("Среди выбранных объектов нет линий.");

            var (from, to) = Pick.StationRange(ed, al.StartingStation, al.EndingStation);
            double step = Pick.Double(ed, "Шаг пикетов, м", 20, false, false, "width_step");
            double maxW = Pick.Double(ed, "Максимальное расстояние поиска от оси, м", 100, false, false, "width_max");
            bool geom = Pick.YesNo(ed, "Добавить главные точки трассы?", false);

            var headers = new List<string> { "ПК" };
            headers.AddRange(edges.Select(e => e.name + "\n(− лево / + право), м"));
            headers.Add("Ширина\nлево, м");
            headers.Add("Ширина\nправо, м");
            headers.Add("Ширина\nобщая, м");
            var r = new Report("Ведомость размеров (расстояний от оси) по пикетам", "Размеры", headers.ToArray())
            { Subtitle = Subtitle(al) };

            foreach (double s in Geo.Stations(al, from, to, step, geom))
            {
                Point2d p = Geo.At(al, s);
                Vector2d nrm = Geo.LeftNormal(Geo.Tangent(al, s));
                Point2d a = p - nrm * maxW, b = p + nrm * maxW;

                var row = new List<string> { Fmt.Pk(s) };
                double maxLeft = 0, maxRight = 0;
                foreach (var e in edges)
                {
                    List<double> ts = Geo.Intersect(a, b, e.pts);
                    if (ts.Count == 0) { row.Add(""); continue; }
                    // смещение влево положительно по нормали — переводим в принятое: лево "−", право "+"
                    double off = ts.Select(t => -(t * 2 * maxW - maxW)).OrderBy(Math.Abs).First();
                    row.Add(Fmt.N(off, 2));
                    if (off < 0) maxLeft = Math.Max(maxLeft, -off); else maxRight = Math.Max(maxRight, off);
                }
                row.Add(Fmt.N(maxLeft, 2));
                row.Add(Fmt.N(maxRight, 2));
                row.Add(Fmt.N(maxLeft + maxRight, 2));
                r.Add(row.ToArray());
            }
            r.Notes.Add("Расстояния измерены по нормали к оси трассы. Знак «−» — слева по ходу пикетажа, «+» — справа.");
            return r;
        }
    }
}
