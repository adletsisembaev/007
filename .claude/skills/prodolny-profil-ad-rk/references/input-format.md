# Формат project.json

Пикет — строка `"12+34.50"` или число целого пикета. Длины и отметки в метрах. Запятая и точка равнозначны. Полный образец: `assets/example.json`.

## Обязательно

| Поле | Что |
|---|---|
| `road.category` | `I-а`, `I-б`, `II`, `III`, `IV`, `V` (кириллические «а», «б») |
| `ground` | список `{pk, z}` или имя файла CSV/XLSX рядом с JSON: столбец 1 — пикет, столбец 2 — отметка |
| `design.vertices` | вершины по тангентам `{pk, z, R}`; у первой и последней R не нужен. R всегда положительный |

## Дорога: `road`

`terrain`: `основные` (по умолчанию), `пересеченная`, `горная`. `territory`: `незастроенная` (форма 6) или `застроенная` (форма 5). `design_speed`: если отличается от таблицы 3.
Для проверок: `snow_height_5pct` (hs), `edge_drop` (на сколько бровка ниже проектной линии), `climate_zone` (`III`, `IV`, `V`), `subgrade_soil` (`песок мелкий`, `песок пылеватый`, `суглинок легкий`, `суглинок пылеватый`; что входит в группу — в `assets/norms_rk.json`).

`category: "IV-в"`: `design_speed` 30, 40, 50 или 60 обязательно, пределы встроены.

Промышленная дорога: `category: "промышленная"`, обязательно `design_speed`; `limits: {i_max, R_plan, R_crest, R_sag, source}` заменяют таблицу 8 (можно часть полей, работает для любой категории).

## Листы

`style`: `gost` или `org`. `soil_extrapolate: true` (только `org`) продлевает слои за крайние скважины с предупреждением. `route_marks: {start, end}` — подписи начала и конца трассы (`org`).

`scales`: `horizontal`, `vertical`, `soil`, `sheet_length_m`.
`broken_pickets`: `[{"pk": 3, "length": 104}]` — неправильный пикет ПК3 длиной 104 м.
`title_block`: `code`, `object`, `road`, `company`, `stage`, `first_sheet`, `sheets`, `signers: [{role, name, date}]`.

## Графы таблицы

| Поле | Запись |
|---|---|
| `plan` | `{type: "прямая", start, end, azimuth}` или `{type: "кривая", start, end, R, L, angle, turn: "право"/"лево"}`. L — переходная; разные — `L1`, `L2`. start и end вместе с переходными |
| `plan`, излом | `{type: "угол", pk, name, angle, turn}` — поворот без кривой |
| `moisture` | `{start, end, type}` |
| `cross_sections.left` / `.right` | `{start, end, type}` |
| `ditches.left` / `.right` | `{start, end, lining, z_start, z_end}` |
| `situation` | `{start, end, side: "слева"/"справа", name}` |
| `crossings` | `{pk, name}` — ручей, дорога, линия связи в ситуационном плане |

## Объекты на профиле

| Поле | Запись |
|---|---|
| `structures` | `{pk, name, kind, z_bottom, height, width, water_level, side}`; kind: `труба`, `мост`, `примыкание`, `пересечение` |
| `utilities` | `{pk, name, position: "над"/"под", z}` |
| `benchmarks` | `{pk, name, z, note}` |
| `soils` | `{ige, group, name}` |
| `boreholes` | `{pk, name, layers: [{ige, bottom}], gwl_depth, gwl_date}`; bottom — глубина подошвы от поверхности |
| `control_points` | `{pk, z_min, z_max, reason}` |
