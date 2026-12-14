# Media Timeline — исследование A (R1-T3)

- **Статус:** research, выполнено в R1-T3.
- **Метод:** документация FFmpeg/PyAV + исходный код + исследовательские пробы
  PROBE-001, PROBE-002, PROBE-006.
- **Обозначения статуса утверждений:** DOCUMENTED (по документации),
  SOURCE VERIFIED (по исходному коду), EXPERIMENTALLY VERIFIED (выполненной
  пробой), HYPOTHESIS, UNKNOWN.

## 1. Базовые концепции

### 1.1. PTS, DTS и порядок кадров

- **PTS (Presentation Time Stamp)** — время показа кадра в единицах time base
  потока. DOCUMENTED: FFmpeg `libavcodec/avcodec.h`, тип `AVPacket.pts`
  (`int64_t`, специальные значения `NOPTS_VALUE`). URL:
  https://ffmpeg.org/doxygen/4.4/structAVPacket.html (дата обращения
  2026-12-14).
- **DTS (Decoding Time Stamp)** — время декодирования пакета. Для потоков с
  B-frames DTS определяет порядок демультиплексирования и отличается от PTS:
  `dts <= pts` для каждого пакета. EXPERIMENTALLY VERIFIED: PROBE-001,
  MP4/h264 с `bf=2`: пакет 0 имеет `dts=-4` (при отсутствии
  `avoid_negative_ts`) — отрицательные DTS у начала потока с B-frames
  являются нормой и обрабатываются контейнером (edit list / сдвиг).
- **Presentation order vs decode order.** EXPERIMENTALLY VERIFIED (PROBE-001):
  mux order (packets) идёт по DTS: I, P, B, B...; ffprobe `-show_frames` и
  декодер PyAV выдают кадры по возрастанию PTS (I, B, B, P...). Восстановить
  порядок показа из порядка пакетов без декодирования нельзя.

### 1.2. Time base

- Каждый поток имеет свой time base (`AVStream.time_base`, рациональное
  `num/den`). DOCUMENTED: https://ffmpeg.org/doxygen/4.4/structAVStream.html.
  EXPERIMENTALLY VERIFIED (PROBE-001): MP4/h264 @ 6 fps имеет stream TB
  1/12288, пакетные метки кратны 2048 (1/6 c). AVI-контейнер даёт потоковый
  TB 1/6 и packet TB 1/1000 — **time base пакетов и потока различаются**.
- Преобразование времени: `seconds = pts * tb_num / tb_den`. Для точного
  пересчёта между time base используется целочисленный rescale
  (`av_rescale_q`: `round(a * b / c)`). SOURCE VERIFIED: реализация в
  `libavutil/rational.c` FFmpeg (функция `av_rescale_q_rnd`); воспроизведена
  в `experiments/r1-t3-probes/common.py::rescale_to_stream_tb` и покрыта
  тестом `test_rescale_rounding_no_accumulation` — 1000 кадров 1/30 c
  пересчитываются в TB 1/90000 без накопления ошибки.

### 1.3. Start time и edit lists

- `AVStream.start_time` / `AVFormatContext.start_time` — смещение первого
  кадра; может быть ненулевым (титры «начинаются» не с 0). DOCUMENTED:
  FFmpeg doxygen по `AVFormatContext.start_time`: «stream start time, in
  AV_TIME_BASE units» c оговоркой, что значение может быть неточным и
  зависит от демультиплексора.
- **MP4 edit lists** (`elst` box) задают сдвиг медиа-таймлайна: типичная
  причина — AAC priming (см. 1.5) или video delay. FFmpeg 4.4 применяет
  edit list при демультиплексировании MP4 (флаг `use_editlist`),
  EXPERIMENTALLY VERIFIED в PROBE-001 опосредованно: первый кадр
  имеет PTS 4092 (не 0) при TB 1/12288 даже после `avoid_negative_ts=
  make_zero` — сдвиг 0.333 c (один GOP из-за B-frame reorder + muxer delay).
  UNKNOWN: точная семантика применённого сдвига в FFmpeg 4.4 vs 8.x —
  различия поведения требуют отдельной проверки в EXP-001.

### 1.4. Frame duration, CFR, VFR

- **Frame duration** пакета (`AVPacket.duration`) может отсутствовать в
  контейнере; тогда она оценивается (`last_pts - pts` или `1/fps`).
  EXPERIMENTALLY VERIFIED (PROBE-001): все пакеты MP4 имели duration,
  AVI — тоже (1 единица TB).
- **CFR** — постоянная частота кадров; **VFR** — переменная. FFmpeg CLI
  различает их через фильтр `fps` (преобразует в CFR, дублируя/выбрасывая
  кадры) и `vsync=vfr` (сохраняет исходные PTS). DOCUMENTED:
  https://ffmpeg.org/ffmpeg-formats.html, опция `-vsync` (в 4.4 ещё не
  deprecated), https://ffmpeg.org/ffmpeg-filters.html#fps.
- EXPERIMENTALLY VERIFIED (PROBE-002): VFR fixture (12 кадров @ 6 fps +
  60 кадров @ 30 fps) даёт интервалы PTS 166.67 мс и 33.33 мс;
  `frame_index / average_fps` даёт ошибку до **1338.9 мс** (в конце файла),
  потому что `average_rate` — это медианная/усреднённая оценка, а не закон.
  **Вывод подтверждает ADR-003: время кадра только из PTS и time base.**

### 1.5. Audio priming и AAC encoder delay

- AAC-кодировщик добавляет priming samples (обычно 1024 на фрейм, у Apple
  AAC 2112 = 1024+1024+64), которые декодируются как тишина в начале.
  Корректные файлы скрывают это через edit list (`elst` с `media_time`
  = priming). DOCUMENTED: Apple TN2258 (архив),
  https://developer.apple.com/library/archive/technnotes/tn2258/_index.html;
  FFmpeg trac ticket 7185 и обсуждения ffmpeg-devel (URL в sources.md).
- Для MyMusicVideo это значит: **аудио из камеры может начинаться «раньше»
  своего номинального нуля на ~21–43 мс** (AAC 1024/48000 = 21.3 мс) даже
  в валидном файле. UNKNOWN: ведёт ли FFmpeg 4.4.2 и PyAV-8.x edit list
  одинаково — проверять в EXP-001 (двустороннее декодирование тестового
  AAC-файла). EXPERIMENTALLY NOT VERIFIED в R1-T3 (кодек AAC-энкодер
  системной сборки доступен, но проверка edit list отложена в EXP-001,
  чтобы не расширять scope).

### 1.6. Timestamp discontinuities

- MPEG-TS и直播-источники имеют разрывы PTS (`AV_PKT_FLAG_DISCARD`,
  discontinuity). Для MP4/MOV разрывы редки, но start time после edit list
  может выглядеть как разрыв. DOCUMENTED: demuxer-специфичное поведение;
  практическое правило: **не предполагать непрерывность PTS**, всегда
  хранить фактические PTS каждого кадра.

### 1.7. Seeking и keyframes

- Seeking по времени в FFmpeg (`avformat_seek_file`, `ffmpeg -ss`) находит
  keyframe и декодирует вперёд до запрошенного PTS. Между keyframes
  точный seek требует декодирования от предыдущего keyframe. DOCUMENTED:
  https://ffmpeg.org/doxygen/4.4/group__lavf__decoding.html.
- Практика для R2: seek к границе фрагмента выполнять по точному PTS
  с последующим отсевом кадров с `pts < target`, не по frame_index.

### 1.8. Proxy generation и timestamp rescaling

- Proxy-транскодирование (`ffmpeg -i in.mp4 -vf scale=... out.mp4`)
  сохраняет относительные PTS, но меняет time base и может менять start
  time (encode delay, B-frames). EXPERIMENTALLY VERIFIED (PROBE-001):
  даже simple re-encode дает первый PTS ≠ 0.
- Проверка соответствия proxy оригиналу (для EXP-001): зависит от режима
  proxy (см. 1.9). Реализация — scope EXP-001/R1-T4.

### 1.9. Режимы проверки proxy (C1)

**A. Lossless proxy с сохранением временной шкалы.**

- Инварианты: число кадров и их порядок показа (PTS) идентичны оригиналу;
  длительность потока и start time совпадают после rescale; содержимое
  кадров побитово идентично (lossless кодек, одинаковые параметры).
- Допустимые изменения: контейнер, time base, метаданные, упаковка; сдвиг
  PTS на константу только если он документирован и обратим.
- Ground truth: manifest исходных кадров (index, pts, time_base, expected_us)
  и декодированные кадры оригинала.
- Метрики: M_frames (разница числа кадров, ожидается 0), M_pts (max
  расхождение PTS после rescale, мкс), M_hash (число несовпадающих хэшей
  контрольных кадров), M_duration.
- PASS: M_frames = 0, M_pts <= 0 (точное совпадение после rescale),
  M_hash = 0, M_duration = 0. FAIL: любое отклонение.

**B. Lossy proxy с сохранением временной шкалы.**

- Инварианты: число кадров и PTS совпадают с оригиналом (временная шкала
  сохранена), порядок показа не меняется.
- Допустимые изменения: пиксели кадров (сжатие, масштабирование,
  цветовое субдискретизирование), битрейт, метаданные; небольшие
  расхождения PTS из-за rescale time base.
- Ground truth: manifest исходных кадров и их PTS; для пикселей —
  допустимая ошибка кодека, а не побитовое совпадение.
- Метрики: M_frames = 0, M_pts (max расхождение PTS после rescale),
  метрика искажения пикселей (PSNR/SSIM или MSE) на контрольных кадрах,
  M_duration.
- PASS: M_frames = 0, M_pts в пределах обоснованного допуска rescale
  (см. ниже), PSNR/SSIM не ниже порога, заданного до эксперимента.
  FAIL: пропуск/дублирование кадров, PTS-расхождение сверх допуска,
  деградация ниже порога.
- Точные хэши декодированных кадров применяются только в режиме A, где
  ожидается побитовая идентичность пикселей и согласован формат сравнения
  (одинаковый pix_fmt, размер, диапазон). В режиме B хэши не требуются:
  сравниваются метрики искажения.

**C. VFR-to-CFR proxy.**

- Инварианты: каждый кадр proxy имеет источник в оригинале; временная
  шкала proxy CFR монотонна с постоянным шагом; соответствие «кадр
  оригинала ↔ кадр proxy» документировано.
- Допустимые изменения: число кадров proxy может отличаться от оригинала
  (дублирование/пропуск при конверсии VFR->CFR); интервалы PTS proxy
  постоянны; пиксели могут меняться при масштабировании.
- Ground truth: manifest оригинала (index, pts, time_base, expected_us) и
  карта соответствия source PTS -> output PTS.
- Карта соответствия (проверяемая): для каждого выходного кадра proxy
  хранится source_frame_index, source_pts, source_time_base, output_pts,
  output_time_base и правило выбора (nearest source frame by PTS). Проверка:
  output_pts = rescale(source_pts, source_tb, output_tb) с учётом
  округления; монотонность source_frame_index; отсутствие необъяснённых
  пропусков.
- Метрики: M_map (доля выходных кадров с валидной записью карты),
  M_ts (ошибка преобразования временных меток: max
  |round(rescale(source_pts))-output_pts| в единицах output_tb),
  M_sel (ошибка выбора ближайшего исходного кадра: max
  |source_pts - nearest_original_pts| в мкс), M_frames (не требуется
  равенство числа кадров), M_duration.
- Разделение ошибок: M_ts измеряет только округление/пересчёт time base;
  M_sel измеряет выбор ближайшего исходного кадра при VFR->CFR и не
  смешивается с M_ts. Итоговая ошибка соответствия =
  M_ts (в мкс) + вклад M_sel, отчёт раздельно.
- PASS: M_map = 1.0, M_ts = 0 (или в пределах обоснованного допуска
  rescale), M_sel <= заданный порог (например, половина шага CFR в мкс),
  монотонность карты. FAIL: отсутствие карты, M_ts сверх допуска,
  немонотонность, невалидный выбор.

**Допуск rescale (мкс).** Универсальный допуск 1 мс не применяется без
обоснования. Допуск выводится из time base назначения:
`max_rounding_error = 0.5 * dst_time_base_in_microseconds`. Например, для
dst time base 1/90000 (11.1 мкс) допуск <= 5.6 мкс; для 1/1000 (1000 мкс)
допуск <= 500 мкс. Для сравнения исходного и нормализованного слоя
(int64 мкс) допуск 0 (округление выполняется один раз при конверсии).

## 2. Ответы на вопросы исследования A

1. **Фактическое время кадра:** `t = pts * time_base` (рационально), где
   pts — из декодера/`best_effort_timestamp`, time_base — потока.
   EXPERIMENTALLY VERIFIED (PROBE-001/002).
2. **Сопоставление шкал аудио и видео:** обе шкалы приводятся к общей
   единице (микросекунды) через их собственные time base; точки совпадения
   — реальные события (кадр/аудиоблок), а не frame_index. Audio packets
   имеют свой TB (обычно 1/sample_rate).
3. **Ненулевой start time:** ничего не вычитать «руками»; хранить
   `start_time` и PTS как есть и приводить всё к общему началу только на
   этапе сопоставления. Ручная коррекция ломает соответствие proxy/оригинал.
4. **VFR → CFR proxy:** фильтр `fps` дублирует/пропускает кадры, теряя
   биекцию «кадр оригинала ↔ кадр proxy»; `vsync=vfr` сохраняет кадры, но
   оставляет VFR. EXPERIMENTALLY VERIFIED (PROBE-002) на уровне интервалов;
   для proxy-политики — HYPOTHESIS для EXP-001: proxy должен хранить
   таблицу отображения исходных PTS.
5. **Проверка proxy:** зависит от режима (A/B/C, см. 1.9): режим A —
   точное совпадение кадров/PTS/хэшей; режим B — сохранение числа кадров и
   PTS при допустимом искажении пикселей; режим C — проверяемая карта
   source PTS -> output PTS с раздельными M_ts и M_sel. Точные хэши —
   только режим A. Не реализовано (scope EXP-001).
6. **Отсутствующие метки:** AVI — PTS у B-frame-видео (EXPERIMENTALLY
   VERIFIED: 11/30 пакетов без pts в первой попытке PROBE-001);
   `AV_NOPTS_VALUE` в любых контейнерах; duration пакета; иногда stream
   start_time (UNKNOWN для конкретного демуксера). Декодер восполняет их
   `best_effort_timestamp` (SOURCE VERIFIED: поле в `-show_frames`,
   заполняется libavcodec).
7. **frame_index / fps ошибается:** при VFR (EXPERIMENTALLY VERIFIED,
   PROBE-002: до 1.34 с на 4-секундном файле), при ненулевом start time,
   при drop-frame timecode, при кадрах, выброшенных декодером
   (corrupt/decoder lag). Формула запрещена ADR-003 для исходников.
8. **Накопление ошибок округления:** не использовать float для хранения
   времени; rescale целочисленно (round), хранить рациональные TB.
   EXPERIMENTALLY VERIFIED (тест `test_rescale_rounding_no_accumulation`).
9. **Presentation vs decode order:** packets идут по DTS, decoded frames —
   по PTS (PROBE-001). Никогда не строить монтаж по порядку пакетов.
10. **Ограничения FFmpeg 4.4.2:** старые библиотеки (libavutil 56 vs 60+);
    известные фиксы edit list/AAC gapless в 5.x/6.x отсутствуют; часть
    новых контейнеров/кодеков недоступна. При этом PyAV 17.1.0 использует
    bundled FFmpeg 8.x — **два разных FFmpeg в одном проекте**.
    EXPERIMENTALLY VERIFIED (PROBE-006). Требование: каждый путь
    декодирования (CLI vs PyAV) валидировать отдельно в EXP-001.

## 3. Внутреннее представление времени

Сравнение кандидатов (обоснование — ADR-003 уже требует целые/рациональные):

| Представление | Достоинства | Недостатки | Область применения |
|---|---|---|---|
| `float seconds` | простота, совместимость с librosa/математикой | накопление ошибок, нельзя хранить 1/29.97 точно | только вычисления (окна, признаки), не идентичность |
| Integer microseconds (`int64`) | точность 1 мкс достаточна для аудио/видео (сэмпл 48 кГц ≈ 20.8 мкс), быстрое сравнение, сериализуемо | 1/12288 не выражается точно (округление при rescale) | **основное внутреннее представление** нормализованного таймлайна |
| Integer nanoseconds | запас точности | избыточен: медиа-границы не требуют наносекунд; больше risk overflow при умножениях | не рекомендуется |
| Rational (num/den, TB) | точное представление любых контейнерных шкал | медленные операции, сложная сериализация | хранение исходных PTS + TB каждого потока (как есть из контейнера) |
| Integer audio sample index | естественная шкара аудио, точная до сэмпла | привязан к sample rate, требует конверсии | внутренние вычисления DSP (лаги в сэмплах) |

Рекомендация (HYPOTHESIS, финализируется в EXP-001):

- Хранить **исходные (pts, time_base)** каждого потока без изменений.
- Нормализованный слой: **int64 микросекунды** от общего нуля проекта;
  конверсия — целочисленный rescale с округлением, выполняемая один раз.
- DSP-слой: сэмплы (48 кГц) для аудио-лагов; конверсия
  `samples = round(us * 48 / 1000)` при переходе.

### 3.1. Источники времени и правила конвертации (C2)

- **Видео-источник:** целочисленный PTS + рациональный time_base (num/den).
  Исходные PTS и time_base сохраняются без изменений.
- **Аудио-источник:** целочисленный индекс сэмпла + sample rate +
  origin таймлайна потока (stream start time). Время сэмпла —
  `round(sample_index * 1e6 / sample_rate)` мкс.
- **Edit timeline:** int64 микросекунды от общего нуля проекта.
- **Конвертация:** рациональная арифметика (без float-деления), явное
  правило округления (к ближайшему, при равенстве — от нуля), проверка
  диапазона (int64), отсутствие накопительного округления — каждая метка
  пересчитывается от исходных (pts, time_base).
- **Float seconds** допустимы для визуализации и алгоритмов, где точность
  обоснована; не используются для хранения идентичности времени.
- **Отсутствующие PTS:** не подменяются `frame_index / fps`. Они помечаются
  как отсутствующие (NaN/None) и, при явной реконструкции, таймлайн
  помечается как «reconstructed» с документированным методом и флагом.

## 4. Риски, связанные с таймлайном

- R-01 (VFR) подтверждён пробой PROBE-002 — риск остаётся High до EXP-001.
- Новый риск: **двухверсийность FFmpeg** (CLI 4.4.2 vs PyAV 8.x) —
  расхождения edit list/best_effort между путями декодирования; добавлен
  в risk-register.
