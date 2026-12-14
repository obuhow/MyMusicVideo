# datasets/manifests/

Манифесты наборов данных. Формат — JSON. Один файл описывает один набор
(`dataset_id`) и список медиа.

## Обязательные поля

На уровне набора:

- `dataset_id` — стабильный идентификатор;
- `description` — назначение набора;
- `media` — список записей.

На уровне медиа:

- `media_id`;
- `description`;
- `relative_path` — путь относительно корня набора, без абсолютных путей;
- `media_type` — `video`, `audio` или `image`;
- `role` — например `master_audio`, `take_master`, `take_medium`;
- `sha256` — реальный хеш или явный placeholder;
- `duration` — секунды или `null`, если не измерено;
- `ground_truth_reference` — ссылка на разметку или `null`;
- `privacy` — `private`, `internal`, `public`;
- `license` — лицензия или `TBD`.

Пример: `example-manifest.json`. Все хеши и длительности в нём — **placeholders**,
а не данные реальных файлов.

## Валидация (будет реализована позже)

На R1 схема только описана. Автоматическая валидация манифестов появится вместе с
ingest-кодом в R2.
