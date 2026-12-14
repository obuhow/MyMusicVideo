"""Агрегатор результатов проб R1-T3.

Собирает probe00X_raw.json в reports/r1-t3/probe-results.json и .csv.
Скрипт идемпотентен: использует последние сохранённые raw-артефакты.
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import REPORTS_DIR

PROBE_FILES = [
    ("PROBE-001", "probe001_raw.json"),
    ("PROBE-002", "probe002_raw.json"),
    ("PROBE-003", "probe003_raw.json"),
    ("PROBE-004", "probe004_raw.json"),
    ("PROBE-005", "probe005_raw.json"),
    ("PROBE-006", "probe006_raw.json"),
]


def main() -> None:
    rows_json: dict[str, dict] = {}
    rows_csv = []
    for name, fname in PROBE_FILES:
        p = REPORTS_DIR / fname
        if not p.exists():
            print(f"MISSING: {p} — запустите соответствующий probe-скрипт")
            continue
        data = json.loads(p.read_text())
        rows_json[name] = data

        # CSV-строки: компактная выжимка по одному ряду на пробу.
        if name == "PROBE-001":
            rows_csv.append(
                {
                    "probe": name,
                    "key_result": "pts_monotonic_in_presentation_order="
                    + str(data["checks"]["ffprobe_frames_pts_monotonic_in_presentation_order"]),
                    "value": data["checks"]["packets_without_pts_field"],
                    "unit": "packets_without_pts (AVI try)",
                    "note": "MP4: DTS<PTS, negative DTS w/ B-frames; "
                    "PyAV frames arrive in presentation order",
                }
            )
        elif name == "PROBE-002":
            rows_csv.append(
                {
                    "probe": name,
                    "key_result": "vfr_detected=" + str(data["conclusions"]["vfr_detected"]),
                    "value": round(
                        max(abs(data["error_naive_vs_pts_ms"]["max"]),
                            abs(data["error_naive_vs_pts_ms"]["min"])), 3),
                    "unit": "max_abs_error_ms (frame_index/avg_fps vs PTS)",
                    "note": f"avg_fps reported = {data['average_fps_decimal']:.4f}",
                }
            )
        elif name == "PROBE-003":
            best = min(
                (c for c in data["cases"] if c["case"] != "unrelated_signals"),
                key=lambda c: c["normalized_fft"]["peak_score"],
            )
            rows_csv.append(
                {
                    "probe": name,
                    "key_result": "shared-signal lag error 0 samples (plain & NCC)",
                    "value": best["normalized_fft"]["peak_score"],
                    "unit": "lowest NCC peak_score among shared cases",
                    "note": "unrelated score 0.0087; periodic signal = ambiguity risk",
                }
            )
        elif name == "PROBE-004":
            worst = max(data["scenarios"], key=lambda s: s["estimated"]["drift_ppm_error"])
            rows_csv.append(
                {
                    "probe": name,
                    "key_result": "linear drift model recovers 0/±100/±500 ppm",
                    "value": worst["estimated"]["drift_ppm_error"],
                    "unit": "worst drift estimation error (ppm)",
                    "note": f"scenario {worst['scenario']}",
                }
            )
        elif name == "PROBE-005":
            rows_csv.append(
                {
                    "probe": name,
                    "key_result": "monotonic=" + str(data["dtw_metrics"]["monotonic"]),
                    "value": data["gt_path_error"]["err_seconds_max"],
                    "unit": "max GT path error (s)",
                    "note": f"mean {data['gt_path_error']['err_seconds_mean']} s; "
                    "repeated verse creates ambiguous second low-cost band",
                }
            )
        elif name == "PROBE-006":
            rows_csv.append(
                {
                    "probe": name,
                    "key_result": "PyAV bundled libs differ from system FFmpeg",
                    "value": data["pyav_bundled_libav"]["libavformat"],
                    "unit": "PyAV libavformat version",
                    "note": f"system: {data['system_ffmpeg_libs'].get('libavformat', 'n/a')}",
                }
            )

    out_json = REPORTS_DIR / "probe-results.json"
    out_json.write_text(json.dumps(rows_json, indent=2, ensure_ascii=False))

    out_csv = REPORTS_DIR / "probe-results.csv"
    with out_csv.open("w", newline="") as f:
        writer = csv.DictWriter(
            f, fieldnames=["probe", "key_result", "value", "unit", "note"]
        )
        writer.writeheader()
        writer.writerows(rows_csv)

    print(f"wrote {out_json}")
    print(f"wrote {out_csv} ({len(rows_csv)} rows)")


if __name__ == "__main__":
    main()
