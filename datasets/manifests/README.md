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

## Синтетические наборы

`synthetic-v2.json` использует schema 2 и содержит 43 записи smoke-профиля. В отличие
от общего примера выше, synthetic-манифест хранит fixtures, media_index, раздельные
expected/observed/Ground Truth и проверяется командой
`python -m mymusicvideo.synthetic validate --input <dataset-dir>`. Сгенерированные
медиа в Git не входят. `synthetic-v1.json` сохранён как историческая версия.

## Валидация пользовательских наборов (будет реализована позже)

Для пользовательских ingest-манифестов автоматическая валидация появится в R2.
