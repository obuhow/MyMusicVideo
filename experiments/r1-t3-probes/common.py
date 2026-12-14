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

_INT64_MIN = -(1 << 63)
_INT64_MAX = (1 << 63) - 1
_MICROSECONDS_PER_SECOND = 1_000_000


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


def _time_base_components(time_base) -> tuple[int, int]:
    """Нормализует time base к паре (num, den) целых чисел."""
    if isinstance(time_base, (tuple, list)):
        if len(time_base) != 2:
            msg = "time base must have two components (num, den)"
            raise ValueError(msg)
        num, den = time_base
    else:
        num, den = 1, time_base
    if isinstance(num, float) or isinstance(den, float):
        if not float(num).is_integer() or not float(den).is_integer():
            msg = "time base components must be integers"
            raise ValueError(msg)
        num, den = int(num), int(den)
    else:
        num, den = int(num), int(den)
    if num == 0 or den == 0:
        msg = "zero time base"
        raise ValueError(msg)
    return num, den


def _round_pos(numerator: int, denominator: int) -> int:
    q, r = divmod(numerator, denominator)
    if 2 * r >= denominator:
        q += 1
    return q


def _round_half_away_from_zero(numerator: int, denominator: int) -> int:
    """Явное округление к ближайшему; при равенстве — от нуля."""
    if denominator < 0:
        numerator = -numerator
        denominator = -denominator
    if numerator >= 0:
        return _round_pos(numerator, denominator)
    return -_round_pos(-numerator, denominator)


def _check_int64(value: int, context: str = "timestamp") -> int:
    if value < _INT64_MIN or value > _INT64_MAX:
        msg = f"{context} out of int64 range"
        raise ValueError(msg)
    return int(value)


def ts_to_seconds(ts_str) -> float:
    """Конвертирует ffprobe-строку 'H:MM:SS.mmmmmm' в секунды.

    Отсутствующие метки (N/A, пустая строка, None) возвращаются как NaN.
    """
    if ts_str is None:
        return float("nan")
    text = str(ts_str).strip()
    if text in ("N/A", ""):
        return float("nan")
    h, m, s = text.split(":")
    return int(h) * 3600 + int(m) * 60 + float(s)


def rescale_to_stream_tb(pts, src_tb, dst_tb):
    """Пересчёт PTS из одного time base в другой без float-деления."""
    if pts is None:
        return None
    if isinstance(pts, float):
        if not float(pts).is_integer():
            msg = "pts must be an integer value"
            raise ValueError(msg)
        pts = int(pts)
    else:
        pts = int(pts)
    src_num, src_den = _time_base_components(src_tb)
    dst_num, dst_den = _time_base_components(dst_tb)
    numerator = pts * src_num * dst_den
    denominator = src_den * dst_num
    if denominator == 0:
        msg = "zero time base"
        raise ValueError(msg)
    result = _round_half_away_from_zero(numerator, denominator)
    return _check_int64(result, "rescaled timestamp")


def pts_to_microseconds(pts, time_base):
    """Исходный PTS (int) + рациональный time_base -> int64 микросекунды."""
    return rescale_to_stream_tb(pts, time_base, (1, _MICROSECONDS_PER_SECOND))


def microseconds_to_pts(us, time_base):
    """Обратное преобразование int64 микросекунд -> PTS в time_base."""
    return rescale_to_stream_tb(us, (1, _MICROSECONDS_PER_SECOND), time_base)


def audio_sample_to_microseconds(sample_index, sample_rate):
    """Индекс сэмпла аудио + sample rate -> int64 микросекунды."""
    if sample_index is None:
        return None
    tb = sample_rate if isinstance(sample_rate, (tuple, list)) else (1, sample_rate)
    return pts_to_microseconds(sample_index, tb)


def write_json(name: str, payload: dict | list) -> Path:
    """Пишет JSON-артефакт в reports/r1-t3/ и возвращает путь."""
    ensure_dirs()
    path = REPORTS_DIR / name

    def _default(obj):
        if hasattr(obj, "item"):
            return obj.item()
        msg = f"not serializable: {type(obj)}"
        raise TypeError(msg)

    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False, default=_default))
    return path
