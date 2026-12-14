---
name: experiment-design
description: Design experiments with hypothesis, baseline, independent oracle, metrics, and numerical acceptance criteria.
---

# experiment-design

## Purpose
Спроектировать эксперимент так, чтобы гипотеза, метрики и критерии приёмки
были зафиксированы до запуска.

## When to use
- Перед любым новым экспериментом EXP-NNN.
- При изменении методики измерений.

## Preconditions
- `task-bootstrap` и `technology-research` выполнены.
- Исследовательский вопрос сформулирован.

## Required sources
- `docs/protocols/experiment-template.md`
- `docs/protocols/evaluation.md`
- `docs/research/open-limitations.md`
- Релевантные ADR и спецификации.

## Procedure
1. Заполнить шаблон эксперимента (копия в `docs/experiments/`).
2. Сформулировать один конкретный исследовательский вопрос.
3. Зафиксировать гипотезу до запуска.
4. Определить dataset, Ground Truth и baseline.
5. Перечислить кандидатные алгоритмы.
6. Разделить независимые и контролируемые переменные.
7. Выбрать метрики и численные пороги приёмки.
8. Определить независимый оракул/Ground Truth.
9. Описать негативные сценарии.
10. Зафиксировать критерии, которые не меняются после просмотра результатов.

## Evidence
- Файл эксперимента по шаблону.
- Список метрик, порогов и переменных.

## Failure handling
- Если Ground Truth не независим — остановить проектирование.
- Если пороги не численные — не запускать.
- Ограничения из `open-limitations.md` учесть или явно отметить.

## Completion criteria
- Шаблон полностью заполнен до запуска.
- Гипотеза, метрики, пороги и Ground Truth зафиксированы.