---
name: agent-telemetry
description: Record structured task metadata for Agent Research Lab without inventing measurements.
---

# agent-telemetry

## Purpose
Сохранять структурированные метаданные задачи для Agent Research Lab.

## When to use
- В начале и конце задачи.
- При коммите/PR и приёмке.

## Preconditions
- `task-bootstrap` выполнен.
- Известен Task ID.

## Required sources
- `docs/templates/agent-telemetry.json`
- `AGENTS.md`

## SHA semantics
- `base_sha` — базовый SHA задачи.
- `candidate_sha` — SHA кандидата, проходящего приёмку/аудит. Это не SHA
  коммита, содержащего сам telemetry-файл: коммит не может содержать свой
  собственный SHA. Финальный SHA фиксируется во внешнем артефакте (чат-отчёт,
  CI artifact) или в `final_sha_recorded_in`.
- `rejected_candidate_sha` — SHA отклонённого кандидата при rework.
- `final_sha_recorded_in` — где записан финальный SHA (например, "chat report",
  "CI artifact").

## Procedure
1. Заполнить шаблон telemetry JSON.
2. Записать Task ID, тип задачи, модель и provider (если известны).
3. Записать Base и candidate SHA.
4. Записать время старта/окончания и длительность.
5. Записать токены, запросы, 429, throttling, compaction, если доступны.
6. Записать tests before/after и RED → GREEN evidence.
7. Записать acceptance status, first-pass acceptance, escaped defects, rework count.
8. Записать blockers и deviations.
9. Недоступные значения помечать `UNKNOWN` или `null`; не выдумывать.

## Evidence
- `reports/r1-t4.1/agent-telemetry.json` или аналог.
- Ссылки на коммиты/CI.

## Failure handling
- Если метрика недоступна — `UNKNOWN`/`null`.
- Не подменять отсутствующие данные оценками.

## Completion criteria
- Telemetry JSON заполнен по шаблону.
- Нет выдуманных измерений.