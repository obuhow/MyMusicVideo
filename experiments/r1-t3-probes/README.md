# R1-T3 — Technology Deep Research: исследовательские пробы

Одноразовые воспроизводимые пробы для технического обоснования будущих
экспериментов (EXP-001–003). Это **не** полноценные эксперименты и **не**
production-код. Успешный smoke-тест не подтверждает исследовательскую гипотезу.

## Окружение

- Системный FFmpeg/FFprobe 4.4.2 (`-version`), PyAV 17.1.0 (bundled FFmpeg 8.x).
- Python 3.10, `.venv` проекта (`uv sync --locked --group dev --group research`).
- Временные медиа пишутся в `/tmp/opencode/r1t3-media/`, в Git не попадают.
- Результаты агрегируются в `reports/r1-t3/probe-results.{json,csv}`.

## Скрипты

| Скрипт | Что проверяет | Выход |
|---|---|---|
| `probe001_timestamps.py` | PTS/DTS, presentation vs decode order, B-frames; ffprobe packets vs frames vs PyAV | `probe001_raw.json` |
| `probe002_vfr.py` | VFR: фактические интервалы PTS vs frame_index/avg_fps | `probe002_raw.json` |
| `probe003_xcorr.py` | FFT/NCC кросс-корреляция: ±lag, gain, шум, unrelated, периодический сигнал | `probe003_raw.json` |
| `probe004_drift.py` | Линейный drift часов (0/±100/±500 ppm), оконная оценка лагов | `probe004_raw.json` |
| `probe005_dtw.py` | DTW (librosa): монотонность, GT-ошибка, повтор куплета | `probe005_raw.json`, `figures/probe005_dtw_path.png` |
| `probe006_versions.py` | Версии libav* в PyAV vs системный FFmpeg | `probe006_raw.json` |
| `aggregate.py` | Сводка всех проб | `probe-results.json`, `probe-results.csv` |
| `common.py` | Общие утилиты (ffprobe JSON, rescaling, JSON-вывод) | — |

## Воспроизведение

```bash
uv sync --locked --group dev --group research
uv run python experiments/r1-t3-probes/probe001_timestamps.py
uv run python experiments/r1-t3-probes/probe002_vfr.py
uv run python experiments/r1-t3-probes/probe003_xcorr.py
uv run python experiments/r1-t3-probes/probe004_drift.py
uv run python experiments/r1-t3-probes/probe005_dtw.py
uv run python experiments/r1-t3-probes/probe006_versions.py
uv run python experiments/r1-t3-probes/aggregate.py
```

Суммарное время вычислительных проб < 1 минуты (лимит 10 минут соблюдён).
Личные медиа не используются; все сигналы синтетические и детерминированные
(seed зафиксирован в скриптах).

## Ограничения

- Пробы используют синтетику; перенос выводов на реальные записи — HYPOTHESIS.
- PROBE-001: первая попытка в AVI/mpeg4 дала отрицательный результат
  (11 пакетов без PTS) — задокументирован, финальный прогон сделан на MP4.
- PROBE-005: DTW по 12-мерной chroma; поведение других признаков
  (CENS, DLNCO) — предмет EXP-003.
- `common.py` и helpers проб покрыты тестами `tests/test_r1t3_helpers.py`.
