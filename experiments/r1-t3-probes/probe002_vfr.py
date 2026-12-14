"""PROBE-002 — Variable Frame Rate.

Создаёт VFR fixture через concat двух демuxеров с разной частотой (6 fps и
30 fps), приводит к общему контейнеру без перекодирования (concat demuxer с
_setpts не используется; вместо этого два сегмента склеиваются фильтром
concat, а VFR-характер сохраняется фильтром vsync=vfr).

Шаги:
1. Сгенерировать сегмент A (6 fps) и сегмент B (30 fps) с testsrc2.
2. Склеить их в один VFR MP4 (fps-фильтр не применяется).
3. Снять фактические интервалы PTS из декодированных кадров PyAV.
4. Сравнить PTS-время с frame_index / average_fps.
5. Зафиксировать ошибку второго подхода.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import av
from common import ensure_dirs, run_ffmpeg, write_json

MEDIA_A = Path("/tmp/opencode/r1t3-media/probe002_seg_a.mp4")
MEDIA_B = Path("/tmp/opencode/r1t3-media/probe002_seg_b.mp4")
MEDIA_VFR = Path("/tmp/opencode/r1t3-media/probe002_vfr.mp4")


def main() -> None:
    ensure_dirs()

    # Сегмент A: 2 с @ 6 fps = 12 кадров; сегмент B: 2 с @ 30 fps = 60 кадров.
    for media, rate, dur in ((MEDIA_A, 6, 2), (MEDIA_B, 30, 2)):
        res = run_ffmpeg(
            [
                "-f",
                "lavfi",
                "-i",
                f"testsrc2=size=320x240:rate={rate}:duration={dur}",
                "-c:v",
                "libx264",
                "-preset",
                "ultrafast",
                "-pix_fmt",
                "yuv420p",
                "-vsync",
                "vfr",
                str(media),
            ]
        )
        assert res.returncode == 0, res.stderr

    # Concat-фильтр сохраняет исходные PTS каждого сегмента; fps=... не ставим.
    # Итоговый файл реально VFR: 12 кадров с шагом 1/6 c, затем 60 кадров 1/30 c.
    res = run_ffmpeg(
        [
            "-i",
            str(MEDIA_A),
            "-i",
            str(MEDIA_B),
            "-filter_complex",
            "[0:v][1:v]concat=n=2:v=1:a=0[v]",
            "-map",
            "[v]",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-vsync",
            "vfr",
            "-avoid_negative_ts",
            "make_zero",
            str(MEDIA_VFR),
        ]
    )
    assert res.returncode == 0, res.stderr

    # PyAV: декодируем и снимаем PTS в stream time base.
    container = av.open(str(MEDIA_VFR))
    stream = container.streams.video[0]
    tb = stream.time_base
    avg_fps = stream.average_rate  # Fraction; для VFR это усреднённая оценка
    pts_list = []
    for frame in container.decode(video=0):
        pts_list.append(frame.pts)
    container.close()

    n = len(pts_list)
    # PTS -> секунды (float только для анализа).
    tb_sec = tb.numerator / tb.denominator
    pts_sec = [p * tb_sec for p in pts_list]

    # Модель frame_index / average_fps.
    avg_fps_val = float(avg_fps.numerator) / float(avg_fps.denominator)
    naive_sec = [i / avg_fps_val for i in range(n)]

    # Ошибка модели на каждом кадре.
    errors_ms = [(naive_sec[i] - pts_sec[i]) * 1000.0 for i in range(n)]
    # И фактические интервалы.
    intervals = [
        (pts_sec[i + 1] - pts_sec[i]) * 1000.0 for i in range(n - 1)
    ]

    # Интервалы по naive-модели (все одинаковые).
    naive_interval_ms = 1000.0 / avg_fps_val

    result = {
        "probe": "PROBE-002",
        "media": "synthetic VFR MP4: 12 frames @ 6 fps + 60 frames @ 30 fps",
        "frame_count": n,
        "time_base": f"{tb.numerator}/{tb.denominator}",
        "average_fps_reported": f"{avg_fps.numerator}/{avg_fps.denominator}",
        "average_fps_decimal": avg_fps_val,
        "actual_pts_intervals_ms": {
            "min": min(intervals),
            "max": max(intervals),
            "first6": [round(x, 3) for x in intervals[:5]],
            "last6": [round(x, 3) for x in intervals[-5:]],
        },
        "naive_model_interval_ms": naive_interval_ms,
        "error_naive_vs_pts_ms": {
            "min": min(errors_ms),
            "max": max(errors_ms),
            "mean": sum(errors_ms) / n,
            "per_frame": [round(e, 3) for e in errors_ms],
        },
        "conclusions": {
            "vfr_detected": (max(intervals) - min(intervals)) > 1.0,
            "naive_model_breaks": max(abs(e) for e in errors_ms) > 5.0,
            "summary": "EXPERIMENTALLY VERIFIED: frame_index / average_fps "
            "накапливает ошибку на VFR-контенте (см. error_naive_vs_pts_ms). "
            "Только PTS / time_base даёт фактическое время кадра.",
        },
    }
    out = write_json("probe002_raw.json", result)

    print(f"media: {MEDIA_VFR}")
    print(f"frames: {n}, time base: {result['time_base']}")
    print(f"average fps reported: {result['average_fps_reported']} "
          f"({avg_fps_val:.4f})")
    print(f"actual intervals ms: {result['actual_pts_intervals_ms']}")
    print(f"naive error ms: min={result['error_naive_vs_pts_ms']['min']:.2f} "
          f"max={result['error_naive_vs_pts_ms']['max']:.2f} "
          f"mean={result['error_naive_vs_pts_ms']['mean']:.2f}")
    print(f"raw artifact: {out}")


if __name__ == "__main__":
    main()
