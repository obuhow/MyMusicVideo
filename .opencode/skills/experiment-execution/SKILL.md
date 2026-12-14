---
name: experiment-execution
description: Execute experiments reproducibly and record raw results, environment, resources, and negative outcomes.
---

# experiment-execution

## Purpose
Выполнить эксперимент воспроизводимо и сохранить сырые результаты, окружение,
ресурсы и отрицательные результаты.

## When to use
- После утверждённого дизайна эксперимента.
- При повторном прогоне для проверки воспроизводимости.

## Preconditions
- Дизайн эксперимента утверждён.
- Dataset и Ground Truth доступны.
- `task-bootstrap` выполнен.

## Required sources
- `docs/protocols/experiment-template.md`
- `docs/protocols/evaluation.md`
- `docs/protocols/privacy.md`
- Спецификация эксперимента.

## Procedure
1. Зафиксировать Git SHA, версии зависимостей, seed, команды.
2. Сохранить Environment report (санитизированный).
3. Запустить минимум требуемое число прогонов.
4. Сохранить сырые результаты без перезаписи.
5. Записать intended vs observed properties.
6. Зафиксировать ресурсы: время, RAM, ограничения.
7. Записать отрицательные результаты.
8. Не менять критерии приёмки после просмотра результатов.

## Evidence
- Сырые логи/CSV/JSON и их контрольные суммы.
- Environment report.
- Агрегированные таблицы с методом агрегации.
- JUnit XML при наличии тестов.

## Failure handling
- При падении прогона сохранить лог и причину.
- При превышении ресурсов зафиксировать как диагностируемое событие.
- Не удалять неудачные прогоны.

## Completion criteria
- Все прогоны выполнены или явно отмечены `NOT RUN`.
- Сырые данные сохранены и воспроизводимы.
- Отчёт содержит вывод и ограничения.