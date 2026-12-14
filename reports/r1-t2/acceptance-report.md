# R1-T2 — Acceptance Report

- **Task:** R1-T2 Research Repository Foundation
- **Project:** MyMusicVideo
- **Date:** 2026-12-14
- **Status:** **PASS**
- **Working directory:** `<repo-root>` (local absolute path redacted)
- **Git branch:** `main`
- **Foundation commit:** один root commit в санитизированной публичной истории
  (`chore: initialize MyMusicVideo research foundation`)
- **Report commit:** отчёт входит в тот же root commit; досанитизационная
  история не публиковалась.
- **Agent model / provider:** Big Pickle / opencode
- **Token usage:** недоступен в текущем окружении (не выдумывается)
- **Approximate duration:** ≈ 22 минуты (10:49–11:11 локального времени)

> Отчёт фиксирует только фактически выполненные проверки. CI удалённо не
> запускался, поэтому его статус — NOT RUN.

---

## 1. Итог по критериям приёмки

| Критерий | Статус | Доказательство |
|---|---|---|
| Создан исследовательский репозиторий | PASS | `git init`, ветка `main`, foundation commit |
| Подготовлена документация | PASS | README, VISION, ARCHITECTURE, ROADMAP, 4 ADR, research, protocols |
| Создано изолированное Python-окружение | PASS | `.venv`, Python 3.10.12 |
| Зависимости воспроизводимы через `uv.lock` | PASS | 52 resolved packages, `uv sync --locked` |
| Обязательные библиотеки импортируются | PASS | `reports/r1-t2/imports.txt` |
| Все установленные дистрибутивы импортируются | PASS | `reports/r1-t2/imports-all.txt` (ok=55, fail=0) |
| Environment report — валидный JSON | PASS | `reports/r1-t2/environment.json` |
| Все локальные тесты проходят | PASS | 13 passed, 0 failed |
| Ruff проходит | PASS | `All checks passed!` |
| JUnit XML формируется | PASS | CI artifact `junit-r1-t2` (в Git не хранится) |
| CI workflow подготовлен | PASS | `.github/workflows/ci.yml` |
| Результаты R1-T1 сохранены | PASS | 6 файлов в `reports/r1-t1/` |
| Пользовательские медиа не добавлены в Git | PASS | `.gitignore`, проверка `git check-ignore` |
| Функциональность будущих этапов не реализована | PASS | только environment smoke + тесты |

**Общий статус: PASS.**

---

## 2. Созданные файлы

Всего в репозитории **49 отслеживаемых файлов** после санитизации R1-T2-R1:
`junit.xml` удалён из Git, добавлен `docs/protocols/privacy.md`. Группы:

### Корень
- `.gitignore`
- `.python-version` (`3.10`)
- `AGENTS.md`
- `README.md`
- `pyproject.toml`
- `uv.lock`

### CI
- `.github/workflows/ci.yml`

### Документация
- `docs/VISION.md`
- `docs/ARCHITECTURE.md`
- `docs/ROADMAP.md`
- `docs/decisions/ADR-001-python-first.md`
- `docs/decisions/ADR-002-local-first.md`
- `docs/decisions/ADR-003-timeline-integrity.md`
- `docs/decisions/ADR-004-resource-management.md`
- `docs/research/literature-review.md`
- `docs/research/technology-review.md`
- `docs/research/risk-register.md`
- `docs/protocols/recording.md`
- `docs/protocols/experiment-template.md`
- `docs/protocols/evaluation.md`
- `docs/experiments/README.md`
- `docs/specs/README.md`

### Код и тесты
- `src/mymusicvideo/__init__.py`
- `src/mymusicvideo/environment.py`
- `tests/test_environment.py`

### Эксперименты
- `experiments/exp001-media-timeline/README.md`
- `experiments/exp002-audio-sync/README.md`
- `experiments/exp003-performance-alignment/README.md`
- `experiments/exp004-feature-reliability/README.md`
- `experiments/exp005-editing-strategies/README.md`

### Данные
- `datasets/README.md`
- `datasets/local/README.md`
- `datasets/manifests/README.md`
- `datasets/manifests/example-manifest.json`
- `datasets/synthetic/README.md`

### Скрипты
- `scripts/README.md`

### Отчёты
- `reports/r1-t1/` — 6 исходных артефактов R1-T1 (сохранены)
- `reports/r1-t2/commands.log`
- `reports/r1-t2/dependencies.txt`
- `reports/r1-t2/environment.json`
- `reports/r1-t2/imports.txt`
- `reports/r1-t2/imports-all.txt`
- `reports/r1-t2/acceptance-report.md` (этот файл)
- JUnit XML в Git не хранится: генерируется в CI и публикуется артефактом
  `junit-r1-t2`.

Пустых директорий без README не осталось.

---

## 3. Окружение и зависимости

- **Python:** 3.10.12, CPython, изолированное `.venv`
- **uv:** 0.11.28
- **FFmpeg / FFprobe:** 4.4.2-0ubuntu0.22.04.1 (системные, не обновлялись)
- **Всего пакетов в окружении:** 51 (см. `dependencies.txt`)

### Обязательные

| Пакет | Версия |
|---|---|
| numpy | 2.2.6 |
| scipy | 1.15.3 |
| soundfile | 0.14.0 |
| av | 17.1.0 |
| psutil | 7.2.2 |

### Research

| Пакет | Версия |
|---|---|
| librosa | 0.11.0 |
| matplotlib | 3.10.9 |
| pandas | 2.3.3 |
| opencv-python-headless | 5.1.0.95 |

`opencv-python` (не headless) в окружении отсутствует.

### Dev

| Пакет | Версия |
|---|---|
| pytest | 9.2.0 |
| pytest-cov | 7.1.0 |
| ruff | 0.17.7 |

Версии выбраны uv как совместимые с Python 3.10 и зафиксированы в `uv.lock`.
Конфликтов зависимостей при `uv sync --locked` не обнаружено.

---

## 4. Результаты импортов

`reports/r1-t2/imports.txt`:

```text
OK  mymusicvideo  0.1.0
OK  numpy         2.2.6
OK  scipy         1.15.3
OK  soundfile     0.14.0
OK  av            17.1.0
OK  psutil        7.2.2
OK  librosa       0.11.0
OK  matplotlib    3.10.9
OK  pandas        2.3.3
OK  cv2           5.1.0
OK  pytest        9.2.0
OK  pytest_cov    7.1.0
```

`ruff` — CLI-инструмент, проверен командой `ruff --version` → `0.17.7`.

Дополнительно выполнен полный обход всех установленных дистрибутивов
(`reports/r1-t2/imports-all.txt`): для каждого пакета найден top-level модуль и
выполнен импорт. Результат: **ok=55, fail=0, skip=0** — все 51 дистрибутив
(55 импортируемых имён, включая подмодули `matplotlib`, `pytest`, `cffi`)
импортируются без ошибок. Это проверяет не только обязательный набор, но и
транзитивные зависимости (numba, llvmlite, scikit-learn, pooch и др.).

---

## 5. Environment report

Команда:

```bash
uv run python -m mymusicvideo.environment > reports/r1-t2/environment.json
```

Результат: exit code 0, валидный JSON. Содержит:

- версию Python и реализацию;
- платформу (system/release/machine);
- версии обязательных библиотек;
- доступность и версии FFmpeg/FFprobe;
- доступную RAM;
- свободное место на диске рабочей директории.

На момент проверки: RAM total ≈ 13.34 GiB, available ≈ 5.31 GiB; свободно на
диске ≈ 115.2 GiB. FFmpeg и FFprobe доступны (`status: ok`).

Отчёт не содержит переменных окружения, имени пользователя, hostname, путей
домашней директории и секретов. Тест на это проходит.

---

## 6. Тесты

```bash
uv run pytest -v --junitxml=reports/r1-t2/junit.xml
```

Результат: **13 passed, 0 failed**, время ≈ 0.45–0.48 s.

Покрытые сценарии:

1. Импорт пакета `mymusicvideo`.
2. Валидный JSON из CLI.
3. Обязательные поля environment report.
4. JSON-сериализация отчёта.
5. Отсутствующий FFmpeg (mock) — без исключения.
6. Отсутствующий FFmpeg не ломает весь отчёт (mock).
7. Timeout внешней команды (mock).
8. Ненулевой exit code (mock).
9. Версия библиотеки из metadata (mock).
10. Отсутствующая библиотека (mock).
11. Отсутствие секретов и идентификаторов в отчёте.
12–13. Парсинг версии FFmpeg/FFprobe (parametrized).

JUnit XML: генерируется при запуске pytest и публикуется в CI как артефакт
`junit-r1-t2`; в Git не коммитится (см. `.gitignore`). Это стандартное
поведение pytest (в XML присутствует hostname), поэтому файл исключён из
публикуемой истории.

---

## 7. Ruff

```bash
uv run ruff check .
```

Результат: `All checks passed!`

Конфигурация: `pyproject.toml`, target `py310`, правила `E,F,I,W,UP,B`,
line-length 100.

---

## 8. CI

- Workflow: `.github/workflows/ci.yml`.
- Платформа: `ubuntu-latest`, Python 3.10, uv 0.11.28.
- Шаги: checkout → установка FFmpeg → setup uv/Python → `uv sync --locked`
  (dev+research) → `ruff check` → `pytest --junitxml` → upload artifact.
- **Статус CI на момент R1-T2: NOT RUN.** Удалённый репозиторий не создавался,
  `git push` не выполнялся. Локальные проверки не выдаются за CI PASS. После
  публикации R1-T2-R1 workflow запускается на GitHub Actions; фактический
  статус фиксируется во внешнем отчёте о выполнении, а не в этом файле.

---

## 9. Состояние артефактов R1-T1

Артефакты найдены в `reports/r1-t1/` и сохранены без изменений:

| Файл | Размер |
|---|---|
| `hardware-report.md` | 19 553 B |
| `environment.json` | 9 124 B |
| `capabilities.json` | 5 888 B |
| `benchmark-results.csv` | 2 720 B |
| `commands.log` | 4 381 B |
| `reproduce.sh` | 10 365 B |

Все 6 заявленных артефактов присутствуют; директория `MyMusicVideo-R1-T1` не
создавалась. Повторный аппаратный аудит не выполнялся.

---

## 10. Проверка безопасности данных

- `.venv/`, Python cache, `datasets/local/*`, proxy, derived, renders, model
  weights, `.env`/секреты исключены через `.gitignore`.
- `datasets/local/README.md` сохранён через negation-правило, чтобы директория
  имела назначение. Это минимальное отступление от буквального `datasets/local/`,
  обосновано требованием README для директорий.
- `git check-ignore` подтвердил игнорирование тестовых медиа и proxy.
- В репозитории нет файлов > 1 MiB (кроме `.git/` и `.venv/`).
- Поиск по ключевым словам секретов не выявил секретов; единственное совпадение —
  список запрещённых ключей в тесте.
- Реальные медиа не добавлены.

---

## 11. Обнаруженные проблемы и как решены

1. **Editable install до появления исходников.**
   Первый `uv sync` выполнился, когда `src/mymusicvideo/` ещё не содержал файлов;
   `python -m mymusicvideo.environment` дал `ModuleNotFoundError`.
   Решение: `uv sync --reinstall-package mymusicvideo`. Конфигурация не менялась.

2. **Ruff UP035.**
   `typing.Sequence` заменён на `collections.abc.Sequence`. Исправлено.

3. **opencv-python-headless 5.1.0.95.**
   uv выбрал мажорную версию 5.x. Импорт `cv2` успешен, но функциональные
   CV-сценарии не тестировались. Версия зафиксирована в `uv.lock`.

4. **JUnit XML содержит hostname.**
   Это стандартное поведение pytest, а не environment report. В R1-T2-R1
   сгенерированный `junit.xml` удалён из Git и добавлен в `.gitignore`;
   CI публикует его только как artifact. Политика зафиксирована в
   `docs/protocols/privacy.md`.

5. **Отчёт добавлен отдельным коммитом.**
   Точный SHA foundation-коммита невозможно записать в файл, входящий в тот же
   коммит. Поэтому отчёт закоммичен после foundation с указанием его SHA.

---

## 12. Решения, принятые без отдельного согласования

- Зависимости заданы нижними границами; uv выбрал последние совместимые с
  Python 3.10 стабильные версии. Импорты проверены, версии зафиксированы lock-файлом.
- В `.gitignore` использовано `datasets/local/*` + negation для README вместо
  полного игнорирования директории.
- В environment report не включены hostname, имя пользователя, путь к
  интерпретатору и переменные окружения — для минимизации идентификаторов.
- Документация написана на русском языке, как README.
- Добавлены README для `datasets/`, `datasets/manifests/`, `scripts/`,
  `docs/experiments/`, `docs/specs/` как осмысленные описания директорий.
- Создан только локальный Git-репозиторий; remote, push, tag и release не
  выполнялись.

---

## 13. Ограничения

- Проверялась только инфраструктура; алгоритмы не реализованы и не проверены.
- Нет тестов на реальных медиа: только environment smoke-тесты.
- CI удалённо не запускался.
- Протокол записи имеет статус DRAFT и не проверен владельцем продукта.
- Схема манифеста описана, но автоматическая валидация не реализована.
- Синтетические fixtures ещё не созданы.
- Функциональная совместимость OpenCV 5.x с будущими CV-задачами не проверена.
- Версии зависимостей могут измениться при обновлении lock-файла; для
  долгосрочной воспроизводимости нужен контроль обновлений.
- Environment report — снимок состояния; RAM и диск меняются между запусками.

---

## 14. Рекомендации для R1-T3

1. Утвердить или скорректировать `docs/protocols/recording.md` и провести
   пробную съёмку.
2. Создать небольшие синтетические fixtures с известным сдвигом и переменным FPS.
3. Начать EXP-001 (media timeline): проверить PTS/time base на реальных файлах.
4. Реализовать валидацию dataset manifest по описанным полям.
5. Принять решение о создании remote-репозитория; после этого запустить CI и
   зафиксировать фактический статус.
6. Проверить OpenCV 5.x на планируемых CV-операциях или ограничить версию 4.x.
7. Санитизация hostname в JUnit XML выполнена в R1-T2-R1: файл не хранится в
   Git и публикуется только как CI-артефакт.
8. Не добавлять ML-зависимости до появления baseline и измерений.

---

## 15. Воспроизведение проверки

```bash
cd <repo-root>
uv sync --locked --group dev --group research
uv run python -m mymusicvideo.environment
uv run ruff check .
uv run pytest -v --junitxml=reports/r1-t2/junit.xml
```

Ожидаемый результат: JSON без исключений, `All checks passed!`,
`13 passed`.

---

## 16. R1-T2-R1 — Sanitization Addendum

Перед публикацией выполнена санитизация исследовательских артефактов:

- hostname машины заменён на `redacted` в отчётах, а сгенерированный
  `junit.xml` удалён из Git (в нём pytest пишет hostname);
- абсолютные пользовательские пути заменены на `<repo-root>`;
- cgroup-путь, UID/PID и имена локальных устройств заменены на `<redacted>`;
- модель накопителя и device nodes удалены, тип накопителя (NVMe SSD) сохранён;
- добавлены `docs/protocols/privacy.md`, правило в `AGENTS.md` и ignore-правила
  для JUnit-отчётов;
- численные результаты R1-T1 и R1-T2 не изменялись.

Публичная история пересоздана как один root commit без родителей из
досанитизационной истории. Старая история сохранена только в локальном
приватном backup вне репозитория и не публиковалась. Точный SHA и статус CI
фиксируются во внешнем отчёте о выполнении, чтобы избежать самоссылки.
