using System;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Text;
using Autodesk.AutoCAD.ApplicationServices;
using Autodesk.AutoCAD.DatabaseServices;
using Autodesk.AutoCAD.EditorInput;
using Autodesk.AutoCAD.Geometry;

namespace VedomostiRU
{
    /// <summary>Вывод ведомости: таблица AutoCAD в чертеже и файл CSV для Excel.</summary>
    internal static class Output
    {
        private static double _textHeight = 2.5;
        private static bool _openExcel = true;

        public static void Emit(Document doc, Report r)
        {
            Editor ed = doc.Editor;
            if (r.Rows.Count == 0)
            {
                ed.WriteMessage("\nВедомость пуста — нет данных для вывода.");
                return;
            }

            ed.WriteMessage($"\n{r.Title}: строк — {r.Rows.Count}.");
            foreach (string n in r.Notes) ed.WriteMessage("\n  " + n);

            // 1. Таблица в чертеже
            var ppo = new PromptPointOptions("\nТочка вставки таблицы (левый верхний угол) <Enter — без таблицы>: ")
            {
                AllowNone = true
            };
            PromptPointResult ppr = ed.GetPoint(ppo);
            if (ppr.Status == PromptStatus.Cancel) return;
            if (ppr.Status == PromptStatus.OK)
            {
                var pdo = new PromptDoubleOptions("\nВысота текста в таблице")
                {
                    DefaultValue = _textHeight,
                    UseDefaultValue = true,
                    AllowNegative = false,
                    AllowZero = false
                };
                PromptDoubleResult pdr = ed.GetDouble(pdo);
                if (pdr.Status == PromptStatus.Cancel) return;
                if (pdr.Status == PromptStatus.OK) _textHeight = pdr.Value;

                Point3d pt = ppr.Value.TransformBy(ed.CurrentUserCoordinateSystem);
                try
                {
                    InsertTable(doc, r, pt, _textHeight);
                    ed.WriteMessage("\nТаблица вставлена в чертёж.");
                }
                catch (System.Exception ex)
                {
                    ed.WriteMessage("\nНе удалось вставить таблицу: " + ex.Message);
                }
            }

            // 2. Файл для Excel
            string path;
            try
            {
                path = WriteCsv(doc, r);
                ed.WriteMessage("\nФайл для Excel: " + path);
            }
            catch (System.Exception ex)
            {
                ed.WriteMessage("\nНе удалось сохранить файл для Excel: " + ex.Message);
                return;
            }

            var pko = new PromptKeywordOptions("\nОткрыть ведомость в Excel?");
            pko.Keywords.Add("Yes", "Да", "Да");
            pko.Keywords.Add("No", "Нет", "Нет");
            pko.Keywords.Default = _openExcel ? "Yes" : "No";
            pko.AllowNone = true;
            PromptResult pkr = ed.GetKeywords(pko);
            if (pkr.Status == PromptStatus.OK || pkr.Status == PromptStatus.None)
            {
                string kw = pkr.Status == PromptStatus.None ? pko.Keywords.Default : pkr.StringResult;
                _openExcel = kw == "Yes";
                if (_openExcel)
                {
                    try { Process.Start(new ProcessStartInfo(path) { UseShellExecute = true }); }
                    catch (System.Exception ex) { ed.WriteMessage("\nНе удалось открыть файл: " + ex.Message); }
                }
            }
        }

        private static void InsertTable(Document doc, Report r, Point3d position, double h)
        {
            Database db = doc.Database;
            int cols = r.Columns;
            int dataRows = r.Rows.Count + r.Totals.Count;
            int headerRows = 2; // название + шапка
            int rows = headerRows + dataRows;

            using (doc.LockDocument())
            using (Transaction tr = db.TransactionManager.StartTransaction())
            {
                var table = new Table();
                table.SetDatabaseDefaults(db);
                table.TableStyle = db.Tablestyle;
                table.SetSize(rows, cols);
                table.Position = position;

                // Ширины колонок по самому длинному тексту
                var widths = new double[cols];
                for (int c = 0; c < cols; c++)
                {
                    int maxChars = r.Headers[c].Split('\n').Max(s => s.Length);
                    foreach (string[] row in r.Rows.Concat(r.Totals))
                        maxChars = Math.Max(maxChars, row[c].Length);
                    widths[c] = Math.Max(maxChars * h * 0.85 + h * 2.0, h * 6.0);
                }

                // Название
                table.MergeCells(CellRange.Create(table, 0, 0, 0, cols - 1));
                SetCell(table, 0, 0, r.Title, h * 1.2, CellAlignment.MiddleCenter);
                table.Rows[0].Height = h * 3.0;

                // Шапка
                int headerLines = r.Headers.Max(s => s.Split('\n').Length);
                for (int c = 0; c < cols; c++)
                    SetCell(table, 1, c, r.Headers[c].Replace("\n", "\\P"), h, CellAlignment.MiddleCenter);
                table.Rows[1].Height = h * (1.7 * headerLines + 1.0);

                int ri = headerRows;
                foreach (string[] row in r.Rows)
                {
                    for (int c = 0; c < cols; c++)
                        SetCell(table, ri, c, row[c], h, CellAlignment.MiddleCenter);
                    table.Rows[ri].Height = h * 2.0;
                    ri++;
                }
                foreach (string[] row in r.Totals)
                {
                    for (int c = 0; c < cols; c++)
                        SetCell(table, ri, c, string.IsNullOrEmpty(row[c]) ? "" : "{\\fArial|b1;" + row[c] + "}", h, CellAlignment.MiddleCenter);
                    table.Rows[ri].Height = h * 2.0;
                    ri++;
                }

                for (int c = 0; c < cols; c++)
                    table.Columns[c].Width = widths[c];

                table.GenerateLayout();

                var btr = (BlockTableRecord)tr.GetObject(db.CurrentSpaceId, OpenMode.ForWrite);
                btr.AppendEntity(table);
                tr.AddNewlyCreatedDBObject(table, true);
                tr.Commit();
            }
        }

        private static void SetCell(Table t, int row, int col, string text, double h, CellAlignment align)
        {
            Cell cell = t.Cells[row, col];
            cell.TextHeight = h;
            cell.Alignment = align;
            cell.TextString = text ?? "";
        }

        private static string WriteCsv(Document doc, Report r)
        {
            string dir, baseName;
            if (doc.IsNamedDrawing && !string.IsNullOrEmpty(doc.Name) && File.Exists(doc.Name))
            {
                dir = Path.GetDirectoryName(doc.Name);
                baseName = Path.GetFileNameWithoutExtension(doc.Name);
            }
            else
            {
                dir = Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments);
                baseName = "Чертеж";
            }
            dir = Path.Combine(dir, "Ведомости");
            Directory.CreateDirectory(dir);

            string file = $"{baseName}_{r.FileTag}_{DateTime.Now:yyyyMMdd_HHmmss}.csv";
            foreach (char ch in Path.GetInvalidFileNameChars()) file = file.Replace(ch, '_');
            string path = Path.Combine(dir, file);

            var sb = new StringBuilder();
            sb.AppendLine(Csv(r.Title));
            if (!string.IsNullOrEmpty(r.Subtitle)) sb.AppendLine(Csv(r.Subtitle));
            sb.AppendLine();
            sb.AppendLine(string.Join(";", r.Headers.Select(s => Csv(s.Replace("\n", " ")))));
            foreach (string[] row in r.Rows) sb.AppendLine(string.Join(";", row.Select(Csv)));
            foreach (string[] row in r.Totals) sb.AppendLine(string.Join(";", row.Select(Csv)));
            if (r.Notes.Count > 0)
            {
                sb.AppendLine();
                foreach (string n in r.Notes) sb.AppendLine(Csv(n));
            }

            // UTF-8 с BOM — Excel правильно открывает кириллицу; разделитель ";" — для русской локали.
            File.WriteAllText(path, sb.ToString(), new UTF8Encoding(true));
            return path;
        }

        private static string Csv(string s)
        {
            if (string.IsNullOrEmpty(s)) return "";
            bool quote = s.IndexOfAny(new[] { ';', '"', '\n', '\r' }) >= 0;
            // Числа с десятичной запятой Excel (русская локаль) распознаёт как числа.
            return quote ? "\"" + s.Replace("\"", "\"\"") + "\"" : s;
        }
    }
}
