# Спецификация R1-T4 — Воспроизводимые синтетические наборы данных

Статус: R1 (инфраструктура), без алгоритмов синхронизации/монтажа.
Модуль: src/mymusicvideo/synthetic/
CLI: python -m mymusicvideo.synthetic generate|validate

## 1. Цель

Создавать детерминированные аудио/видео фикстуры с математически заданным
ground truth для будущих экспериментов (EXP-001...EXP-003). Пакет не реализует
исследуемые алгоритмы и не использует ML.

## 2. Семейства фикстур

- F01 — CFR видео при 24/25/30/29.97 fps (29.97 = 30000/1001).
- F02 — VFR видео с явными PTS (time_base 1/1000).
- F03 — H.264 с B-кадрами.
- F04 — PCM + AAC (MP4), edit-list вариант (UNSUPPORTED при недоказанной семантике);
  запись fixture обязательна и при неудачной генерации.
- F05 — AVI с возможным отсутствием packet PTS; packet PTS, decoded PTS и
  best-effort/reconstructed timestamps записываются раздельно.
- F06 — поток с ненулевым стартом (PTS offset).
- F07 — proxy-отображения (lossless/lossy/VFR->CFR).
- F08 — повреждённые файлы (truncated/invalid/partial).
- A01-A08 — аудио-сценарии (offset, drift, gain, noise, FIR, repeated, unrelated).
- P01-P06 — сценарии выравнивания исполнений (tempo, pause, missing, repeat, reorder).

## 3. Разделение свойств

Каждая фикстура содержит expected_properties, observed_properties, ground_truth,
validation_status (VALID/INVALID/UNSUPPORTED/EXPECTED_FAILURE).
ffprobe используется только для наблюдаемых свойств, не как ground truth.

Версия схемы 2 (`synthetic-v2`) разделяет `intended_frame_rate`,
`intended_timestamp_time_base`, наблюдаемые codec/stream time_base, целочисленные
PTS и рациональное presentation time. FPS не сохраняется в поле time_base.
VALID требует независимой проверки всех обязательных свойств семейства: ID и
числа кадров, PTS, VFR-интервалов, B-frame ordering, proxy mapping, аудио-
трансформаций и музыкальных соответствий. Отсутствие доказательства даёт INVALID
или UNSUPPORTED, а не VALID. Ground Truth при валидации не исправляется.

A07 содержит query и два фактических повтора с точными sample ranges; проверка —
прямое сравнение PCM на заданном overlap. A04 хранит target/analytic SNR отдельно
от SNR, измеренного на сохранённом PCM с учётом квантования. P02 использует
непрерывное кусочное tempo mapping с cumulative offsets.

## 4. Воспроизводимость

- seed (default 42), профиль smoke/full.
- CFR времена — точные рациональные n/fps.
- VFR — явные целочисленные PTS с рациональным time_base.
- Детерминированное кодирование: AVFMT_FLAG_BITEXACT + bitexact codec context;
  ffmpeg CLI с -bitexact.
- corrupt_file(mode="invalid") — детерминированный байтовый паттерн.
- Повторный запуск даёт идентичные SHA256 всех файлов.

## 5. Аудио-конвенция (R1-T3)

t_take = (t_master - offset_s) * (1 + drift), a = 1 + drift_ppm*1e-6.
Положительный offset означает, что take опережает master (отрицательный lag).
Циклический сдвиг не применяется.

## 6. Маркер кадра

Синхронизирующие биты + 32-битный ID кадра + CRC-8, кодируются блоками 8x8.
Независимый декодер читает яркость блоков.

## 7. Ограничения

- Нет алгоритмов синхронизации/монтажа и EXP-001/002/003.
- Нет новых зависимостей.
- Не коммитить сгенерированные медиа.