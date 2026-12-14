"""Общие утилиты для исследовательских проб R1-T3.

Маленькие чистые функции, используемые скриптами проб и покрытые тестами
(tests/test_r1t3_helpers.py). Код исследовательский, не production.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
TEMP_MEDIA_DIR = Path("/tmp/opencode/r1t3-media")
REPORTS_DIR = REPO_ROOT / "reports" / "r1-t3"
FIGURES_DIR = REPORTS_DIR / "figures"


def ensure_dirs() -> None:
    """Создаёт временные и отчётные директории."""
    TEMP_MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    FIGURES_DIR.mkdir(parents=True, exist_ok=True)


def run_ffmpeg(args: list[str], timeout: int = 60) -> subprocess.CompletedProcess:
    """Запускает ffmpeg с лимитом времени и возвращает результат."""
    return subprocess.run(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *args],
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


def run_ffprobe(args: list[str], timeout: int = 60) -> str:
    """Запускает ffprobe и возвращает stdout. Бросает исключение при ошибке."""
    result = subprocess.run(
        ["ffprobe", "-hide_banner", *args],
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(f"ffprobe failed: {result.stderr.strip()}")
    return result.stdout


def ffprobe_json(media_path: str | Path, packets_frames: str) -> dict:
    """Собирает show_packets/show_frames вывод ffprobe как JSON."""
    out = run_ffprobe(
        [
            "-v",
            "error",
            f"-show_{packets_frames}",
            "-show_streams",
            "-of",
            "json",
            str(media_path),
        ]
    )
    return json.loads(out)


def ts_to_seconds(ts_str: str) -> float:
    """Конвертирует ffprobe-строку 'H:MM:SS.mmmmmm' в секунды.

    EXPERIMENTALLY VERIFIED: формат разобран и сверен с csv-выводом ffprobe.
    """
    if ts_str in ("N/A", ""):
        return float("nan")
    h, m, s = ts_str.split(":")
    return int(h) * 3600 + int(m) * 60 + float(s)


def rescale_to_stream_tb(pts: int, src_tb: tuple[int, int], dst_tb: tuple[int, int]) -> int:
    """Пересчёт PTS из одного time base в другой без float-деления.

    Использует округление av_rescale_q: round(pts * src_tb / dst_tb).
    Возвращает целое в единицах dst_tb.
    """
    if dst_tb[0] == 0 or dst_tb[1] == 0 or src_tb[0] == 0 or src_tb[1] == 0:
        msg = "zero time base"
        raise ValueError(msg)
    num = pts * src_tb[0] * dst_tb[1]
    den = src_tb[1] * dst_tb[0]
    return (2 * num + den) // (2 * den)  # round-half-up для неотрицательных


def write_json(name: str, payload: dict | list) -> Path:
    """Пишет JSON-артефакт в reports/r1-t3/ и возвращает путь."""
    ensure_dirs()
    path = REPORTS_DIR / name

    def _default(obj):  # numpy-скаляры -> встроенные типы
        if hasattr(obj, "item"):
            return obj.item()
        msg = f"not serializable: {type(obj)}"
        raise TypeError(msg)

    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False, default=_default))
    return path
