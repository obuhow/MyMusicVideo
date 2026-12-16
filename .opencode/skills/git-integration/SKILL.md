---
name: git-integration
description: Integrate accepted work with explicit authorization, ancestry checks, fast-forward policy, and CI verification.
---

# git-integration

## Purpose
Интегрировать принятую работу в Git только с явной авторизацией и проверками.

## When to use
- После успешной приёмки.
- При подготовке коммита/PR.

## Preconditions
- Приёмка PASS.
- Base SHA и ветка подтверждены.
- Авторизация владельца на commit/push/PR.

## Required sources
- `AGENTS.md` (Git-авторизация).
- `scripts/check_baseline.py`.
- Задание на задачу (Git authorization).

## Procedure
1. Проверить ancestry и чистоту дерева.
2. Сформировать коммит только с изменениями задачи.
3. Использовать указанное сообщение коммита.
4. Запушить только разрешённую ветку.
5. Создать PR, если доступ есть.
6. Проверить branch CI и PR CI.
7. Сохранить ссылки на CI и проверяемые опубликованные артефакты. Hosted JUnit
   может отсутствовать и не должен считаться обязательным evidence.

## Evidence
- Commit SHA.
- Branch/PR ссылки.
- CI run URLs и доступные научные artifacts; локальный JUnit не является hosted CI evidence.

## Failure handling
- Без авторизации — остановиться и сообщить блокер.
- Без force push, merge, tag, release.
- Без извлечения cookie/keyrings/учётных данных.
- При падении CI — не объявлять успех.

## Completion criteria
- Коммит/push/PR выполнены только при наличии авторизации.
- CI PASS или задокументированный блокер.
- Ссылки сохранены.
