# Sources — R1-T3

Первичные источники, использованные в R1-T3. Дата обращения ко всем URL:
2026-12-14. Статус проверки указан для каждого источника.

| # | Источник | URL | Использование | Статус |
|---|---|---|---|---|
| 1 | FFmpeg doxygen 4.4 (AVPacket, AVStream, seek API) | https://ffmpeg.org/doxygen/4.4/ | PTS/DTS/time base/start_time/seeking | DOCUMENTED (API-документация) |
| 2 | FFmpeg форматы/фильтры (vsync, fps, edit list поведение) | https://ffmpeg.org/ffmpeg-formats.html, https://ffmpeg.org/ffmpeg-filters.html#fps | VFR→CFR, vsync=vfr | DOCUMENTED |
| 3 | Apple TN2258 (архив): AAC priming, encoder delay | https://developer.apple.com/library/archive/technnotes/tn2258/_index.html | audio priming, edit list media_time | DOCUMENTED |
| 4 | FFmpeg trac #7185 «Preserve codec delay/initial padding» | http://trac.ffmpeg.org/ticket/7185 | подтверждение проблем gapless/edit list | DOCUMENTED (bug tracker) |
| 5 | librosa 0.11.0: librosa.sequence.dtw | https://librosa.org/doc/0.11.0/generated/librosa.sequence.dtw.html | сигнатура, семантика D/wp, subseq, band | SOURCE VERIFIED + локальная проверка импортом |
| 6 | librosa 0.11.0: feature/onset | https://librosa.org/doc/0.11.0/feature.html, /onset.html | chroma_cqt/chroma_stft, onset_strength | DOCUMENTED |
| 7 | Sync Toolbox README + API | https://github.com/groupmm/synctoolbox, https://groupmm.github.io/synctoolbox | MrMsDTW, CENS, DLNCO, анкеры | SOURCE VERIFIED (установка 1.4.2 в отдельном venv, инспекция API) |
| 8 | synctoolbox 1.4.2 pyproject.toml (лицензия, зависимости) | https://github.com/groupmm/synctoolbox/blob/master/pyproject.toml | MIT, python>=3.10, deps | SOURCE VERIFIED |
| 9 | Müller et al., Sync Toolbox, JOSS 6(64), 2021 | https://joss.theoj.org/papers/10.21105/joss.03434 (DOI 10.21105/joss.03434) | базовая статья по музыкальной синхронизации | DOCUMENTED (статья реальна, DOI проверен) |
| 10 | Müller, Mattes, Kurth, ISMIR 2006 (multiscale DTW) | https://www.audiolabs-erlangen.de/fau/professor/mueller/publications/2006_MuellerMattesKurth_MultiscaleAudioSynchronization_ISMIR.pdf | MrMsDTW | DOCUMENTED |
| 11 | Ewert, Müller, Grosche, ICASSP 2009 (chroma onset) | https://www.audiolabs-erlangen.de/fau/professor/mueller/publications/2009_EwertMuellerGrosche_HighResAudioSync_ICASSP.pdf | DLNCO/high-res sync | DOCUMENTED |
| 12 | Prätzlich, Driedger, Müller, ICASSP 2016 (MrMsDTW) | https://www.audiolabs-erlangen.de/fau/professor/mueller/publications/2016_PraetzlichDriedgerMueller_MrMsDTW_ICASSP.pdf | memory-restricted MsDTW | DOCUMENTED |
| 13 | Knapp, Carter, IEEE TASSP 24(4), 1976 (GCC) | https://ieeexplore.ieee.org/document/1162903 | GCC-PHAT | DOCUMENTED (формула; реализация отложена в EXP-002) |
| 14 | Wang, ISMIR 2003 (fingerprinting) | (ISMIR proceedings; каноническая ссылка через ismir.net) | audio fingerprinting | DOCUMENTED (обзорная ссылка; реализация не проверялась) |
| 15 | PyAV changelog 17.1 (wheels = FFmpeg 8.1.1) | https://pyav.basswood-io.com/docs/17.1/development/changelog.html | подтверждение bundled FFmpeg | SOURCE VERIFIED + локально PROBE-006 |
| 16 | Системный FFmpeg 4.4.2 (локально) | `ffmpeg -version` | все пробы CLI | EXPERIMENTALLY VERIFIED |
| 17 | NumPy 2.2.6 / SciPy 1.15.3 / soundfile 0.14.0 / librosa 0.11.0 (локально, uv.lock) | `uv pip list` | вычисления проб | EXPERIMENTALLY VERIFIED |

Примечания:

- Все локально проверенные версии зафиксированы в uv.lock; окружение
  восстанавливается `uv sync --locked --group dev --group research`.
- synctoolbox исследовался в отдельном временном окружении
  (`/tmp/opencode/r1t3-st`), в проект НЕ устанавливался.
- DOI 10.21105/joss.03434 проверен доступностью страницы joss.theoj.org;
  библиографические данные взяты с самой страницы (не из памяти).
- Никакие источники не недоступны на момент обращения. Утверждения,
  оставшиеся без первоисточника, помечены HYPOTHESIS/UNKNOWN в
  соответствующих документах.
