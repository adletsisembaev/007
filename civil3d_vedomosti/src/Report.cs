using System;
using System.Collections.Generic;

namespace VedomostiRU
{
    /// <summary>Табличная ведомость: заголовок, шапка, строки и итоговые строки.</summary>
    internal sealed class Report
    {
        public Report(string title, string fileTag, params string[] headers)
        {
            Title = title;
            FileTag = fileTag;
            Headers = headers;
        }

        /// <summary>Название ведомости (первая строка таблицы).</summary>
        public string Title { get; }

        /// <summary>Короткое имя для файла Excel.</summary>
        public string FileTag { get; }

        /// <summary>Подзаголовок: объект, исходные данные (вторая строка CSV, примечание в таблице).</summary>
        public string Subtitle { get; set; }

        /// <summary>Шапка. Перенос строки внутри ячейки — символ '\n'.</summary>
        public string[] Headers { get; }

        public List<string[]> Rows { get; } = new List<string[]>();

        /// <summary>Строки "Итого" — выводятся жирным в конце таблицы.</summary>
        public List<string[]> Totals { get; } = new List<string[]>();

        /// <summary>Примечания (выводятся в Excel и в командную строку).</summary>
        public List<string> Notes { get; } = new List<string>();

        public int Columns => Headers.Length;

        public void Add(params string[] cells)
        {
            Rows.Add(Normalize(cells));
        }

        public void AddTotal(params string[] cells)
        {
            Totals.Add(Normalize(cells));
        }

        private string[] Normalize(string[] cells)
        {
            var r = new string[Columns];
            for (int i = 0; i < Columns; i++)
                r[i] = i < cells.Length ? (cells[i] ?? "") : "";
            return r;
        }
    }
}
