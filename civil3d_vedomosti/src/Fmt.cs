using System;
using System.Globalization;

namespace VedomostiRU
{
    /// <summary>Форматирование чисел, пикетажа и углов по принятым в РФ правилам.</summary>
    internal static class Fmt
    {
        public static readonly CultureInfo Ru = CultureInfo.GetCultureInfo("ru-RU");

        /// <summary>Число с заданным количеством знаков после запятой (десятичная запятая, без разделителя тысяч).</summary>
        public static string N(double v, int digits = 2)
        {
            if (double.IsNaN(v) || double.IsInfinity(v)) return "";
            double r = Math.Round(v, digits);
            if (r == 0) r = 0; // убираем "-0,00"
            return r.ToString("F" + digits, Ru);
        }

        /// <summary>Число со знаком "+" для положительных значений (рабочие отметки).</summary>
        public static string Signed(double v, int digits = 2)
        {
            if (double.IsNaN(v)) return "";
            string s = N(v, digits);
            return Math.Round(v, digits) > 0 ? "+" + s : s;
        }

        /// <summary>Пикетаж в формате ПК12+34,56 (пикет 100 м).</summary>
        public static string Pk(double station)
        {
            if (double.IsNaN(station)) return "";
            string sign = station < 0 ? "-" : "";
            double a = Math.Abs(station);
            a = Math.Round(a, 2);
            long pk = (long)Math.Floor(a / 100.0 + 1e-9);
            double plus = Math.Round(a - pk * 100.0, 2);
            if (plus >= 100.0) { pk++; plus = 0; }
            return sign + "ПК" + pk.ToString(Ru) + "+" + plus.ToString("00.00", Ru);
        }

        /// <summary>Угол (радианы) в виде 12°34'56".</summary>
        public static string Dms(double rad, bool seconds = true)
        {
            if (double.IsNaN(rad)) return "";
            double deg = Math.Abs(rad) * 180.0 / Math.PI;
            string sign = rad < 0 ? "-" : "";
            if (seconds)
            {
                long total = (long)Math.Round(deg * 3600.0);
                long d = total / 3600, m = (total % 3600) / 60, s = total % 60;
                return $"{sign}{d}°{m:00}'{s:00}\"";
            }
            else
            {
                long total = (long)Math.Round(deg * 60.0);
                long d = total / 60, m = total % 60;
                return $"{sign}{d}°{m:00}'";
            }
        }

        /// <summary>Дирекционный угол (от севера по часовой стрелке) по приращениям координат, радианы [0; 2π).</summary>
        public static double Azimuth(double dEast, double dNorth)
        {
            double a = Math.Atan2(dEast, dNorth);
            if (a < 0) a += 2 * Math.PI;
            return a;
        }

        /// <summary>Румб по дирекционному углу, например "СВ: 45°30'".</summary>
        public static string Rumb(double az)
        {
            if (double.IsNaN(az)) return "";
            double d = az * 180.0 / Math.PI;
            string q; double r;
            if (d < 90) { q = "СВ"; r = d; }
            else if (d < 180) { q = "ЮВ"; r = 180 - d; }
            else if (d < 270) { q = "ЮЗ"; r = d - 180; }
            else { q = "СЗ"; r = 360 - d; }
            return q + ": " + Dms(r * Math.PI / 180.0, false);
        }

        /// <summary>Нормализация угла в диапазон (-π; π].</summary>
        public static double NormPi(double a)
        {
            while (a <= -Math.PI) a += 2 * Math.PI;
            while (a > Math.PI) a -= 2 * Math.PI;
            return a;
        }
    }
}
