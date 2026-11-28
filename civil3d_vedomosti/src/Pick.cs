using System;
using System.Collections.Generic;
using System.Linq;
using Autodesk.AutoCAD.DatabaseServices;
using Autodesk.AutoCAD.EditorInput;
using Autodesk.Civil.ApplicationServices;
using Autodesk.Civil.DatabaseServices;
using CivSurface = Autodesk.Civil.DatabaseServices.Surface;

namespace VedomostiRU
{
    /// <summary>Отмена команды пользователем.</summary>
    internal sealed class CancelException : System.Exception
    {
        public CancelException() : base("Отменено пользователем") { }
    }

    /// <summary>Запросы в командной строке.</summary>
    internal static class Pick
    {
        private static readonly Dictionary<string, double> Remembered = new Dictionary<string, double>();

        // ---------- Выбор объектов Civil 3D ----------

        public static ObjectId Alignment(Editor ed, Transaction tr)
        {
            var ids = CivilApplication.ActiveDocument.GetAlignmentIds().Cast<ObjectId>().ToList();
            return PickOrList<Alignment>(ed, tr, "трассу", ids, o => ((Alignment)o).Name);
        }

        public static ObjectId Surface(Editor ed, Transaction tr, string what)
        {
            var ids = CivilApplication.ActiveDocument.GetSurfaceIds().Cast<ObjectId>()
                .Where(id => !((CivSurface)tr.GetObject(id, OpenMode.ForRead)).IsVolumeSurface).ToList();
            return PickOrList<CivSurface>(ed, tr, what, ids, o => ((CivSurface)o).Name);
        }

        public static ObjectId Profile(Editor ed, Transaction tr, Alignment al, string what, bool allowNone = false, params ProfileType[] preferred)
        {
            var ids = al.GetProfileIds().Cast<ObjectId>().ToList();
            if (ids.Count == 0)
            {
                if (allowNone) return ObjectId.Null;
                throw new InvalidOperationException($"У трассы «{al.Name}» нет профилей.");
            }
            var list = ids.Select(id => (Profile)tr.GetObject(id, OpenMode.ForRead)).ToList();

            ed.WriteMessage($"\nПрофили трассы «{al.Name}»:");
            int def = -1;
            for (int i = 0; i < list.Count; i++)
            {
                ed.WriteMessage($"\n  {i + 1}. {list[i].Name} ({ProfileTypeName(list[i].ProfileType)})");
                if (def < 0 && preferred.Contains(list[i].ProfileType)) def = i;
            }
            if (def < 0) def = 0;

            var pio = new PromptIntegerOptions($"\nНомер профиля — {what}" + (allowNone ? " (0 — не использовать)" : ""))
            {
                LowerLimit = allowNone ? 0 : 1,
                UpperLimit = list.Count,
                DefaultValue = def + 1,
                UseDefaultValue = true
            };
            PromptIntegerResult pir = ed.GetInteger(pio);
            if (pir.Status != PromptStatus.OK) throw new CancelException();
            if (pir.Value == 0) return ObjectId.Null;
            return ids[pir.Value - 1];
        }

        public static ObjectId SampleLineGroup(Editor ed, Transaction tr, Alignment al)
        {
            var ids = al.GetSampleLineGroupIds().Cast<ObjectId>().ToList();
            if (ids.Count == 0) return ObjectId.Null;
            if (ids.Count == 1) return ids[0];
            ed.WriteMessage("\nГруппы линий сечений:");
            for (int i = 0; i < ids.Count; i++)
                ed.WriteMessage($"\n  {i + 1}. {((SampleLineGroup)tr.GetObject(ids[i], OpenMode.ForRead)).Name}");
            int n = Integer(ed, "Номер группы линий сечений", 1, 1, ids.Count);
            return ids[n - 1];
        }

        public static string ProfileTypeName(ProfileType t)
        {
            switch (t)
            {
                case ProfileType.EG: return "по поверхности";
                case ProfileType.FG: return "проектный";
                case ProfileType.File: return "из файла";
                case ProfileType.CorridorFeature: return "по коридору";
                case ProfileType.OffsetProfile: return "смещённый";
                case ProfileType.Superimposed: return "наложенный";
                case ProfileType.CurbReturnProfile: return "бортовой";
                default: return t.ToString();
            }
        }

        private static ObjectId PickOrList<T>(Editor ed, Transaction tr, string what, List<ObjectId> ids, Func<DBObject, string> name)
            where T : DBObject
        {
            if (ids.Count == 0) throw new InvalidOperationException($"В чертеже нет объектов: {what}.");

            var peo = new PromptEntityOptions($"\nВыберите {what} или [Список]: ");
            peo.SetRejectMessage("\nОбъект не подходит.");
            peo.AddAllowedClass(typeof(T), false);
            peo.Keywords.Add("List", "Список", "Список");
            peo.AllowNone = true;
            PromptEntityResult per = ed.GetEntity(peo);

            if (per.Status == PromptStatus.OK) return per.ObjectId;
            if (per.Status != PromptStatus.Keyword && per.Status != PromptStatus.None) throw new CancelException();

            ed.WriteMessage($"\nДоступно ({what}):");
            for (int i = 0; i < ids.Count; i++)
                ed.WriteMessage($"\n  {i + 1}. {name(tr.GetObject(ids[i], OpenMode.ForRead))}");
            int n = Integer(ed, "Введите номер", 1, 1, ids.Count);
            return ids[n - 1];
        }

        /// <summary>Выбор нескольких объектов заданных типов (рамкой или по одному).</summary>
        public static List<ObjectId> Many(Editor ed, string message, bool allowEmpty, params string[] dxfNames)
        {
            var pso = new PromptSelectionOptions { MessageForAdding = message, AllowDuplicates = false };
            SelectionFilter filter = dxfNames.Length > 0
                ? new SelectionFilter(new[] { new TypedValue((int)DxfCode.Start, string.Join(",", dxfNames)) })
                : null;
            PromptSelectionResult psr = filter == null ? ed.GetSelection(pso) : ed.GetSelection(pso, filter);
            if (psr.Status == PromptStatus.OK) return psr.Value.GetObjectIds().ToList();
            if (allowEmpty && (psr.Status == PromptStatus.Error || psr.Status == PromptStatus.None)) return new List<ObjectId>();
            throw new CancelException();
        }

        // ---------- Числа и ключевые слова ----------

        public static double Double(Editor ed, string message, double def, bool allowNegative = false, bool allowZero = false, string memoryKey = null)
        {
            if (memoryKey != null && Remembered.TryGetValue(memoryKey, out double m)) def = m;
            var pdo = new PromptDoubleOptions("\n" + message)
            {
                DefaultValue = def,
                UseDefaultValue = true,
                AllowNegative = allowNegative,
                AllowZero = allowZero
            };
            PromptDoubleResult r = ed.GetDouble(pdo);
            if (r.Status != PromptStatus.OK) throw new CancelException();
            if (memoryKey != null) Remembered[memoryKey] = r.Value;
            return r.Value;
        }

        public static int Integer(Editor ed, string message, int def, int min, int max)
        {
            var pio = new PromptIntegerOptions("\n" + message)
            {
                DefaultValue = def,
                UseDefaultValue = true,
                LowerLimit = min,
                UpperLimit = max
            };
            PromptIntegerResult r = ed.GetInteger(pio);
            if (r.Status != PromptStatus.OK) throw new CancelException();
            return r.Value;
        }

        /// <summary>Ключевые слова: пары (глобальное имя, русское имя). Возвращает глобальное имя.</summary>
        public static string Keyword(Editor ed, string message, string defaultGlobal, params (string global, string local)[] options)
        {
            var pko = new PromptKeywordOptions("\n" + message);
            foreach (var o in options) pko.Keywords.Add(o.global, o.local, o.local);
            pko.Keywords.Default = defaultGlobal;
            pko.AllowNone = true;
            PromptResult r = ed.GetKeywords(pko);
            if (r.Status == PromptStatus.None) return defaultGlobal;
            if (r.Status != PromptStatus.OK) throw new CancelException();
            return r.StringResult;
        }

        public static bool YesNo(Editor ed, string message, bool def)
        {
            return Keyword(ed, message, def ? "Yes" : "No", ("Yes", "Да"), ("No", "Нет")) == "Yes";
        }

        /// <summary>Запрос диапазона пикетажа (по умолчанию — вся трасса).</summary>
        public static (double from, double to) StationRange(Editor ed, double start, double end)
        {
            double a = Double(ed, $"Начальный пикетаж, м ({Fmt.Pk(start)})", Math.Round(start, 3), true, true);
            double b = Double(ed, $"Конечный пикетаж, м ({Fmt.Pk(end)})", Math.Round(end, 3), true, true);
            a = Math.Max(a, start);
            b = Math.Min(b, end);
            if (b <= a) throw new InvalidOperationException("Неверный диапазон пикетажа.");
            return (a, b);
        }
    }
}
