---
name: technology-research
description: Investigate technologies using primary sources, reproducible probes, and explicit evidence classes.
---

# technology-research

## Purpose
Собирать и классифицировать факты о технологиях и библиотеках без подмены
измерений предположениями.

## When to use
- При выборе алгоритма, библиотеки или формата.
- При проверке возможностей FFmpeg/PyAV/библиотек.
- При подготовке `sources.md` и research reports.

## Preconditions
- `task-bootstrap` выполнен.
- Сформулированный исследовательский вопрос.

## Required sources
- `docs/protocols/evaluation.md`
- `docs/research/` (literature-review, technology-review, sources)
- Официальная документация и первоисточники.
- `docs/protocols/privacy.md` для публикуемых артефактов.

## Procedure
1. Сформулировать вопрос и критерий проверки.
2. Найти первоисточники; сохранить ссылки и версии.
3. Выполнить воспроизводимый probe при необходимости.
4. Классифицировать каждое утверждение:
   `DOCUMENTED`, `SOURCE VERIFIED`, `EXPERIMENTALLY VERIFIED`,
   `HYPOTHESIS`, `UNKNOWN`.
5. Зафиксировать ограничения и отрицательные результаты.
6. Санитизировать публикуемые артефакты.

## Evidence
- `sources.md` с ссылками и классами доказательств.
- Raw probe JSON/CSV при наличии.
- Отчёт с SHA, версиями, командами.

## Failure handling
- При отсутствии первоисточника помечать `UNKNOWN`, не выдумывать.
- При недоступности runtime-проверки помечать `NOT RUN`.
- Не использовать платные API и внешние сервисы для пользовательских данных.

## Completion criteria
- Все ключевые утверждения классифицированы.
- Источники и команды воспроизводимости сохранены.
- Ограничения явно перечислены.