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
EXPECTED_FAILURE — только подтверждённая детерминированная corruption mode
`invalid`, для которой декодирование действительно завершилось ошибкой.

## Обязательная независимая проверка

`validate` повторно декодирует каждую фикстуру и проверяет обязательные свойства
семейства, SHA256 и покрытие всех 22 семейств. Наличие файла и exit code FFmpeg
недостаточны. Для F04 проверяются фактические `elst` и decoded events; если
controlled edit semantics недоказуемы, статус UNSUPPORTED. Для F08 truncated и
partial фиксируются actual corruption, diagnostics, timeout и фактический
success/partial/failure. Здоровый файл не получает EXPECTED_FAILURE.

Packet PTS, decoded PTS и reconstructed/best-effort timestamps F05 не смешиваются;
их counts находятся только в observed_properties. Адреса памяти и пути в
диагностике санитизируются, чтобы JSON также был воспроизводимым.