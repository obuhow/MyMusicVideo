"""Bounded dataset revalidation gate for synthetic-v2 (R1-FINAL-GATE-C).

Runs the ``smoke`` and ``full`` profiles twice each (A/B) in separate clean
directories, validates every run independently, compares within-profile
SHA256 maps, compares against the available historical evidence and
revalidates the F02/F03/F05/F07 evidence and the lossy-proxy MAE calibration.

Only sanitized summaries are written to ``--report-dir``. Generated media stay
in ``--work-dir`` and are never part of the uploaded artifacts.

Resource contract of this script (documented, not cgroup-enforced):
sequential execution only, FFmpeg/PyAV threads capped by the generator (<= 2),
BLAS/OMP/MKL/NUMEXPR threads set to 1, an explicit timeout per subprocess, a
free-disk preflight before every run and a measured peak-RSS gate.

Usage:
    uv run python scripts/dataset_revalidation.py \
        --work-dir "$RUNNER_TEMP/dataset-revalidation" \
        --report-dir reports/r1-dataset-revalidation

Exit codes:
    0 - every gating check passed
    1 - one or more gating checks failed (details are still written)
    2 - usage/configuration error
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import signal
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from collections import Counter
from fractions import Fraction
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1
TASK_ID = "R1-FINAL-GATE-C"
DATASET_ID = "synthetic-v2"
SEED = 42
PROFILES = ("smoke", "full")
RUN_LABELS = ("a", "b")
EXPECTED_FIXTURES = 43
EXPECTED_FAMILIES = 22
EXPECTED_VALID = 42
EXPECTED_FAILURES = 1
VALIDATOR_MAE_THRESHOLD = 40.0
EXP001_MAE_THRESHOLD = 2.0
MAX_RSS_MIB = 2048
MIN_FREE_DISK_BYTES = 2 * 1024**3
DEFAULT_COMMAND_TIMEOUT_S = 600
TERMINATION_GRACE_S = 15
HISTORICAL_SMOKE_MANIFEST = Path("datasets/manifests/synthetic-v2.json")
HISTORICAL_FULL_EVIDENCE = Path("reports/r1-t4/fixture-results.json")
FOCUS_FIXTURES = (
    "F02_vfr",
    "F03_bframes",
    "F05_missing_ts",
    "F07_source",
    "F07_proxy_lossless",
    "F07_proxy_lossy",
    "F07_proxy_cfr",
)
F04_FIXTURES = ("F04_pcm", "F04_aac", "F04_editlist")
F04_EXCLUSIONS = {
    "F04_pcm": "included: PCM reference for the EXP-001 audio contract",
    "F04_aac": "excluded from EXP-001 GT metrics until L01/L02 are closed",
    "F04_editlist": "excluded from EXP-001 GT metrics until L01/L02 are closed",
}
OPEN_LIMITATIONS = ("L01", "L02", "L03", "L04", "L05", "L06")
THREAD_ENV = {
    "OMP_NUM_THREADS": "1",
    "OPENBLAS_NUM_THREADS": "1",
    "MKL_NUM_THREADS": "1",
    "NUMEXPR_NUM_THREADS": "1",
    "PYTHONHASHSEED": "0",
}
PUBLICATION_RUN_FIELDS = {
    "profile",
    "run",
    "label",
    "directory_label",
    "disk_free_bytes_before",
    "generate",
    "validate",
    "files_sha256",
    "media_sha256",
    "content_sha256",
    "file_count",
    "media_count",
    "total_bytes",
    "manifest_tool_versions",
    "semantic",
    "peak_rss_mib",
    "disk_free_bytes_after",
    "manifest_status",
    "run_failure_category",
}
PUBLICATION_PROCESS_FIELDS = {
    "label",
    "returncode",
    "timed_out",
    "timeout_seconds",
    "wall_seconds",
    "user_cpu_seconds",
    "system_cpu_seconds",
    "percent_cpu",
    "max_rss_kib",
    "max_rss_mib",
    "measured_with_gnu_time",
}

REPO_ROOT = Path(__file__).resolve().parents[1]


# ---------------------------------------------------------------------------
# Hashing and comparisons
# ---------------------------------------------------------------------------


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def file_sha_map(root: Path) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for path in sorted(root.rglob("*")):
        if path.is_file():
            mapping[path.relative_to(root).as_posix()] = sha256_file(path)
    return mapping


def canonical_content_sha(mapping: dict[str, str]) -> str:
    payload = json.dumps(mapping, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def media_sha_map(manifest: dict[str, Any]) -> dict[str, str]:
    return {
        entry["relative_path"]: entry["sha256"]
        for entry in manifest.get("media_index", [])
        if entry.get("relative_path") and entry.get("sha256")
    }


def compare_sha_maps(reference: dict[str, str], candidate: dict[str, str]) -> dict[str, Any]:
    common = sorted(set(reference) & set(candidate))
    matched = [key for key in common if reference[key] == candidate[key]]
    mismatched = [
        {"relative_path": key, "reference": reference[key], "candidate": candidate[key]}
        for key in common
        if reference[key] != candidate[key]
    ]
    missing = sorted(set(reference) - set(candidate))
    extra = sorted(set(candidate) - set(reference))
    return {
        "reference_entries": len(reference),
        "candidate_entries": len(candidate),
        "matched_entries": len(matched),
        "mismatched_count": len(mismatched),
        "mismatched": mismatched,
        "missing_in_candidate": missing,
        "extra_in_candidate": extra,
        "byte_compatible": not mismatched and not missing and not extra,
    }


def compare_run_maps(run_a: dict[str, Any], run_b: dict[str, Any]) -> dict[str, Any]:
    map_a = run_a.get("files_sha256", {})
    map_b = run_b.get("files_sha256", {})
    differences = [
        {"relative_path": key, "run_a": map_a.get(key), "run_b": map_b.get(key)}
        for key in sorted(set(map_a) | set(map_b))
        if map_a.get(key) != map_b.get(key)
    ]
    content_a = run_a.get("content_sha256")
    content_b = run_b.get("content_sha256")
    return {
        "files_run_a": len(map_a),
        "files_run_b": len(map_b),
        "content_sha256_run_a": content_a,
        "content_sha256_run_b": content_b,
        "identical": not differences and content_a is not None and content_a == content_b,
        "differences": differences,
    }


# ---------------------------------------------------------------------------
# Sanitization
# ---------------------------------------------------------------------------


def sanitize_text(text: str, replacements: tuple[tuple[str, str], ...] = ()) -> str:
    """Remove local paths and host identifiers from free-form output."""
    value = text or ""
    for raw, label in replacements:
        if raw:
            value = value.replace(raw, label)
    value = re.sub(r"/home/[A-Za-z0-9_.-]+", "<home>", value)
    value = re.sub(r"/Users/[A-Za-z0-9_.-]+", "<home>", value)
    value = re.sub(r"/tmp/[^\s\"']+", "<tmp-path>", value)
    value = re.sub(r"hostname=\"[^\"]*\"", 'hostname="redacted"', value)
    try:
        import socket

        host = socket.gethostname()
        if host:
            value = value.replace(host, "<host>")
    except OSError:
        pass
    return value


# ---------------------------------------------------------------------------
# Environment and process execution
# ---------------------------------------------------------------------------


def tool_version(name: str) -> str | None:
    try:
        completed = subprocess.run(
            [name, "-version"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        return None
    first = (completed.stdout or completed.stderr or "").splitlines()
    if not first:
        return None
    match = re.search(r"version\s+(\S+)", first[0], re.IGNORECASE)
    return match.group(1) if match else None


def library_version(distribution: str) -> str | None:
    from importlib import metadata

    try:
        return metadata.version(distribution)
    except metadata.PackageNotFoundError:
        return None


def memory_total_bytes() -> int | None:
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemTotal:"):
                return int(line.split()[1]) * 1024
    except (OSError, ValueError, IndexError):
        return None
    return None


def git_value(*args: str) -> str | None:
    try:
        completed = subprocess.run(
            ["git", *args],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        return None
    if completed.returncode != 0:
        return None
    return completed.stdout.strip() or None


def environment_info(work_dir: Path) -> dict[str, Any]:
    uname = platform.uname()
    return {
        "schema_version": SCHEMA_VERSION,
        "task": TASK_ID,
        "os": {"system": uname.system, "release": uname.release, "machine": uname.machine},
        "cpu_count": os.cpu_count(),
        "mem_total_bytes": memory_total_bytes(),
        "disk_free_bytes": shutil.disk_usage(work_dir).free,
        "python": sys.version.split()[0],
        "libraries": {
            name: library_version(name)
            for name in ("numpy", "scipy", "soundfile", "av", "psutil")
        },
        "tools": {"ffmpeg": tool_version("ffmpeg"), "ffprobe": tool_version("ffprobe")},
        "git": {
            "sha": git_value("rev-parse", "HEAD"),
            "branch": git_value("rev-parse", "--abbrev-ref", "HEAD"),
        },
        "ci": {
            "github_workflow": os.environ.get("GITHUB_WORKFLOW"),
            "github_run_id": os.environ.get("GITHUB_RUN_ID"),
            "github_run_attempt": os.environ.get("GITHUB_RUN_ATTEMPT"),
            "github_sha": os.environ.get("GITHUB_SHA"),
            "github_ref_name": os.environ.get("GITHUB_REF_NAME"),
            "runner_os": os.environ.get("RUNNER_OS"),
            "runner_arch": os.environ.get("RUNNER_ARCH"),
            "image_os": os.environ.get("ImageOS"),
            "image_version": os.environ.get("ImageVersion"),
        },
    }


def _parse_wall(value: str) -> float | None:
    parts = value.strip().split(":")
    try:
        numbers = [float(part) for part in parts]
    except ValueError:
        return None
    total = 0.0
    for number in numbers:
        total = total * 60 + number
    return total


def parse_time_v(text: str) -> dict[str, Any]:
    """Parse GNU time -v output into numeric measurements only."""
    patterns = {
        "user_cpu_seconds": r"User time \(seconds\):\s*([0-9.]+)",
        "system_cpu_seconds": r"System time \(seconds\):\s*([0-9.]+)",
        "percent_cpu": r"Percent of CPU this job got:\s*([0-9.]+)%",
        "max_rss_kib": r"Maximum resident set size \(kbytes\):\s*([0-9]+)",
        "exit_status": r"Exit status:\s*([0-9]+)",
    }
    parsed: dict[str, Any] = {}
    for key, pattern in patterns.items():
        match = re.search(pattern, text)
        if match:
            parsed[key] = float(match.group(1)) if "." in match.group(1) else int(match.group(1))
    wall = re.search(r"Elapsed \(wall clock\) time.*?:\s*([0-9:.]+)", text)
    if wall:
        parsed["wall_seconds"] = _parse_wall(wall.group(1))
    return parsed


def _terminate_group(proc: subprocess.Popen, sig: int) -> None:
    try:
        os.killpg(os.getpgid(proc.pid), sig)
    except (ProcessLookupError, PermissionError):
        pass


def run_measured(
    command: list[str],
    command_label: str,
    log_path: Path,
    timeout_s: int,
    replacements: tuple[tuple[str, str], ...] = (),
) -> dict[str, Any]:
    """Run one command sequentially with an explicit timeout and measurements."""
    env = dict(os.environ)
    env.update(THREAD_ENV)
    time_binary = shutil.which("time")
    time_file = log_path.with_suffix(".time")
    if time_file.exists():
        time_file.unlink()
    measured = [time_binary, "-v", "-o", str(time_file), *command] if time_binary else command

    started = time.monotonic()
    timed_out = False
    with log_path.open("wb") as log_handle:
        proc = subprocess.Popen(
            measured,
            cwd=REPO_ROOT,
            env=env,
            stdout=log_handle,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        try:
            returncode = proc.wait(timeout=timeout_s)
        except subprocess.TimeoutExpired:
            timed_out = True
            _terminate_group(proc, signal.SIGTERM)
            try:
                proc.wait(timeout=TERMINATION_GRACE_S)
            except subprocess.TimeoutExpired:
                _terminate_group(proc, signal.SIGKILL)
                proc.wait()
            returncode = 124
    wall_seconds = time.monotonic() - started

    timing: dict[str, Any] = {}
    if time_file.exists():
        timing = parse_time_v(time_file.read_text(errors="replace"))
        time_file.unlink()
    timing.setdefault("wall_seconds", round(wall_seconds, 3))
    max_rss_kib = timing.get("max_rss_kib")
    record: dict[str, Any] = {
        "label": command_label,
        "returncode": returncode,
        "timed_out": timed_out,
        "timeout_seconds": timeout_s,
        "wall_seconds": timing.get("wall_seconds"),
        "user_cpu_seconds": timing.get("user_cpu_seconds"),
        "system_cpu_seconds": timing.get("system_cpu_seconds"),
        "percent_cpu": timing.get("percent_cpu"),
        "max_rss_kib": max_rss_kib,
        "max_rss_mib": round(max_rss_kib / 1024, 3) if max_rss_kib else None,
        "measured_with_gnu_time": time_binary is not None,
    }
    if returncode != 0:
        tail = log_path.read_text(errors="replace").splitlines()[-40:]
        record["log_tail"] = sanitize_text("\n".join(tail), replacements)
    return record


# ---------------------------------------------------------------------------
# Dataset semantics
# ---------------------------------------------------------------------------


def _required_families() -> tuple[str, ...]:
    # Imported lazily: the project module pulls the media stack, which is not
    # needed for the pure comparison helpers used by unit tests.
    from mymusicvideo.synthetic.validation import REQUIRED_FAMILIES

    return tuple(REQUIRED_FAMILIES)


def family_ids(fixtures: list[dict[str, Any]]) -> set[str]:
    present: set[str] = set()
    for fixture in fixtures:
        match = re.match(r"([FAP]\d{2})", fixture.get("fixture_id", ""))
        if match:
            present.add(match.group(1))
    return present


def semantic_summary(
    manifest: dict[str, Any], validate: dict[str, Any] | None
) -> dict[str, Any]:
    fixtures = manifest.get("fixtures", []) if manifest else []
    statuses = Counter(fixture.get("validation_status") for fixture in fixtures)
    present = family_ids(fixtures)
    required = set(_required_families())
    expected_failures = [
        fixture.get("fixture_id")
        for fixture in fixtures
        if fixture.get("validation_status") == "EXPECTED_FAILURE"
    ]
    checks = {
        "validate_exit_zero": bool(validate) and validate.get("returncode") == 0,
        "fixture_count_43": len(fixtures) == EXPECTED_FIXTURES,
        "families_22_all_required": len(present) == EXPECTED_FAMILIES and present == required,
        "valid_42": statuses.get("VALID", 0) == EXPECTED_VALID,
        "expected_failure_1": statuses.get("EXPECTED_FAILURE", 0) == EXPECTED_FAILURES,
        "invalid_0": statuses.get("INVALID", 0) == 0,
        "unsupported_0": statuses.get("UNSUPPORTED", 0) == 0,
    }
    return {
        "fixture_count": len(fixtures),
        "family_count": len(present),
        "missing_families": sorted(required - present),
        "status_counts": dict(sorted(statuses.items())),
        "expected_failure_fixture_ids": expected_failures,
        "checks": checks,
        "passed": all(checks.values()),
    }


def _fixture_by_id(fixtures: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {fixture.get("fixture_id", ""): fixture for fixture in fixtures}


def _observed(by_id: dict[str, dict[str, Any]], fixture_id: str) -> dict[str, Any]:
    return (by_id.get(fixture_id) or {}).get("observed_properties") or {}


def _strictly_increasing(values: list[Any]) -> bool:
    pairs = zip(values, values[1:], strict=False)
    return all(isinstance(b, int) and isinstance(a, int) and b > a for a, b in pairs)


def _nondecreasing(values: list[Any]) -> bool:
    pairs = zip(values, values[1:], strict=False)
    return all(isinstance(b, int) and isinstance(a, int) and b >= a for a, b in pairs)


def mae_summary(values: list[Any] | None) -> dict[str, Any]:
    numbers = [float(value) for value in values or []]
    if not numbers:
        return {
            "count": 0,
            "max": None,
            "mean": None,
            "validator_threshold": VALIDATOR_MAE_THRESHOLD,
            "validator_pass": None,
            "exp001_threshold": EXP001_MAE_THRESHOLD,
            "exp001_pass": None,
        }
    maximum = max(numbers)
    return {
        "count": len(numbers),
        "max": maximum,
        "mean": sum(numbers) / len(numbers),
        "validator_threshold": VALIDATOR_MAE_THRESHOLD,
        "validator_pass": maximum <= VALIDATOR_MAE_THRESHOLD,
        "exp001_threshold": EXP001_MAE_THRESHOLD,
        "exp001_pass": maximum <= EXP001_MAE_THRESHOLD,
        "margin_to_validator": VALIDATOR_MAE_THRESHOLD - maximum,
        "margin_to_exp001": EXP001_MAE_THRESHOLD - maximum,
    }


def focus_evidence(fixtures: list[dict[str, Any]]) -> dict[str, Any]:
    """Extract the F02/F03/F05/F07 evidence that must be revalidated."""
    by_id = _fixture_by_id(fixtures)

    def status(fixture_id: str) -> Any:
        return (by_id.get(fixture_id) or {}).get("validation_status")

    evidence: dict[str, Any] = {
        "statuses": {fixture_id: status(fixture_id) for fixture_id in FOCUS_FIXTURES}
    }

    f02 = _observed(by_id, "F02_vfr")
    pts = [value for value in f02.get("integer_pts") or [] if isinstance(value, int)]
    times = f02.get("rational_presentation_times_s") or []
    rational_matches = len(times) == len(pts) and all(
        str(Fraction(value, 1000)) == text for value, text in zip(pts, times, strict=True)
    )
    intervals = sorted({str(value) for value in f02.get("vfr_intervals_s") or []})
    evidence["F02_vfr"] = {
        "decoded_frame_count": f02.get("decoded_frame_count"),
        "first_four_integer_pts": pts[:4],
        "integer_pts_strictly_increasing": _strictly_increasing(pts),
        "rational_times_match_pts_at_1_1000": rational_matches,
        "distinct_vfr_intervals_s": intervals,
        "is_vfr": len(intervals) > 1,
        "max_quantization_error_s": f02.get("maximum_timestamp_quantization_error_s"),
    }

    f03 = _observed(by_id, "F03_bframes")
    dts = f03.get("packet_dts") or []
    packet_pts = f03.get("packet_pts") or []
    decoded_ids = f03.get("decoded_frame_ids") or []
    pict_types = f03.get("pict_types") or []
    evidence["F03_bframes"] = {
        "observed_stream_time_base": f03.get("observed_stream_time_base"),
        "b_frame_count": f03.get("b_frame_count"),
        "pict_type_b_count": sum(1 for value in pict_types if value == "B"),
        "packet_decode_order_verified": f03.get("packet_decode_order_verified"),
        "presentation_order_verified": f03.get("presentation_order_verified"),
        "packet_dts_nondecreasing": _nondecreasing(dts),
        "packet_pts_reordered": packet_pts != sorted(packet_pts),
        "negative_dts_count": sum(1 for value in dts if isinstance(value, int) and value < 0),
        "decoded_ids_are_presentation_order": decoded_ids == sorted(decoded_ids)
        and decoded_ids == list(range(len(decoded_ids))),
    }

    f05 = _observed(by_id, "F05_missing_ts")
    f05_gt = (by_id.get("F05_missing_ts") or {}).get("ground_truth") or {}
    evidence["F05_missing_ts"] = {
        "missing_packet_pts_count": f05.get("missing_packet_pts_count"),
        "missing_decoded_frame_pts_count": f05.get("missing_decoded_frame_pts_count"),
        "best_effort_timestamp_count": f05.get("best_effort_timestamp_count"),
        "first_three_integer_pts": (f05.get("integer_pts") or [])[:3],
        "decoded_pts_present_for_all_frames": f05.get("missing_decoded_frame_pts_count") == 0,
        "ground_truth_has_no_per_frame_times": "frames" not in f05_gt,
        "packet_pts_semantics": f05.get("packet_pts_semantics"),
        "decoded_pts_semantics": f05.get("decoded_pts_semantics"),
        "reconstructed_timestamp_semantics": f05.get("reconstructed_timestamp_semantics"),
    }

    for fixture_id in ("F07_source", "F07_proxy_lossless", "F07_proxy_lossy", "F07_proxy_cfr"):
        observed = _observed(by_id, fixture_id)
        entry: dict[str, Any] = {
            "decoded_frame_count": observed.get("decoded_frame_count"),
            "mapping_entry_count": observed.get("proxy_mapping_entry_count"),
            "observed_stream_time_base": observed.get("observed_stream_time_base"),
        }
        if fixture_id == "F07_proxy_lossless":
            matches = observed.get("lossless_pixel_frame_matches") or []
            entry["lossless_frame_count"] = len(matches)
            entry["lossless_all_frames_match"] = bool(matches) and all(matches)
        if fixture_id == "F07_proxy_lossy":
            entry.update(mae_summary(observed.get("proxy_mean_absolute_pixel_error")))
        if fixture_id == "F07_proxy_cfr":
            source_ids = observed.get("decoded_frame_ids") or []
            entry["output_frame_count"] = len(source_ids)
            entry["source_ids_nondecreasing"] = _nondecreasing(source_ids)
        evidence[fixture_id] = entry

    source_hashes = (by_id.get("F07_source") or {}).get("sha256") or {}
    lossless_hashes = (by_id.get("F07_proxy_lossless") or {}).get("sha256") or {}
    evidence["F07_proxy_lossless_sha_equals_source"] = bool(source_hashes) and (
        sorted(source_hashes.values()) == sorted(lossless_hashes.values())
    )
    return evidence


def focus_checks(evidence: dict[str, Any]) -> dict[str, dict[str, Any]]:
    f02 = evidence["F02_vfr"]
    f03 = evidence["F03_bframes"]
    f05 = evidence["F05_missing_ts"]
    lossy = evidence["F07_proxy_lossy"]
    cfr = evidence["F07_proxy_cfr"]
    lossless = evidence["F07_proxy_lossless"]
    checks = {
        "F02": {
            "passed": bool(
                f02["integer_pts_strictly_increasing"]
                and f02["rational_times_match_pts_at_1_1000"]
                and f02["is_vfr"]
            ),
            "details": {
                "integer_pts_strictly_increasing": f02["integer_pts_strictly_increasing"],
                "rational_times_match_pts_at_1_1000": f02["rational_times_match_pts_at_1_1000"],
                "is_vfr": f02["is_vfr"],
            },
        },
        "F03": {
            "passed": bool(
                (f03["b_frame_count"] or 0) >= 1
                and f03["packet_decode_order_verified"] is True
                and f03["presentation_order_verified"] is True
                and f03["packet_dts_nondecreasing"]
                and f03["packet_pts_reordered"]
                and f03["decoded_ids_are_presentation_order"]
            ),
            "details": {
                "b_frame_count": f03["b_frame_count"],
                "packet_decode_order_verified": f03["packet_decode_order_verified"],
                "presentation_order_verified": f03["presentation_order_verified"],
                "packet_dts_nondecreasing": f03["packet_dts_nondecreasing"],
                "packet_pts_reordered": f03["packet_pts_reordered"],
                "decoded_ids_are_presentation_order": f03[
                    "decoded_ids_are_presentation_order"
                ],
            },
        },
        "F05": {
            "passed": bool(
                f05["missing_decoded_frame_pts_count"] == 0
                and f05["decoded_pts_present_for_all_frames"]
                and f05["ground_truth_has_no_per_frame_times"]
                and f05["packet_pts_semantics"]
                and f05["decoded_pts_semantics"]
                and f05["reconstructed_timestamp_semantics"]
            ),
            "details": {
                "missing_decoded_frame_pts_count": f05["missing_decoded_frame_pts_count"],
                "ground_truth_has_no_per_frame_times": f05[
                    "ground_truth_has_no_per_frame_times"
                ],
                "semantics_documented": bool(
                    f05["packet_pts_semantics"]
                    and f05["decoded_pts_semantics"]
                    and f05["reconstructed_timestamp_semantics"]
                ),
            },
        },
        "F07": {
            "passed": bool(
                lossy["validator_pass"] is True
                and lossy["mapping_entry_count"] == lossy["decoded_frame_count"]
                and cfr["mapping_entry_count"] == cfr["decoded_frame_count"]
                and cfr["source_ids_nondecreasing"]
                and lossless["lossless_all_frames_match"]
                and lossless["mapping_entry_count"] == lossless["decoded_frame_count"]
            ),
            "details": {
                "lossy_mae_max": lossy["max"],
                "lossy_validator_pass": lossy["validator_pass"],
                "lossy_exp001_pass": lossy["exp001_pass"],
                "lossy_mapping_entries_match_frames": lossy["mapping_entry_count"]
                == lossy["decoded_frame_count"],
                "cfr_mapping_entries_match_frames": cfr["mapping_entry_count"]
                == cfr["decoded_frame_count"],
                "cfr_source_ids_nondecreasing": cfr["source_ids_nondecreasing"],
                "lossless_all_frames_match": lossless["lossless_all_frames_match"],
            },
        },
    }
    return checks


def focus_comparison(historical: dict[str, Any], current: dict[str, Any]) -> dict[str, Any]:
    """Compare current evidence with historical evidence, field by field.

    Booleans describe semantic invariants; every other value is an
    environment-sensitive calibration observation (counts, MAE, time bases).
    """
    result: dict[str, Any] = {}
    for fixture_id in FOCUS_FIXTURES:
        old = historical.get(fixture_id) or {}
        new = current.get(fixture_id) or {}
        fields: dict[str, Any] = {}
        for key in sorted(set(old) | set(new)):
            old_value = old.get(key)
            new_value = new.get(key)
            classification = (
                "semantic"
                if isinstance(old_value, bool) or isinstance(new_value, bool)
                else "calibration"
            )
            fields[key] = {
                "historical": old_value,
                "current": new_value,
                "equal": old_value == new_value,
                "class": classification,
            }
        semantic_fields = [v for v in fields.values() if v["class"] == "semantic"]
        calibration_fields = [v for v in fields.values() if v["class"] == "calibration"]
        result[fixture_id] = {
            "fields": fields,
            "semantic_compatible": all(v["equal"] for v in semantic_fields),
            "calibration_compatible": all(v["equal"] for v in calibration_fields),
        }
    old_status = historical.get("statuses") or {}
    new_status = current.get("statuses") or {}
    status_entry = {
        "historical": old_status,
        "current": new_status,
        "equal": old_status == new_status,
        "class": "semantic",
    }
    fixture_entries = {key: entry for key, entry in result.items() if key != "statuses"}
    result["statuses"] = status_entry
    result["historical_semantic_compatibility"] = (
        all(entry["semantic_compatible"] for entry in fixture_entries.values())
        and old_status == new_status
    )
    result["historical_calibration_compatibility"] = all(
        entry["calibration_compatible"] for entry in fixture_entries.values()
    )
    return result


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------


def prepare_clean_dir(path: Path) -> None:
    if path.exists():
        shutil.rmtree(path)
    path.mkdir(parents=True, exist_ok=True)


def directory_bytes(root: Path) -> int:
    return sum(path.stat().st_size for path in root.rglob("*") if path.is_file())


def run_dataset(
    profile: str,
    run_label: str,
    work_dir: Path,
    timeout_s: int,
    replacements: tuple[tuple[str, str], ...],
) -> dict[str, Any]:
    label = f"{profile}-{run_label}"
    run_dir = work_dir / label
    prepare_clean_dir(run_dir)
    logs_dir = work_dir / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)

    record: dict[str, Any] = {
        "profile": profile,
        "run": run_label,
        "label": label,
        "directory_label": label,
        "disk_free_bytes_before": shutil.disk_usage(work_dir).free,
    }
    if record["disk_free_bytes_before"] < MIN_FREE_DISK_BYTES:
        record["error"] = (
            f"insufficient free disk before run: {record['disk_free_bytes_before']} "
            f"< {MIN_FREE_DISK_BYTES}"
        )
        record["generate"] = None
        record["validate"] = None
        record["semantic"] = semantic_summary({}, None)
        record["files_sha256"] = {}
        record["media_sha256"] = {}
        record["content_sha256"] = None
        return record

    record["generate"] = run_measured(
        [
            sys.executable,
            "-m",
            "mymusicvideo.synthetic",
            "generate",
            "--family",
            "all",
            "--profile",
            profile,
            "--seed",
            str(SEED),
            "--output",
            str(run_dir),
        ],
        command_label=(
            f"python -m mymusicvideo.synthetic generate --family all "
            f"--profile {profile} --seed {SEED} --output <work-dir>/{label}"
        ),
        log_path=logs_dir / f"{label}-generate.log",
        timeout_s=timeout_s,
        replacements=replacements,
    )

    validate: dict[str, Any] | None = None
    manifest_path = run_dir / "manifest.json"
    if record["generate"]["returncode"] == 0 and manifest_path.exists():
        validate = run_measured(
            [
                sys.executable,
                "-m",
                "mymusicvideo.synthetic",
                "validate",
                "--input",
                str(run_dir),
            ],
            command_label=(
                "python -m mymusicvideo.synthetic validate "
                f"--input <work-dir>/{label}"
            ),
            log_path=logs_dir / f"{label}-validate.log",
            timeout_s=timeout_s,
            replacements=replacements,
        )
    record["validate"] = validate

    manifest: dict[str, Any] = {}
    if manifest_path.exists():
        try:
            manifest = json.loads(manifest_path.read_text())
        except json.JSONDecodeError as exc:
            record["manifest_error"] = str(exc)

    record["files_sha256"] = file_sha_map(run_dir) if run_dir.exists() else {}
    record["media_sha256"] = media_sha_map(manifest)
    record["content_sha256"] = (
        canonical_content_sha(record["files_sha256"]) if record["files_sha256"] else None
    )
    record["file_count"] = len(record["files_sha256"])
    record["media_count"] = len(record["media_sha256"])
    record["total_bytes"] = directory_bytes(run_dir) if run_dir.exists() else 0
    record["manifest_tool_versions"] = manifest.get("tool_versions")
    record["semantic"] = semantic_summary(manifest, validate)
    record["fixtures"] = manifest.get("fixtures", [])
    record["peak_rss_mib"] = max(
        [
            value
            for value in (
                (record["generate"] or {}).get("max_rss_mib"),
                (validate or {}).get("max_rss_mib"),
            )
            if value is not None
        ]
        or [None]
    )
    record["disk_free_bytes_after"] = shutil.disk_usage(work_dir).free
    return record


def fixture_results_summary(runs: dict[str, dict[str, Any]]) -> dict[str, Any]:
    summary: dict[str, Any] = {"schema_version": SCHEMA_VERSION, "task": TASK_ID, "runs": {}}
    for label, run in runs.items():
        fixtures = []
        for fixture in run.get("fixtures", []):
            fixtures.append(
                {
                    "fixture_id": fixture.get("fixture_id"),
                    "family": fixture.get("family"),
                    "validation_status": fixture.get("validation_status"),
                    "validation_errors": fixture.get("validation_errors", []),
                    "sha256": fixture.get("sha256", {}),
                    "size_bytes": fixture.get("size_bytes", {}),
                }
            )
        summary["runs"][label] = {
            "directory_label": run["directory_label"],
            "semantic": run["semantic"],
            "fixture_count": len(fixtures),
            "fixtures": fixtures,
        }
    return summary


def _publication_process_result(record: dict[str, Any] | None) -> dict[str, Any] | None:
    """Keep measured subprocess results, but withhold free-form captured output."""
    if record is None:
        return None
    unknown = set(record) - PUBLICATION_PROCESS_FIELDS - {"log_tail"}
    if unknown:
        raise ValueError("unsupported subprocess result for publication")
    result = {key: value for key, value in record.items() if key in PUBLICATION_PROCESS_FIELDS}
    if "log_tail" in record:
        if record.get("timed_out"):
            result["failure_category"] = "subprocess_timeout"
        elif record.get("returncode") != 0:
            result["failure_category"] = "subprocess_nonzero_exit"
        else:
            result["failure_category"] = "subprocess_diagnostic_withheld"
    return result


def _publication_run(run: dict[str, Any]) -> dict[str, Any]:
    """Project a run onto scientific fields safe and necessary to publish."""
    private_fields = {"fixtures", "error", "manifest_error"}
    unknown = set(run) - PUBLICATION_RUN_FIELDS - private_fields
    if unknown:
        raise ValueError("unsupported run result for publication")
    result = {
        key: value
        for key, value in run.items()
        if key in PUBLICATION_RUN_FIELDS - {"generate", "validate"}
    }
    if "error" in run:
        result["run_failure_category"] = "insufficient_free_disk"
    if "manifest_error" in run:
        result["manifest_status"] = "invalid"
    result["generate"] = _publication_process_result(run.get("generate"))
    result["validate"] = _publication_process_result(run.get("validate"))
    return result


def _historical_fixtures(path: Path) -> list[dict[str, Any]]:
    data = json.loads((REPO_ROOT / path).read_text())
    return data.get("fixtures", [])


def _historical_full_fixtures() -> list[dict[str, Any]]:
    data = json.loads((REPO_ROOT / HISTORICAL_FULL_EVIDENCE).read_text())
    return data.get("profiles", {}).get("full", {}).get("fixtures", [])


def _historical_media_map(fixtures: list[dict[str, Any]]) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for fixture in fixtures:
        for relative_path, digest in (fixture.get("sha256") or {}).items():
            mapping[relative_path] = digest
    return mapping


def historical_comparisons(
    runs: dict[str, dict[str, Any]], environment: dict[str, Any]
) -> dict[str, Any]:
    smoke_manifest = json.loads((REPO_ROOT / HISTORICAL_SMOKE_MANIFEST).read_text())
    full_fixtures = _historical_full_fixtures()
    smoke_reference = media_sha_map(smoke_manifest)
    full_reference = _historical_media_map(full_fixtures)
    smoke_current = runs["smoke-a"]["media_sha256"]
    full_current = runs["full-a"]["media_sha256"]
    current_tools = (runs["smoke-a"].get("manifest_tool_versions") or {})
    smoke_tools = smoke_manifest.get("tool_versions") or {}

    def classify(comparison: dict[str, Any], historical_tools: dict[str, Any]) -> str:
        if comparison["byte_compatible"]:
            return "historical_byte_compatible"
        if historical_tools == current_tools:
            return "unexplained_byte_difference_same_declared_tools"
        return "environment_difference_suspected"

    smoke_comparison = compare_sha_maps(smoke_reference, smoke_current)
    full_comparison = compare_sha_maps(full_reference, full_current)
    return {
        "smoke_vs_historical_manifest": {
            "reference": HISTORICAL_SMOKE_MANIFEST.as_posix(),
            "reference_profile": "smoke",
            "comparison": smoke_comparison,
            "classification": classify(smoke_comparison, smoke_tools),
            "historical_tool_versions": smoke_tools,
            "current_tool_versions": current_tools,
            "tool_versions_equal": smoke_tools == current_tools,
        },
        "full_vs_historical_full_evidence": {
            "reference": HISTORICAL_FULL_EVIDENCE.as_posix(),
            "reference_profile": "full",
            "comparison": full_comparison,
            "classification": classify(full_comparison, smoke_tools),
            "note": (
                "The full profile is compared only with the historical full-profile "
                "evidence, never with the smoke manifest."
            ),
        },
        "environment": environment,
    }


# ---------------------------------------------------------------------------
# Artifacts
# ---------------------------------------------------------------------------


def write_junit(path: Path, checks: list[dict[str, Any]], duration_s: float) -> None:
    failures = sum(1 for check in checks if not check["passed"])
    suite = ET.Element(
        "testsuite",
        name="dataset-revalidation",
        tests=str(len(checks)),
        failures=str(failures),
        errors="0",
        skipped="0",
        time=f"{duration_s:.3f}",
    )
    for check in checks:
        case = ET.SubElement(
            suite,
            "testcase",
            classname="dataset-revalidation",
            name=check["name"],
            time=f"{check.get('time', 0.0):.3f}",
        )
        if not check["passed"]:
            failure = ET.SubElement(
                case,
                "failure",
                message=sanitize_text(check.get("message", "gating check failed"))[:500],
            )
            failure.text = sanitize_text(json.dumps(check.get("details", {}), sort_keys=True))
    tree = ET.ElementTree(suite)
    ET.indent(tree, space="  ")
    path.parent.mkdir(parents=True, exist_ok=True)
    tree.write(path, encoding="utf-8", xml_declaration=True)


def _markdown_table(header: list[str], rows: list[list[Any]]) -> list[str]:
    lines = ["| " + " | ".join(header) + " |", "|" + "|".join(["---"] * len(header)) + "|"]
    for row in rows:
        lines.append("| " + " | ".join(_format_cell(value) for value in row) + " |")
    return lines


def _format_cell(value: Any) -> str:
    if value is None:
        return "NOT MEASURED"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, float):
        return f"{value:.6g}"
    return str(value).replace("|", "\\|")


def write_report(path: Path, result: dict[str, Any]) -> None:
    runs = result["runs"]
    comparisons = result["historical_comparisons"]
    focus = result["focus"]
    mae = result["mae"]
    lines: list[str] = []
    add = lines.append

    add("# R1-FINAL-GATE-C - Dataset Revalidation Report")
    add("")
    add("- Task: `R1-FINAL-GATE-C`")
    add(f"- Dataset: `{DATASET_ID}` (schema 2), seed {SEED}")
    add(f"- Exact commit: `{result['environment']['git']['sha'] or 'NOT MEASURED'}`")
    ci = result["environment"].get("ci") or {}
    add(f"- Workflow: `{ci.get('github_workflow') or 'local'}`")
    add(f"- Run id: `{ci.get('github_run_id') or 'local'}`")
    add(f"- Generated at: {result['generated_at']} (UTC)")
    add(f"- Gating verdict: **{'PASS' if result['gates_passed'] else 'FAIL'}**")
    mae_finding = mae["exp001_finding"]
    add(f"- EXP-001 lossy MAE finding: **{mae_finding['status']}** "
        f"(max {_format_cell(mae_finding['max'])}, threshold {EXP001_MAE_THRESHOLD})")
    add("")

    add("## 1. Execution contract")
    add("")
    add("- Locked dependencies: `uv sync --locked --group dev --group research`.")
    add(f"- Seed: {SEED}; profiles `smoke` and `full`, each generated twice (A/B) in")
    add("  separate clean directories.")
    add("- Sequential execution only; no parallel generation.")
    add("- FFmpeg/PyAV threads <= 2 (generator code); OMP/OPENBLAS/MKL/NUMEXPR = 1.")
    add(f"- Explicit timeouts: job 30 min, step 25 min, each subprocess "
        f"{result['command_timeout']} s.")
    add(f"- Memory bound: measured peak RSS gate at {MAX_RSS_MIB} MiB per command.")
    add(f"- Disk bound: >= {MIN_FREE_DISK_BYTES} bytes free checked before each run;")
    add("  measured bytes reported below.")
    add("- Generated media remain in the work directory and are not uploaded.")
    add("")

    add("## 2. Resource environment and Resource Guard")
    add("")
    env = result["environment"]
    add(f"- Runner image: `{env['ci'].get('image_os') or 'NOT MEASURED'}` / "
        f"`{env['ci'].get('image_version') or 'NOT MEASURED'}`; "
        f"CPU count: {env['cpu_count']}; "
        f"RAM total: {_format_cell(env['mem_total_bytes'])} bytes.")
    add("- Resource Guard is a local-host admission control (cgroup/flock).")
    add("- This GitHub-hosted CI job does **not** claim cgroup enforcement; Resource Guard")
    add("  internals were not modified and its cgroup controls are not asserted here.")
    add("- Applicable Resource Guard defaults for local runs: 5 GiB MemAvailable, 15 GiB")
    add("  free disk, 4 GiB memory max, 512 MiB swap max, 400% CPU quota, one heavy job.")
    add("- Controls actually applied in CI: sequential execution, thread caps, explicit")
    add("  timeouts, measured peak RSS and a disk preflight. No cgroup limit is claimed.")
    add("")

    add("## 3. Runs")
    add("")
    rows = []
    for label, run in runs.items():
        generate = run.get("generate") or {}
        validate = run.get("validate") or {}
        semantic = run["semantic"]
        statuses = semantic["status_counts"]
        rows.append(
            [
                label,
                generate.get("returncode"),
                generate.get("wall_seconds"),
                generate.get("max_rss_mib"),
                validate.get("returncode"),
                semantic["fixture_count"],
                semantic["family_count"],
                statuses.get("VALID", 0),
                statuses.get("EXPECTED_FAILURE", 0),
                statuses.get("INVALID", 0),
                statuses.get("UNSUPPORTED", 0),
                run.get("total_bytes"),
            ]
        )
    lines.extend(
        _markdown_table(
            [
                "Run",
                "Gen exit",
                "Gen wall s",
                "Gen max RSS MiB",
                "Validate exit",
                "Fixtures",
                "Families",
                "VALID",
                "EXPECTED_FAILURE",
                "INVALID",
                "UNSUPPORTED",
                "Bytes",
            ],
            rows,
        )
    )
    add("")
    add("Semantic acceptance for every run: 43 fixtures, 22/22 required families,")
    add("42 VALID, 1 EXPECTED_FAILURE, 0 INVALID, 0 UNSUPPORTED.")
    add("")

    add("## 4. Semantic validation (acceptance)")
    add("")
    for label, run in runs.items():
        failed = [name for name, ok in run["semantic"]["checks"].items() if not ok]
        add(f"- `{label}`: {'PASS' if run['semantic']['passed'] else 'FAIL'}"
            + (f" (failed: {', '.join(failed)})" if failed else "")
            + f"; EXPECTED_FAILURE fixture: {run['semantic']['expected_failure_fixture_ids']}.")
    add("")

    add("## 5. Current reproducibility (within profile)")
    add("")
    rows = []
    for profile in PROFILES:
        comparison = result["reproducibility"][profile]
        rows.append(
            [
                profile,
                comparison["files_run_a"],
                comparison["files_run_b"],
                f"`{comparison['content_sha256_run_a']}`",
                f"`{comparison['content_sha256_run_b']}`",
                len(comparison["differences"]),
                comparison["identical"],
            ]
        )
    lines.extend(
        _markdown_table(
            ["Profile", "Files A", "Files B", "Content SHA256 A", "Content SHA256 B",
             "Differences", "Identical"],
            rows,
        )
    )
    add("")
    add("Content SHA256 is the SHA256 of the canonical JSON of the sorted")
    add("relative-path -> file-SHA256 map of the whole run directory.")
    add("")

    add("## 6. Historical evidence comparison")
    add("")
    smoke = comparisons["smoke_vs_historical_manifest"]
    full = comparisons["full_vs_historical_full_evidence"]
    for title, entry in (
        ("Smoke vs `datasets/manifests/synthetic-v2.json`", smoke),
        ("Full vs `reports/r1-t4/fixture-results.json` (full profile)", full),
    ):
        comparison = entry["comparison"]
        add(f"### {title}")
        add("")
        add(f"- Reference entries: {comparison['reference_entries']}; "
            f"current entries: {comparison['candidate_entries']}.")
        add(f"- Matched: {comparison['matched_entries']}; mismatched: "
            f"{comparison['mismatched_count']}; missing: "
            f"{len(comparison['missing_in_candidate'])}; extra: "
            f"{len(comparison['extra_in_candidate'])}.")
        add(f"- Historical byte compatibility: "
            f"**{'PASS' if comparison['byte_compatible'] else 'FAIL'}**.")
        add(f"- Classification: `{entry['classification']}`.")
        tools = entry.get("historical_tool_versions") or {}
        current_tools = entry.get("current_tool_versions") or {}
        add(f"- Historical tools: {tools}; current tools: {current_tools}.")
        if comparison["mismatched"]:
            shown = comparison["mismatched"][:5]
            add("- First mismatches:")
            for item in shown:
                add(f"  - `{item['relative_path']}`: historical "
                    f"`{item['reference'][:16]}...`, current `{item['candidate'][:16]}...`.")
            if comparison["mismatched_count"] > len(shown):
                remaining = comparison["mismatched_count"] - len(shown)
                add(f"  - ... {remaining} more in the JSON artifact.")
        add("")
    add("The full profile is never compared directly with the smoke manifest as a")
    add("reproducibility test; only the historical full-profile evidence is used.")
    add("")

    add("## 7. F02/F03/F05/F07 revalidation")
    add("")
    rows = []
    for fixture_id in FOCUS_FIXTURES:
        smoke_entry = focus["comparisons"]["smoke"].get(fixture_id, {})
        full_entry = focus["comparisons"]["full"].get(fixture_id, {})
        rows.append(
            [
                fixture_id,
                focus["current"]["smoke-a"]["statuses"].get(fixture_id),
                focus["current"]["full-a"]["statuses"].get(fixture_id),
                smoke_entry.get("semantic_compatible"),
                smoke_entry.get("calibration_compatible"),
                full_entry.get("semantic_compatible"),
                full_entry.get("calibration_compatible"),
            ]
        )
    lines.extend(
        _markdown_table(
            ["Fixture", "Smoke status", "Full status", "Semantic vs history (smoke)",
             "Calibration vs history (smoke)", "Semantic vs history (full)",
             "Calibration vs history (full)"],
            rows,
        )
    )
    add("")
    add("Semantic fields are booleans/invariants; calibration fields are exact")
    add("observed values (counts, MAE, time bases) that depend on the tool build.")
    add("Complete field-by-field evidence is in `revalidation-report.json`.")
    add("")

    add("## 8. Lossy proxy MAE calibration")
    add("")
    rows = []
    for label, entry in mae["runs"].items():
        rows.append(
            [
                label,
                entry["count"],
                entry["max"],
                entry["mean"],
                entry["validator_pass"],
                entry["exp001_pass"],
                entry["margin_to_exp001"],
            ]
        )
    lines.extend(
        _markdown_table(
            ["Run", "Frames", "Max MAE", "Mean MAE", f"<= {VALIDATOR_MAE_THRESHOLD}",
             f"<= {EXP001_MAE_THRESHOLD}", "Margin to EXP-001"],
            rows,
        )
    )
    add("")
    add(f"- Existing validator threshold ({VALIDATOR_MAE_THRESHOLD}): "
        f"{'PASS' if mae['validator_passed'] else 'FAIL'}.")
    add(f"- EXP-001 threshold ({EXP001_MAE_THRESHOLD}): "
        f"{'PASS' if mae['exp001_passed'] else 'FAIL'} "
        f"(reported, not used to change the accepted threshold).")
    add("")

    add("## 9. F04 preservation and L01-L06")
    add("")
    for fixture_id, meaning in F04_EXCLUSIONS.items():
        statuses = {label: result["f04"][label].get(fixture_id, {}).get("status")
                    for label in runs}
        add(f"- `{fixture_id}`: {meaning}; statuses: {statuses}.")
    add("")
    add(f"- Preserved open limitations: {', '.join(OPEN_LIMITATIONS)}. Their status is")
    add("  unchanged; this gate does not close or reword them "
        "(`docs/research/open-limitations.md`).")
    add("")

    add("## 10. Resource measurements")
    add("")
    rows = []
    for label, run in runs.items():
        for phase in ("generate", "validate"):
            measurement = run.get(phase) or {}
            rows.append(
                [
                    label,
                    phase,
                    measurement.get("returncode"),
                    measurement.get("timed_out"),
                    measurement.get("wall_seconds"),
                    measurement.get("user_cpu_seconds"),
                    measurement.get("system_cpu_seconds"),
                    measurement.get("max_rss_mib"),
                ]
            )
    lines.extend(
        _markdown_table(
            ["Run", "Phase", "Exit", "Timed out", "Wall s", "User CPU s",
             "System CPU s", "Max RSS MiB"],
            rows,
        )
    )
    add("")
    add(f"- Peak RSS gate ({MAX_RSS_MIB} MiB): "
        f"{'PASS' if result['resources_passed'] else 'FAIL'}.")
    add("- Measurements come from GNU time when available; otherwise wall time only.")
    add("")

    add("## 11. Tool versions")
    add("")
    add(f"- Python: {env['python']}; libraries: {env['libraries']}.")
    add(f"- FFmpeg: {env['tools'].get('ffmpeg')}; FFprobe: {env['tools'].get('ffprobe')}.")
    add(f"- OS: {env['os']['system']} {env['os']['release']} ({env['os']['machine']}).")
    add("")

    add("## 12. Classification summary and limitations")
    add("")
    add(f"- **Semantic validation:** "
        f"{'PASS' if all(run['semantic']['passed'] for run in runs.values()) else 'FAIL'} "
        "for all four runs.")
    add(f"- **Current reproducibility:** "
        f"{'PASS' if all(result['reproducibility'][p]['identical'] for p in PROFILES) else 'FAIL'} "
        "within each profile.")
    add(f"- **Historical byte compatibility:** smoke "
        f"{'PASS' if smoke['comparison']['byte_compatible'] else 'FAIL'}, full "
        f"{'PASS' if full['comparison']['byte_compatible'] else 'FAIL'}.")
    smoke_cal = focus["comparisons"]["smoke"]["historical_calibration_compatibility"]
    full_cal = focus["comparisons"]["full"]["historical_calibration_compatibility"]
    smoke_sem = focus["comparisons"]["smoke"]["historical_semantic_compatibility"]
    full_sem = focus["comparisons"]["full"]["historical_semantic_compatibility"]
    add(f"- **Historical calibration compatibility:** smoke "
        f"{'PASS' if smoke_cal else 'FAIL'}, full {'PASS' if full_cal else 'FAIL'} "
        "(exact observed counts/MAE/time bases).")
    add(f"- **Historical semantic compatibility:** smoke "
        f"{'PASS' if smoke_sem else 'FAIL'}, full {'PASS' if full_sem else 'FAIL'}.")
    add("- **Environment differences:** declared tool versions "
        f"{'match' if smoke['tool_versions_equal'] else 'differ'} between the historical "
        "smoke evidence and this run; byte differences are attributed to the "
        "environment only as a suspicion, not as proven causation.")
    add("- Limitations: PyAV bundles its own FFmpeg build, which is not part of the "
        "recorded `tool_versions`; encoder and container versions can change byte "
        "output without changing semantics.")
    add("- No fixture, Ground Truth, historical manifest or accepted experiment "
        "threshold was modified by this gate.")
    add("")

    add("## 13. Artifacts and JUnit")
    add("")
    add(f"- JUnit checks: {len(result['checks'])}; failures: "
        f"{sum(1 for check in result['checks'] if not check['passed'])}.")
    for check in result["checks"]:
        add(f"  - `{check['name']}`: {'PASS' if check['passed'] else 'FAIL'}")
    add("- Uploaded artifact files: `revalidation-report.md`, `revalidation-report.json`,")
    add("  `sha256-maps.json`, `fixture-results.json`, `resource-measurements.json`,")
    add("  `tool-versions.json`, `junit.xml`. No media or private environment data.")
    add("")

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def build_checks(result: dict[str, Any]) -> list[dict[str, Any]]:
    checks: list[dict[str, Any]] = []
    for label, run in result["runs"].items():
        failed = [name for name, ok in run["semantic"]["checks"].items() if not ok]
        checks.append(
            {
                "name": f"{label} semantic validation (43 fixtures, 22 families, 42/1/0)",
                "passed": run["semantic"]["passed"],
                "message": "semantic acceptance failed",
                "details": {
                    "failed_checks": failed,
                    "status_counts": run["semantic"]["status_counts"],
                },
            }
        )
    for profile in PROFILES:
        comparison = result["reproducibility"][profile]
        checks.append(
            {
                "name": f"{profile} within-profile reproducibility (A/B SHA256 maps)",
                "passed": comparison["identical"],
                "message": "run A and run B differ",
                "details": {
                    "content_sha256_run_a": comparison["content_sha256_run_a"],
                    "content_sha256_run_b": comparison["content_sha256_run_b"],
                    "difference_count": len(comparison["differences"]),
                },
            }
        )
    for name, entry in result["focus"]["checks"].items():
        checks.append(
            {
                "name": f"{name} evidence invariants",
                "passed": entry["passed"],
                "message": "evidence invariant failed",
                "details": entry["details"],
            }
        )
    checks.append(
        {
            "name": "F04 fixture statuses preserved",
            "passed": result["f04_preserved"],
            "message": "F04 fixture status changed",
            "details": result["f04"],
        }
    )
    checks.append(
        {
            "name": "lossy proxy MAE within validator threshold 40.0",
            "passed": result["mae"]["validator_passed"],
            "message": "lossy MAE exceeds the existing validator threshold",
            "details": {
                label: entry["max"] for label, entry in result["mae"]["runs"].items()
            },
        }
    )
    checks.append(
        {
            "name": "resource bounds (peak RSS, timeouts, disk preflight)",
            "passed": result["resources_passed"],
            "message": "resource bound violated",
            "details": {
                label: {
                    "peak_rss_mib": run.get("peak_rss_mib"),
                    "timed_out": bool(
                        (run.get("generate") or {}).get("timed_out")
                        or (run.get("validate") or {}).get("timed_out")
                    ),
                    "error": run.get("error"),
                }
                for label, run in result["runs"].items()
            },
        }
    )
    return checks


def assemble_result(
    runs: dict[str, dict[str, Any]], environment: dict[str, Any], timeout_s: int
) -> dict[str, Any]:
    """Aggregate four completed runs into the gated result (no media access)."""
    reproducibility = {
        profile: compare_run_maps(runs[f"{profile}-a"], runs[f"{profile}-b"])
        for profile in PROFILES
    }
    historical = historical_comparisons(runs, environment)

    historical_smoke_fixtures = _historical_fixtures(HISTORICAL_SMOKE_MANIFEST)
    historical_full_fixtures = _historical_full_fixtures()
    current_smoke = focus_evidence(runs["smoke-a"].get("fixtures", []))
    current_full = focus_evidence(runs["full-a"].get("fixtures", []))
    focus = {
        "current": {"smoke-a": current_smoke, "full-a": current_full},
        "comparisons": {
            "smoke": focus_comparison(focus_evidence(historical_smoke_fixtures), current_smoke),
            "full": focus_comparison(focus_evidence(historical_full_fixtures), current_full),
        },
    }
    per_run_checks = {
        label: focus_checks(focus_evidence(run.get("fixtures", []))) for label, run in runs.items()
    }
    focus["checks"] = {
        name: {
            "passed": all(checks[name]["passed"] for checks in per_run_checks.values()),
            "details": {
                label: checks[name]["details"] for label, checks in per_run_checks.items()
            },
        }
        for name in ("F02", "F03", "F05", "F07")
    }

    mae_runs = {
        label: mae_summary(
            _observed(_fixture_by_id(run.get("fixtures", [])), "F07_proxy_lossy").get(
                "proxy_mean_absolute_pixel_error"
            )
        )
        for label, run in runs.items()
    }
    mae_max = max(
        (entry["max"] for entry in mae_runs.values() if entry["max"] is not None),
        default=None,
    )
    mae = {
        "runs": mae_runs,
        "validator_passed": all(entry["validator_pass"] for entry in mae_runs.values()),
        "exp001_passed": all(entry["exp001_pass"] for entry in mae_runs.values()),
        "exp001_finding": {
            "status": (
                "PASS" if all(entry["exp001_pass"] for entry in mae_runs.values()) else "FAIL"
            ),
            "max": mae_max,
        },
    }

    f04 = {
        label: {
            fixture_id: {
                "status": (_fixture_by_id(run.get("fixtures", [])).get(fixture_id) or {}).get(
                    "validation_status"
                ),
                "validation_errors": (
                    _fixture_by_id(run.get("fixtures", [])).get(fixture_id) or {}
                ).get("validation_errors", []),
            }
            for fixture_id in F04_FIXTURES
        }
        for label, run in runs.items()
    }
    f04_preserved = all(
        entry["status"] == "VALID" for run in f04.values() for entry in run.values()
    )

    resources_passed = all(
        (run.get("peak_rss_mib") is None or run["peak_rss_mib"] <= MAX_RSS_MIB)
        and not (run.get("generate") or {}).get("timed_out")
        and not (run.get("validate") or {}).get("timed_out")
        and not run.get("error")
        for run in runs.values()
    )

    result: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "task": TASK_ID,
        "dataset_id": DATASET_ID,
        "seed": SEED,
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "command_timeout": timeout_s,
        "environment": environment,
        "runs": runs,
        "reproducibility": reproducibility,
        "historical_comparisons": historical,
        "focus": focus,
        "mae": mae,
        "f04": f04,
        "f04_preserved": f04_preserved,
        "open_limitations": list(OPEN_LIMITATIONS),
        "resources_passed": resources_passed,
    }
    result["checks"] = build_checks(result)
    result["gates_passed"] = all(check["passed"] for check in result["checks"])
    return result


def run_gate(work_dir: Path, report_dir: Path, timeout_s: int) -> dict[str, Any]:
    started = time.monotonic()
    work_dir = work_dir.resolve()
    report_dir = report_dir.resolve()
    work_dir.mkdir(parents=True, exist_ok=True)
    report_dir.mkdir(parents=True, exist_ok=True)
    replacements = (
        (str(REPO_ROOT), "<repo-root>"),
        (str(work_dir), "<work-dir>"),
        (str(report_dir), "<report-dir>"),
    )
    environment = environment_info(work_dir)

    runs: dict[str, dict[str, Any]] = {}
    for profile in PROFILES:
        for run_label in RUN_LABELS:
            label = f"{profile}-{run_label}"
            print(f"[revalidation] running {label}", flush=True)
            runs[label] = run_dataset(profile, run_label, work_dir, timeout_s, replacements)
            semantic = runs[label]["semantic"]
            print(
                f"[revalidation] {label}: validate exit "
                f"{(runs[label].get('validate') or {}).get('returncode')}, "
                f"fixtures={semantic['fixture_count']}, families={semantic['family_count']}, "
                f"statuses={semantic['status_counts']}",
                flush=True,
            )

    result = assemble_result(runs, environment, timeout_s)
    duration = time.monotonic() - started
    write_junit(report_dir / "junit.xml", result["checks"], duration)
    write_report(report_dir / "revalidation-report.md", result)
    write_artifacts(report_dir, result, runs, timeout_s)

    if not result["mae"]["exp001_passed"] and result["mae"]["exp001_finding"]["max"] is not None:
        print(
            f"::warning::lossy proxy MAE max "
            f"{result['mae']['exp001_finding']['max']:.6g} exceeds the EXP-001 "
            f"threshold {EXP001_MAE_THRESHOLD} (validator threshold "
            f"{VALIDATOR_MAE_THRESHOLD} still passes)"
        )
    print(
        f"[revalidation] gating verdict: {'PASS' if result['gates_passed'] else 'FAIL'} "
        f"({sum(1 for c in result['checks'] if not c['passed'])} failed checks)",
        flush=True,
    )
    return result


def write_artifacts(
    report_dir: Path, result: dict[str, Any], runs: dict[str, dict[str, Any]], timeout_s: int
) -> None:
    sha_maps = {
        "schema_version": SCHEMA_VERSION,
        "task": TASK_ID,
        "dataset_id": DATASET_ID,
        "seed": SEED,
        "content_sha256_recipe": (
            "sha256 of json.dumps(sorted relative_path -> sha256 map, "
            "sort_keys=True, separators=(',', ':'))"
        ),
        "runs": {
            label: {
                "directory_label": run["directory_label"],
                "file_count": run.get("file_count"),
                "media_count": run.get("media_count"),
                "content_sha256": run.get("content_sha256"),
                "media_sha256": run.get("media_sha256"),
                "files_sha256": run.get("files_sha256"),
            }
            for label, run in runs.items()
        },
        "within_profile_reproducibility": result["reproducibility"],
        "historical_comparisons": result["historical_comparisons"],
    }
    (report_dir / "sha256-maps.json").write_text(
        json.dumps(sha_maps, indent=2, sort_keys=True) + "\n"
    )
    (report_dir / "fixture-results.json").write_text(
        json.dumps(fixture_results_summary(runs), indent=2, sort_keys=True) + "\n"
    )
    (report_dir / "resource-measurements.json").write_text(
        json.dumps(
            {
                "schema_version": SCHEMA_VERSION,
                "task": TASK_ID,
                "max_rss_mib_gate": MAX_RSS_MIB,
                "min_free_disk_bytes": MIN_FREE_DISK_BYTES,
                "command_timeout_seconds": timeout_s,
                "runs": {
                    label: {
                        "generate": _publication_process_result(run.get("generate")),
                        "validate": _publication_process_result(run.get("validate")),
                        "peak_rss_mib": run.get("peak_rss_mib"),
                        "total_bytes": run.get("total_bytes"),
                        "disk_free_bytes_before": run.get("disk_free_bytes_before"),
                        "disk_free_bytes_after": run.get("disk_free_bytes_after"),
                        **(
                            {"run_failure_category": "insufficient_free_disk"}
                            if "error" in run
                            else {}
                        ),
                    }
                    for label, run in runs.items()
                },
            },
            indent=2,
            sort_keys=True,
        )
        + "\n"
    )
    (report_dir / "tool-versions.json").write_text(
        json.dumps(result["environment"], indent=2, sort_keys=True) + "\n"
    )
    result_for_json = dict(result)
    result_for_json["runs"] = {label: _publication_run(run) for label, run in runs.items()}
    (report_dir / "revalidation-report.json").write_text(
        json.dumps(result_for_json, indent=2, sort_keys=True) + "\n"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="dataset_revalidation",
        description="Bounded synthetic-v2 dataset revalidation gate (R1-FINAL-GATE-C).",
    )
    parser.add_argument("--work-dir", required=True, help="scratch directory for generated runs")
    parser.add_argument("--report-dir", required=True, help="sanitized artifact output directory")
    parser.add_argument("--seed", type=int, default=SEED)
    parser.add_argument("--command-timeout", type=int, default=DEFAULT_COMMAND_TIMEOUT_S)
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="check inputs and print the plan without generating media",
    )
    args = parser.parse_args(argv)
    if args.seed != SEED:
        print(f"error: this gate is pinned to seed {SEED}", file=sys.stderr)
        return 2
    if args.command_timeout <= 0:
        print("error: --command-timeout must be positive", file=sys.stderr)
        return 2
    if not (REPO_ROOT / HISTORICAL_SMOKE_MANIFEST).exists():
        print(f"error: missing {HISTORICAL_SMOKE_MANIFEST}", file=sys.stderr)
        return 2
    if not (REPO_ROOT / HISTORICAL_FULL_EVIDENCE).exists():
        print(f"error: missing {HISTORICAL_FULL_EVIDENCE}", file=sys.stderr)
        return 2
    if args.dry_run:
        print(
            json.dumps(
                {
                    "task": TASK_ID,
                    "seed": args.seed,
                    "profiles": list(PROFILES),
                    "runs": [f"{profile}-{label}" for profile in PROFILES for label in RUN_LABELS],
                    "command_timeout_seconds": args.command_timeout,
                    "historical_smoke_manifest": HISTORICAL_SMOKE_MANIFEST.as_posix(),
                    "historical_full_evidence": HISTORICAL_FULL_EVIDENCE.as_posix(),
                },
                indent=2,
                sort_keys=True,
            )
        )
        return 0
    result = run_gate(Path(args.work_dir), Path(args.report_dir), args.command_timeout)
    return 0 if result["gates_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
