---
name: task-bootstrap
description: Verify repository identity, base SHA, ancestry, clean tree, scope and authorization before any task work.
---

# task-bootstrap

## Purpose
Установить точную отправную точку задачи и подтвердить, что работа начинается с
чистого, воспроизводимого состояния репозитория.

## When to use
- В начале любой задачи MyMusicVideo.
- Перед изменением файлов, запуском экспериментов или коммитом.
- При сомнении в текущем SHA/ветке/состоянии дерева.

## Preconditions
- Доступ к репозиторию и `git`.
- Известный Base SHA и целевая ветка из задачи.

## Required sources
- `AGENTS.md`
- `README.md`, `docs/ROADMAP.md`
- Задание на задачу (Task ID, Base SHA, Branch).
- `scripts/check_baseline.py`

## Procedure
1. Проверить `git status`, текущую ветку и `HEAD`.
2. Сверить `HEAD` и ancestry с Base SHA (`git merge-base --is-ancestor`).
3. Проверить чистоту рабочего дерева.
4. Прочитать спецификацию задачи и связанные ADR/протоколы.
5. Подтвердить scope и исключения; будущие этапы не реализовывать.
6. Подтвердить авторизацию на ветку/коммит/push, если задача этого требует.
7. Зафиксировать Base SHA и время старта для telemetry.

## Evidence
- Вывод `git status`, `git rev-parse HEAD`, `git branch --show-current`.
- Результат `scripts/check_baseline.py` (JSON).
- Список прочитанных источников.

## Failure handling
- Если SHA/ветка/дерево не совпадают — остановиться и сообщить блокер.
- Если есть незакоммиченные чужие изменения — не трогать их.
- Если авторизация не подтверждена — не коммитить и не пушить.

## Completion criteria
- Base SHA, ветка и чистота дерева подтверждены.
- Scope и авторизация зафиксированы.
- Готовность к следующему Skill.