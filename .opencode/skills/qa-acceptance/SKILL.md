---
name: qa-acceptance
description: Independently verify requirements, distinguish self-report from acceptance, audit privacy and CI evidence.
---

# qa-acceptance

## Purpose
Независимо проверить требования и отличить самоотчёт реализации от приёмки.

## When to use
- Перед коммитом/PR.
- При финальной проверке задачи.
- При подозрении на ложный PASS.

## Preconditions
- Реализация завершена.
- Известен Base SHA и список требований.

## Required sources
- Задание на задачу.
- `AGENTS.md`, ADR, protocols, specs.
- Тесты и CI конфигурация.
- `scripts/qa.py`, `scripts/privacy_audit.py`.

## Procedure
1. Построить traceability matrix: требование → реализация → доказательство.
2. Проверить независимо (не полагаться на самоотчёт).
3. Оценить риски ложного PASS.
4. Выполнить mutation tests, где применимо.
5. Провести privacy audit.
6. Проверить exact-SHA CI.
7. Собрать доступное test evidence. Если hosted JUnit не публикуется, проверять
   hosted run и доступные отчёты; локальный JUnit не подменяет hosted evidence.
8. Зафиксировать статус PASS/PARTIAL/FAIL.

## Evidence
- Traceability matrix.
- JUnit XML, если он доступен и релевантен; не ожидать hosted публикацию.
- CI ссылки.
- Privacy audit JSON.

## Failure handling
- Зелёные тесты не равны удовлетворению требований.
- При недоступной runtime-проверке явно писать `NOT RUN`.
- При ложном PASS вернуть на доработку.

## Completion criteria
- Все требования имеют независимое доказательство или явный статус.
- Privacy audit PASS.
- CI PASS или задокументированный блокер.
