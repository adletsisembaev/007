using System;
using Autodesk.AutoCAD.ApplicationServices;
using Autodesk.AutoCAD.DatabaseServices;
using Autodesk.AutoCAD.EditorInput;
using Autodesk.AutoCAD.Runtime;
using VedomostiRU.Reports;
using AcApp = Autodesk.AutoCAD.ApplicationServices.Core.Application;

[assembly: ExtensionApplication(typeof(VedomostiRU.Plugin))]
[assembly: CommandClass(typeof(VedomostiRU.Commands))]

namespace VedomostiRU
{
    public sealed class Plugin : IExtensionApplication
    {
        public void Initialize()
        {
            try
            {
                AcApp.DocumentManager.MdiActiveDocument?.Editor.WriteMessage(
                    "\nВедомости RU загружены. Команда VED — список всех ведомостей.");
            }
            catch { }
        }

        public void Terminate() { }
    }

    /// <summary>Команды ведомостей. Имена латиницей — их удобно указывать в Инструментарии (Toolbox).</summary>
    public sealed class Commands
    {
        private delegate Report Builder(Editor ed, Transaction tr);

        private static readonly (string cmd, string title, string group, Action run)[] Menu =
        {
            ("VED_UGLY",        "Ведомость углов поворота, прямых и кривых", "Трассы",       () => Run(AlignmentReports.AnglesStraightsCurves)),
            ("VED_KRIVYE",      "Ведомость кривых",                          "Трассы",       () => Run(AlignmentReports.CurvesReport)),
            ("VED_ELEMENTY",    "Ведомость элементов трассы",                "Трассы",       () => Run(AlignmentReports.Elements)),
            ("VED_RAZBIVKA",    "Разбивочная ведомость (координаты пикетов)","Трассы",       () => Run(AlignmentReports.Stakeout)),
            ("VED_RAZMERY",     "Ведомость размеров (расстояний от оси)",    "Трассы",       () => Run(AlignmentReports.Widths)),
            ("VED_PROFIL",      "Ведомость элементов продольного профиля",   "Профили",      () => Run(ProfileReports.VerticalCurves)),
            ("VED_OTMETKI",     "Попикетная ведомость отметок",              "Профили",      () => Run(ProfileReports.Elevations)),
            ("VED_OBYEMY_PK",   "Попикетная ведомость объёмов земляных работ","Объёмы",      () => Run(SurfaceReports.StationVolumes)),
            ("VED_PLANIROVKA",  "Ведомость объёмов планировки",              "Объёмы",       () => RunDoc(SurfaceReports.Grading)),
            ("VED_KARTOGRAMMA", "Картограмма земляных масс",                 "Объёмы",       () => Run(SurfaceReports.Cartogram)),
            ("VED_POVERHNOSTI", "Ведомость характеристик поверхностей",      "Поверхности",  () => Run(SurfaceReports.SurfaceStats)),
            ("VED_TOCHKI",      "Ведомость координат точек",                 "Точки",        () => Run(ObjectReports.Points)),
            ("VED_UCHASTKI",    "Ведомость площадей участков",               "Участки",      () => Run(ObjectReports.Parcels)),
            ("VED_KATALOG",     "Каталог координат (поворотные точки)",      "Участки",      () => Run(ObjectReports.Catalog)),
            ("VED_HARLINII",    "Ведомость характерных линий",               "Хар. линии",   () => Run(ObjectReports.FeatureLines)),
            ("VED_KOLODCY",     "Ведомость колодцев",                        "Сети",         () => Run(ObjectReports.Structures)),
            ("VED_TRUBY",       "Ведомость трубопроводов",                   "Сети",         () => Run(ObjectReports.Pipes)),
        };

        [CommandMethod("VEDOMOSTI", "VED", CommandFlags.Modal)]
        public void ShowMenu()
        {
            Editor ed = AcApp.DocumentManager.MdiActiveDocument.Editor;
            ed.WriteMessage("\n================ ВЕДОМОСТИ RU ================");
            string group = null;
            for (int i = 0; i < Menu.Length; i++)
            {
                if (Menu[i].group != group)
                {
                    group = Menu[i].group;
                    ed.WriteMessage($"\n  --- {group} ---");
                }
                ed.WriteMessage($"\n  {i + 1,2}. {Menu[i].title}  ({Menu[i].cmd})");
            }
            var pio = new PromptIntegerOptions("\nНомер ведомости")
            {
                LowerLimit = 1,
                UpperLimit = Menu.Length,
                AllowNone = true
            };
            PromptIntegerResult r = ed.GetInteger(pio);
            if (r.Status != PromptStatus.OK) return;
            Menu[r.Value - 1].run();
        }

        [CommandMethod("VEDOMOSTI", "VED_UGLY", CommandFlags.Modal)]        public void Ugly() => Run(AlignmentReports.AnglesStraightsCurves);
        [CommandMethod("VEDOMOSTI", "VED_KRIVYE", CommandFlags.Modal)]      public void Krivye() => Run(AlignmentReports.CurvesReport);
        [CommandMethod("VEDOMOSTI", "VED_ELEMENTY", CommandFlags.Modal)]    public void Elementy() => Run(AlignmentReports.Elements);
        [CommandMethod("VEDOMOSTI", "VED_RAZBIVKA", CommandFlags.Modal)]    public void Razbivka() => Run(AlignmentReports.Stakeout);
        [CommandMethod("VEDOMOSTI", "VED_RAZMERY", CommandFlags.Modal)]     public void Razmery() => Run(AlignmentReports.Widths);
        [CommandMethod("VEDOMOSTI", "VED_PROFIL", CommandFlags.Modal)]      public void Profil() => Run(ProfileReports.VerticalCurves);
        [CommandMethod("VEDOMOSTI", "VED_OTMETKI", CommandFlags.Modal)]     public void Otmetki() => Run(ProfileReports.Elevations);
        [CommandMethod("VEDOMOSTI", "VED_OBYEMY_PK", CommandFlags.Modal)]   public void ObyemyPk() => Run(SurfaceReports.StationVolumes);
        [CommandMethod("VEDOMOSTI", "VED_PLANIROVKA", CommandFlags.Modal)]  public void Planirovka() => RunDoc(SurfaceReports.Grading);
        [CommandMethod("VEDOMOSTI", "VED_KARTOGRAMMA", CommandFlags.Modal)] public void Kartogramma() => Run(SurfaceReports.Cartogram);
        [CommandMethod("VEDOMOSTI", "VED_POVERHNOSTI", CommandFlags.Modal)] public void Poverhnosti() => Run(SurfaceReports.SurfaceStats);
        [CommandMethod("VEDOMOSTI", "VED_TOCHKI", CommandFlags.Modal)]      public void Tochki() => Run(ObjectReports.Points);
        [CommandMethod("VEDOMOSTI", "VED_UCHASTKI", CommandFlags.Modal)]    public void Uchastki() => Run(ObjectReports.Parcels);
        [CommandMethod("VEDOMOSTI", "VED_KATALOG", CommandFlags.Modal)]     public void Katalog() => Run(ObjectReports.Catalog);
        [CommandMethod("VEDOMOSTI", "VED_HARLINII", CommandFlags.Modal)]    public void Harlinii() => Run(ObjectReports.FeatureLines);
        [CommandMethod("VEDOMOSTI", "VED_KOLODCY", CommandFlags.Modal)]     public void Kolodcy() => Run(ObjectReports.Structures);
        [CommandMethod("VEDOMOSTI", "VED_TRUBY", CommandFlags.Modal)]       public void Truby() => Run(ObjectReports.Pipes);

        private static void Run(Builder build)
        {
            Document doc = AcApp.DocumentManager.MdiActiveDocument;
            if (doc == null) return;
            Editor ed = doc.Editor;
            Report report;
            try
            {
                using (Transaction tr = doc.Database.TransactionManager.StartTransaction())
                {
                    report = build(ed, tr);
                    tr.Commit();
                }
            }
            catch (CancelException) { ed.WriteMessage("\n*Отмена*"); return; }
            catch (System.Exception ex) { ed.WriteMessage("\nОшибка: " + ex.Message); return; }

            if (report != null) Output.Emit(doc, report);
        }

        private static void RunDoc(Action<Document> action)
        {
            Document doc = AcApp.DocumentManager.MdiActiveDocument;
            if (doc == null) return;
            try { action(doc); }
            catch (CancelException) { doc.Editor.WriteMessage("\n*Отмена*"); }
            catch (System.Exception ex) { doc.Editor.WriteMessage("\nОшибка: " + ex.Message); }
        }
    }
}
