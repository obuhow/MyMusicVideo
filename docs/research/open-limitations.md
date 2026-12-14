# Открытые ограничения исследований (R1)

Ограничения, перенесённые из R1-T4 и предшествующих этапов. Не закрыты в
R1-T4.1; требуют разрешения до соответствующих экспериментов.

## L01 — F04 edit-list tolerance ±100 ms

- Evidence source: `reports/r1-t4/dataset-report.md`, `docs/research/media-timeline.md`.
- Affected experiment: EXP-001.
- Risk: допуск ±100 ms может скрыть реальную ошибку синхронизации AAC/edit list.
- Required resolution: устранить или обосновать порог до EXP-001.
- Blocking condition: нельзя считать F04 VALID/ground truth без независимого
  подтверждения.
- Status: OPEN.

## L02 — F04 unknown AAC initial priming

- Evidence source: `reports/r1-t4/dataset-report.md` (initial_padding null).
- Affected experiment: EXP-001.
- Risk: неизвестный priming делает F04 непригодным как подтверждённый Ground Truth.
- Required resolution: не использовать F04 как подтверждённый Ground Truth, пока
  priming не измерен независимо.
- Blocking condition: запрет использовать F04 GT в метриках EXP-001.
- Status: OPEN.

## L03 — F05 missing PTS depends on encoder/container

- Evidence source: `reports/r1-t4/dataset-report.md`, `docs/specs/001-synthetic-dataset.md`.
- Affected experiment: EXP-001.
- Risk: counts missing PTS (9/0/23 smoke, 33/0/95 full) зависят от FFmpeg/контейнера,
  не универсальны.
- Required resolution: учитывать в EXP-001 как поведение конкретного encoder/container.
- Blocking condition: не обобщать counts на другие инструменты.
- Status: OPEN.

## L04 — F07 lossy proxy MAE threshold

- Evidence source: `reports/r1-t4/dataset-report.md`.
- Affected experiment: EXP-001.
- Risk: MAE ceiling для lossy proxy не обоснован численно.
- Required resolution: обосновать порог до EXP-001.
- Blocking condition: нельзя принимать lossy proxy по необоснованному MAE.
- Status: OPEN.

## L05 — Shared audio.make_take generator/validator implementation

- Evidence source: `reports/r1-t4/dataset-report.md`, `src/mymusicvideo/synthetic/audio.py`.
- Affected experiment: EXP-002.
- Risk: генератор и валидатор разделяют реализацию; возможна общая ошибка.
- Required resolution: добавить независимые аналитические оракулы перед EXP-002.
- Blocking condition: EXP-002 не может полагаться только на make_take.
- Status: OPEN.

## L06 — Insufficient independent P05/P06 event correspondence validation

- Evidence source: `reports/r1-t4/dataset-report.md`, synthetic spec P05/P06.
- Affected experiment: EXP-003.
- Risk: соответствие событий в repeated/reordered сценариях недостаточно
  проверено независимо.
- Required resolution: устранить перед EXP-003.
- Blocking condition: EXP-003 не может использовать P05/P06 как GT без независимой
  проверки.
- Status: OPEN.