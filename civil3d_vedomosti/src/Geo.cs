using System;
using System.Collections.Generic;
using System.Linq;
using Autodesk.AutoCAD.DatabaseServices;
using Autodesk.AutoCAD.Geometry;
using Autodesk.Civil.DatabaseServices;
using CivSurface = Autodesk.Civil.DatabaseServices.Surface;

namespace VedomostiRU
{
    /// <summary>Геометрические вспомогательные функции.</summary>
    internal static class Geo
    {
        // ---------- Трасса ----------

        public static Point2d At(Alignment al, double station, double offset = 0)
        {
            double e = 0, n = 0;
            al.PointLocation(station, offset, ref e, ref n);
            return new Point2d(e, n);
        }

        /// <summary>
        /// Единичный касательный вектор трассы на пикете.
        /// side &lt; 0 — направление "до" точки, side &gt; 0 — "после", 0 — центральная разность.
        /// </summary>
        public static Vector2d Tangent(Alignment al, double station, int side = 0)
        {
            const double h = 0.01;
            double s0 = al.StartingStation, s1 = al.EndingStation;
            double a, b;
            if (side < 0) { a = station - h; b = station; }
            else if (side > 0) { a = station; b = station + h; }
            else { a = station - h / 2; b = station + h / 2; }
            if (a < s0) { a = s0; b = Math.Min(s0 + h, s1); }
            if (b > s1) { b = s1; a = Math.Max(s1 - h, s0); }
            Vector2d v = At(al, b) - At(al, a);
            return v.Length > 1e-12 ? v.GetNormal() : new Vector2d(1, 0);
        }

        /// <summary>Нормаль влево от направления трассы.</summary>
        public static Vector2d LeftNormal(Vector2d t) => new Vector2d(-t.Y, t.X);

        /// <summary>Перечень элементов (подэлементов) трассы по порядку пикетажа.</summary>
        public static List<AlignmentSubEntity> SubEntities(Alignment al)
        {
            var list = new List<AlignmentSubEntity>();
            AlignmentEntityCollection ents = al.Entities;
            for (int i = 0; i < ents.Count; i++)
            {
                AlignmentEntity e = ents.GetEntityByOrder(i);
                for (int j = 0; j < e.SubEntityCount; j++) list.Add(e[j]);
            }
            list.Sort((x, y) => x.StartStation.CompareTo(y.StartStation));
            return list;
        }

        /// <summary>
        /// Пикеты для попикетных ведомостей: кратные шагу + начало/конец + (опционально) точки
        /// смены элементов трассы (НК, КК, НПК, КПК).
        /// </summary>
        public static List<double> Stations(Alignment al, double from, double to, double step, bool geometryPoints)
        {
            var set = new SortedSet<double> { Math.Round(from, 4), Math.Round(to, 4) };
            if (step > 0)
            {
                double first = Math.Ceiling(from / step - 1e-9) * step;
                for (double s = first; s < to - 1e-6; s += step)
                    if (s > from + 1e-6) set.Add(Math.Round(s, 4));
            }
            if (geometryPoints)
            {
                foreach (AlignmentSubEntity se in SubEntities(al))
                {
                    if (se.StartStation > from + 1e-6 && se.StartStation < to - 1e-6) set.Add(Math.Round(se.StartStation, 4));
                    if (se.EndStation > from + 1e-6 && se.EndStation < to - 1e-6) set.Add(Math.Round(se.EndStation, 4));
                }
            }
            // убираем почти совпадающие пикеты
            var res = new List<double>();
            foreach (double s in set)
                if (res.Count == 0 || s - res[res.Count - 1] > 0.005) res.Add(s);
            return res;
        }

        // ---------- Кривые в плане ----------

        /// <summary>Аппроксимация любого линейного объекта ломаной в плане (XY).</summary>
        public static List<Point2d> Sample(DBObject obj, double step = 0.25)
        {
            var pts = new List<Point2d>();
            switch (obj)
            {
                case Alignment al:
                    foreach (AlignmentSubEntity se in SubEntities(al))
                    {
                        if (se.SubEntityType == AlignmentSubEntityType.Line)
                        {
                            pts.Add(se.StartPoint);
                            pts.Add(se.EndPoint);
                        }
                        else
                        {
                            int n = Math.Max(2, (int)Math.Ceiling(se.Length / step));
                            for (int k = 0; k <= n; k++)
                                pts.Add(At(al, se.StartStation + (se.EndStation - se.StartStation) * k / n));
                        }
                    }
                    break;

                case FeatureLine fl:
                    foreach (Point3d p in fl.GetPoints(Autodesk.Civil.FeatureLinePointType.AllPoints))
                        pts.Add(new Point2d(p.X, p.Y));
                    break;

                case Polyline pl:
                    for (int i = 0; i < pl.NumberOfVertices; i++)
                    {
                        pts.Add(pl.GetPoint2dAt(i));
                        bool hasNext = i < pl.NumberOfVertices - 1 || pl.Closed;
                        if (hasNext && Math.Abs(pl.GetBulgeAt(i)) > 1e-9)
                        {
                            double d0 = pl.GetDistanceAtParameter(i);
                            double d1 = pl.GetDistanceAtParameter(i + 1);
                            int n = Math.Max(2, (int)Math.Ceiling((d1 - d0) / step));
                            for (int k = 1; k < n; k++)
                            {
                                Point3d p = pl.GetPointAtDist(d0 + (d1 - d0) * k / n);
                                pts.Add(new Point2d(p.X, p.Y));
                            }
                        }
                    }
                    if (pl.Closed && pl.NumberOfVertices > 0) pts.Add(pl.GetPoint2dAt(0));
                    break;

                case Line ln:
                    pts.Add(new Point2d(ln.StartPoint.X, ln.StartPoint.Y));
                    pts.Add(new Point2d(ln.EndPoint.X, ln.EndPoint.Y));
                    break;

                case Polyline3d p3:
                    foreach (Point3d p in Vertices3d(p3)) pts.Add(new Point2d(p.X, p.Y));
                    if (p3.Closed && pts.Count > 0) pts.Add(pts[0]);
                    break;

                case Curve c:
                    {
                        double len = c.GetDistanceAtParameter(c.EndParam);
                        int n = Math.Max(2, (int)Math.Ceiling(len / step));
                        for (int k = 0; k <= n; k++)
                        {
                            Point3d p = c.GetPointAtDist(Math.Min(len, len * k / n));
                            pts.Add(new Point2d(p.X, p.Y));
                        }
                    }
                    break;
            }
            return pts;
        }

        public static List<Point3d> Vertices3d(Polyline3d p3)
        {
            var list = new List<Point3d>();
            Transaction tr = p3.Database.TransactionManager.TopTransaction;
            foreach (ObjectId vid in p3)
            {
                var v = (PolylineVertex3d)tr.GetObject(vid, OpenMode.ForRead);
                list.Add(v.Position);
            }
            return list;
        }

        /// <summary>
        /// Вершины (узловые точки) контура: для полилиний — вершины,
        /// для участков и прочих кривых — концы элементов геометрии.
        /// </summary>
        public static List<Point3d> Vertices(Curve c)
        {
            var pts = new List<Point3d>();
            switch (c)
            {
                case Polyline pl:
                    for (int i = 0; i < pl.NumberOfVertices; i++) pts.Add(pl.GetPoint3dAt(i));
                    break;
                case Polyline2d p2:
                    {
                        Transaction tr = p2.Database.TransactionManager.TopTransaction;
                        foreach (ObjectId vid in p2)
                        {
                            var v = (Vertex2d)tr.GetObject(vid, OpenMode.ForRead);
                            pts.Add(v.Position);
                        }
                    }
                    break;
                case Polyline3d p3:
                    pts.AddRange(Vertices3d(p3));
                    break;
                case FeatureLine fl:
                    foreach (Point3d p in fl.GetPoints(Autodesk.Civil.FeatureLinePointType.AllPoints)) pts.Add(p);
                    break;
                default:
                    {
                        Curve3d g = c.GetGeCurve();
                        if (g is CompositeCurve3d cc)
                        {
                            foreach (Curve3d seg in cc.GetCurves()) pts.Add(seg.StartPoint);
                            if (!c.Closed) pts.Add(cc.EndPoint);
                        }
                        else
                        {
                            pts.Add(c.StartPoint);
                            if (!c.Closed) pts.Add(c.EndPoint);
                        }
                    }
                    break;
            }
            // для замкнутых контуров не дублируем первую точку
            if (pts.Count > 1 && pts[0].DistanceTo(pts[pts.Count - 1]) < 1e-6) pts.RemoveAt(pts.Count - 1);
            return pts;
        }

        /// <summary>Пересечения отрезка a-b с ломаной. Возвращает параметры t на отрезке (0..1).</summary>
        public static List<double> Intersect(Point2d a, Point2d b, List<Point2d> poly)
        {
            var res = new List<double>();
            Vector2d r = b - a;
            for (int i = 0; i < poly.Count - 1; i++)
            {
                Point2d c = poly[i];
                Vector2d s = poly[i + 1] - c;
                double den = r.X * s.Y - r.Y * s.X;
                if (Math.Abs(den) < 1e-12) continue;
                Vector2d ac = c - a;
                double t = (ac.X * s.Y - ac.Y * s.X) / den;
                double u = (ac.X * r.Y - ac.Y * r.X) / den;
                if (t >= 0 && t <= 1 && u >= -1e-9 && u <= 1 + 1e-9) res.Add(t);
            }
            return res;
        }

        /// <summary>Точка пересечения двух прямых (точка + направление). null — если параллельны.</summary>
        public static Point2d? LineLine(Point2d p1, Vector2d d1, Point2d p2, Vector2d d2)
        {
            double den = d1.X * d2.Y - d1.Y * d2.X;
            if (Math.Abs(den) < 1e-12) return null;
            Vector2d w = p2 - p1;
            double t = (w.X * d2.Y - w.Y * d2.X) / den;
            return p1 + d1 * t;
        }

        // ---------- Полигоны ----------

        public static bool Inside(List<Point2d> poly, double x, double y)
        {
            bool inside = false;
            for (int i = 0, j = poly.Count - 1; i < poly.Count; j = i++)
            {
                double xi = poly[i].X, yi = poly[i].Y, xj = poly[j].X, yj = poly[j].Y;
                if (((yi > y) != (yj > y)) && (x < (xj - xi) * (y - yi) / (yj - yi) + xi))
                    inside = !inside;
            }
            return inside;
        }

        public static double Area(IList<Point2d> poly)
        {
            double a = 0;
            for (int i = 0, j = poly.Count - 1; i < poly.Count; j = i++)
                a += (poly[j].X + poly[i].X) * (poly[j].Y - poly[i].Y);
            return Math.Abs(a) / 2.0;
        }

        public static double Perimeter(IList<Point2d> poly, bool closed)
        {
            double p = 0;
            for (int i = 1; i < poly.Count; i++) p += poly[i - 1].GetDistanceTo(poly[i]);
            if (closed && poly.Count > 2) p += poly[poly.Count - 1].GetDistanceTo(poly[0]);
            return p;
        }

        // ---------- Поверхности ----------

        /// <summary>Отметка поверхности в точке; NaN — если точка вне поверхности.</summary>
        public static double Elev(CivSurface s, double x, double y)
        {
            try { return s.FindElevationAtXY(x, y); }
            catch { return double.NaN; }
        }

        /// <summary>Отметка профиля на пикете; NaN — если пикет вне профиля.</summary>
        public static double Elev(Profile p, double station)
        {
            if (p == null) return double.NaN;
            if (station < p.StartingStation - 1e-6 || station > p.EndingStation + 1e-6) return double.NaN;
            try { return p.ElevationAt(Math.Min(Math.Max(station, p.StartingStation), p.EndingStation)); }
            catch { return double.NaN; }
        }

        /// <summary>Площади насыпи и выемки по поперечнику (интегрирование разности отметок).</summary>
        public static (double cut, double fill) SectionAreas(double[] offsets, double[] dz)
        {
            double cut = 0, fill = 0;
            for (int i = 1; i < offsets.Length; i++)
            {
                double z0 = dz[i - 1], z1 = dz[i];
                if (double.IsNaN(z0) || double.IsNaN(z1)) continue;
                double w = offsets[i] - offsets[i - 1];
                if (z0 >= 0 && z1 >= 0) fill += (z0 + z1) / 2 * w;
                else if (z0 <= 0 && z1 <= 0) cut += -(z0 + z1) / 2 * w;
                else
                {
                    double x0 = w * Math.Abs(z0) / (Math.Abs(z0) + Math.Abs(z1));
                    double x1 = w - x0;
                    if (z0 > 0) { fill += z0 * x0 / 2; cut += -z1 * x1 / 2; }
                    else { cut += -z0 * x0 / 2; fill += z1 * x1 / 2; }
                }
            }
            return (cut, fill);
        }

        /// <summary>Имя объекта для подписей в ведомостях.</summary>
        public static string Name(DBObject o)
        {
            switch (o)
            {
                case Alignment a: return "Трасса «" + a.Name + "»";
                case FeatureLine f: return "Хар. линия «" + (string.IsNullOrEmpty(f.Name) ? f.Handle.ToString() : f.Name) + "»";
                case Parcel p: return "Участок «" + p.Name + "»";
                case Entity e: return e.GetRXClass().DxfName + " (слой " + e.Layer + ")";
                default: return o.Handle.ToString();
            }
        }
    }
}
