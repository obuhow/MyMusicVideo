---
name: sdd-implementation
description: Implement after specification with scope control, RED to GREEN evidence, regression preservation, and explicit deviations.
---

# sdd-implementation

## Purpose
Реализовывать только после спецификации, контролируя scope и сохраняя
регрессионные тесты.

## When to use
- После подтверждённой спецификации.
- При изменении кода в рамках задачи.

## Preconditions
- `task-bootstrap` выполнен.
- Спецификация и критерии приёмки известны.
- Тесты до изменения запущены (baseline count).

## Required sources
- `AGENTS.md`
- Релевантные ADR, protocols, specs.
- Существующие тесты и CI.

## Procedure
1. Зафиксировать baseline тестов (`tests before`).
2. Написать/обновить тесты для нового поведения (RED).
3. Реализовать минимальное изменение (GREEN).
4. Запустить полный набор тестов.
5. Проверить, что существующие fixtures/schemas/Ground Truth не изменились.
6. Зафиксировать отклонения от спецификации явно.
7. Запустить ruff и privacy audit.
8. Сохранить witness evidence (команды и результаты).

## Evidence
- RED → GREEN выводы тестов.
- Количество тестов до/после.
- Diff и команды проверки.

## Failure handling
- Если тесты падают — не объявлять успех.
- Если требуется выход за scope — остановиться и запросить подтверждение.
- Если отклонение от спецификации необходимо — документировать.

## Completion criteria
- Все тесты PASS.
- Ruff PASS.
- Privacy audit PASS.
- Отклонения явно зафиксированы.