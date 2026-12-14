# Протокол синтетических наборов данных

## Генерация

uv run python -m mymusicvideo.synthetic generate --family all --profile smoke --seed 42 --output <dir>

## Валидация

uv run python -m mymusicvideo.synthetic validate --input <dir>

## Воспроизводимость

Повторная генерация с теми же параметрами должна давать идентичные SHA256.
Проверка: сгенерировать дважды и сравнить хеши.

## Профили

- smoke: 24 кадра на timeline-фикстуру, < 60 с.
- full: 96 кадров, < 10 мин.

## Приватность

Публикуемые артефакты санитизируются по docs/protocols/privacy.md:
без абсолютных путей, хостнеймов, PID, секретов.

## Статусы

VALID — все проверки пройдены.
INVALID — есть несоответствие.
UNSUPPORTED — сценарий не реализуем доступными инструментами.
EXPECTED_FAILURE — ожидаемая ошибка (повреждённые файлы).