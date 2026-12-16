# Протокол работы агентов (agent-workflow)

## 1. Иерархия инструкций

1. Явная задача пользователя.
2. `AGENTS.md`.
3. ADR, protocols, specs.
4. Project Skills (`.opencode/skills/`).
5. Локальные предпочтения.

Конфликт → остановиться и сообщить владельцу.

## 2. Выбор Skill по типу задачи

| Тип задачи | Skills |
|---|---|
| Bootstrap/аудит | task-bootstrap |
| Исследование технологий | technology-research |
| Проектирование эксперимента | experiment-design |
| Выполнение эксперимента | experiment-execution |
| Реализация | sdd-implementation |
| Приёмка/QA | qa-acceptance |
| Git-интеграция | git-integration |
| Телеметрия | agent-telemetry |

Ссылка на Skill не даёт Git/системных полномочий автоматически.

## 3. Рабочий процесс реализации

task-bootstrap → (research/design as needed) → sdd-implementation →
qa-acceptance → git-integration → agent-telemetry.

## 4. Независимая приёмка

- Не полагаться на самоотчёт реализации.
- Проверять traceability, mutation tests, privacy, exact-SHA CI.
- Зелёные тесты ≠ удовлетворение требований.

## 5. Интеграция

- Только с явной авторизацией владельца.
- Fast-forward policy; без force push/merge/tag/release.
- Проверить hosted CI и доступные проверяемые отчёты; hosted JUnit не публикуется.

## 6. Разрешение конфликтов

См. `AGENTS.md` раздел 11. Неразрешённые ограничения →
`docs/research/open-limitations.md`.

## 7. Обновление инструкций

- Не дублировать ADR/protocols/Skills.
- Изменения AGENTS.md — только постоянные правила.
- Трассируемость: `docs/templates/` и traceability matrix в отчёте.

## 8. Телеметрия агентов

Использовать `docs/templates/agent-telemetry.json`. Недоступные значения —
`UNKNOWN`/`null`; не выдумывать.

## 9. Пример компактного task prompt

См. `docs/templates/task-prompt.md`.

## 10. Project-specific vs extractable

Project-specific: пути, команды, scope R1, privacy policy references.
Potentially extractable into SDD Obuhow Edition later: workflow, evidence
integrity, telemetry schema, conflict handling. Не изменять внешние репозитории.
