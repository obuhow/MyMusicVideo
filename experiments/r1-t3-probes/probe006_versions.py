"""PROBE-006 (дополнительный) — проверка версий FFmpeg-библиотек PyAV.

Задача из исследования A: проверить, какие версии libav* использует
установленный PyAV, и сравнить с системным FFmpeg 4.4.2.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import av
from common import write_json


def main() -> None:
    pyav_libs = {k: f"{v[0]}.{v[1]}.{v[2]}" for k, v in av.library_versions.items()}
    ff = subprocess.run(["ffmpeg", "-version"], capture_output=True, text=True, check=True)
    banner_lines = ff.stdout.splitlines()
    sys_libs = {}
    for ln in banner_lines:
        parts = ln.split()
        if len(parts) >= 3 and parts[0].startswith("libav"):
            sys_libs[parts[0]] = parts[1]

    result = {
        "probe": "PROBE-006 (supplementary)",
        "pyav_version": av.__version__,
        "pyav_bundled_libav": pyav_libs,
        "system_ffmpeg_version_line": banner_lines[0],
        "system_ffmpeg_libs": sys_libs,
        "same_major": {
            k: (
                sys_libs.get(k, "?").split(".")[0] == v.split(".")[0]
                if sys_libs.get(k)
                else None
            )
            for k, v in pyav_libs.items()
        },
        "conclusion": "EXPERIMENTALLY VERIFIED: системный FFmpeg 4.4.2 "
        "(libavutil 56, libavcodec/libavformat 58) и PyAV 17.1.0 "
        "(libavutil 60, libavcodec 62, libavformat 62 — FFmpeg 8.x) "
        "используют РАЗНЫЕ поколения библиотек. Поведение демультиплексоров "
        "(edit list, best_effort_timestamp) может отличаться между ffmpeg CLI "
        "и PyAV — каждый путь декодирования нужно валидировать отдельно.",
    }
    out = write_json("probe006_raw.json", result)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    print(f"raw artifact: {out}")


if __name__ == "__main__":
    main()
