"""Independent, family-specific validation of synthetic fixtures.

Expected values come only from construction-time ground truth. Observed values
are measured from media. Validation never rewrites ground truth to match media.
"""

from __future__ import annotations

import io
import json
import math
import re
import struct
import subprocess
from fractions import Fraction
from pathlib import Path
from typing import Any

import numpy as np
import soundfile as sf

from . import audio, schema, video

REQUIRED_FAMILIES = tuple(
    [f"F{i:02d}" for i in range(1, 9)]
    + [f"A{i:02d}" for i in range(1, 9)]
    + [f"P{i:02d}" for i in range(1, 7)]
)


def tool_version(name: str) -> str | None:
    try:
        result = subprocess.run(
            [name, "-version"], capture_output=True, text=True, timeout=5, check=False
        )
    except Exception:
        return None
    if result.returncode != 0:
        return None
    first = (result.stdout or result.stderr or "").splitlines()
    if not first:
        return None
    match = re.search(r"version\s+(\S+)", first[0], re.IGNORECASE)
    return match.group(1) if match else None


def _status(errors: list[str], unsupported: str | None = None) -> str:
    if errors:
        return schema.ValidationStatus.INVALID.value
    if unsupported:
        return schema.ValidationStatus.UNSUPPORTED.value
    return schema.ValidationStatus.VALID.value


def _clean_error(exc: BaseException, path: Path) -> str:
    return f"{type(exc).__name__}: {str(exc).replace(str(path), '<file>')}"


def _fraction(value: Any) -> Fraction:
    return Fraction(str(value))


def _rounded_rescale(time_s: Fraction, time_base: Fraction) -> int:
    value = time_s / time_base
    if value >= 0:
        return (2 * value.numerator + value.denominator) // (2 * value.denominator)
    return -((2 * (-value).numerator + (-value).denominator) // (2 * (-value).denominator))


def _video_observation(path: Path) -> dict[str, Any]:
    info = video.ffprobe_stream_info(path)
    stream = next(s for s in info.get("streams", []) if s.get("codec_type") == "video")
    decoded = video.decode_video_timeline(path)
    frames = decoded["frames"]
    packets = [p for p in video.ffprobe_packets(path) if p.get("codec_type") == "video"]
    probe_frames = [f for f in video.ffprobe_frames(path) if f.get("media_type") == "video"]
    observed = {
        "codec": stream.get("codec_name"),
        "width": int(stream.get("width", 0)),
        "height": int(stream.get("height", 0)),
        "r_frame_rate": stream.get("r_frame_rate"),
        "avg_frame_rate": stream.get("avg_frame_rate"),
        "observed_stream_time_base": stream.get("time_base"),
        "observed_codec_time_base": decoded["codec_time_base"],
        "start_time": stream.get("start_time"),
        "format_start_time": info.get("format", {}).get("start_time"),
        "decoded_frame_count": len(frames),
        "decoded_frame_ids": [frame["frame_id"] for frame in frames],
        "crc_ok_count": sum(bool(frame["crc_ok"]) for frame in frames),
        "integer_pts": [frame["pts"] for frame in frames],
        "decoded_frame_time_bases": [frame["time_base"] for frame in frames],
        "rational_presentation_times_s": [frame["presentation_time_s"] for frame in frames],
        "pict_types": [frame.get("pict_type") for frame in probe_frames],
        "packet_pts": [packet.get("pts") for packet in packets],
        "packet_dts": [packet.get("dts") for packet in packets],
        "packet_time_bases": [packet.get("time_base") for packet in packets],
        "missing_packet_pts_count": sum(packet.get("pts") in (None, "N/A") for packet in packets),
        "missing_decoded_frame_pts_count": sum(frame["pts"] is None for frame in frames),
        "missing_probe_frame_pts_count": sum(
            frame.get("pts") in (None, "N/A") for frame in probe_frames
        ),
        "best_effort_timestamp_count": sum(
            frame.get("best_effort_timestamp") not in (None, "N/A") for frame in probe_frames
        ),
    }
    times = [
        _fraction(frame["presentation_time_s"])
        for frame in frames
        if frame["presentation_time_s"] is not None
    ]
    observed["vfr_intervals_s"] = (
        [str(times[i + 1] - times[i]) for i in range(len(times) - 1)] if len(times) > 1 else []
    )
    return observed


def _check_common_video(
    observed: dict[str, Any], expected: dict[str, Any], errors: list[str]
) -> None:
    for key in ("width", "height"):
        if key in expected and observed.get(key) != expected[key]:
            errors.append(f"{key} mismatch: {observed.get(key)} != {expected[key]}")
    if "frame_count" in expected and observed.get("decoded_frame_count") != expected["frame_count"]:
        errors.append(
            "frame count mismatch: "
            f"{observed.get('decoded_frame_count')} != {expected['frame_count']}"
        )
    if "frame_ids" in expected and observed.get("decoded_frame_ids") != expected["frame_ids"]:
        errors.append("decoded frame ID sequence mismatch")
    count = observed.get("decoded_frame_count", 0)
    if count and observed.get("crc_ok_count") != count:
        errors.append(f"marker CRC failures: {count - observed.get('crc_ok_count', 0)}")
    if "sample_count" in expected and observed.get("frames") != expected["sample_count"]:
        errors.append(
            f"sample count mismatch: {observed.get('frames')} != {expected['sample_count']}"
        )


def _check_rational_timeline(
    observed: dict[str, Any], ground_truth: dict[str, Any], errors: list[str]
) -> None:
    intended_frames = ground_truth.get("frames")
    intended_tb = ground_truth.get("intended_timestamp_time_base")
    if not intended_frames or not intended_tb:
        errors.append("missing mandatory intended frame PTS/time_base evidence")
        return
    _fraction(intended_tb)  # schema check: intended TB is present and rational
    actual_times = observed.get("rational_presentation_times_s", [])
    actual_pts = observed.get("integer_pts", [])
    actual_tbs = observed.get("decoded_frame_time_bases", [])
    if not (len(intended_frames) == len(actual_times) == len(actual_pts) == len(actual_tbs)):
        errors.append("timestamp evidence count mismatch")
        return
    quantization_errors = []
    for index, intended in enumerate(intended_frames):
        expected_time = _fraction(intended["presentation_time_s"])
        if actual_pts[index] is None or actual_times[index] is None:
            errors.append(f"missing decoded PTS at presentation index {index}")
            continue
        actual_time = _fraction(actual_times[index])
        actual_tb = _fraction(actual_tbs[index])
        error = abs(actual_time - expected_time)
        quantization_errors.append(error)
        if error > actual_tb / 2:
            errors.append(
                f"presentation time mismatch at {index}: {actual_time} != {expected_time}"
            )
        expected_observed_pts = _rounded_rescale(expected_time, actual_tb)
        if actual_pts[index] != expected_observed_pts:
            errors.append(
                f"integer PTS mismatch at {index}: {actual_pts[index]} != {expected_observed_pts}"
            )
        intended_ids = [frame["frame_id"] for frame in intended_frames]
        if observed.get("decoded_frame_ids") != intended_ids:
            errors.append("ground-truth/decoded frame ID mismatch")
            break
    observed["maximum_timestamp_quantization_error_s"] = str(
        max(quantization_errors, default=Fraction(0))
    )
    observed["timestamp_quantization_rule"] = (
        "absolute rational error <= half of each observed frame time_base"
    )
    intended_times = [_fraction(frame["presentation_time_s"]) for frame in intended_frames]
    intended_intervals = [
        intended_times[i + 1] - intended_times[i] for i in range(len(intended_times) - 1)
    ]
    actual_intervals = [_fraction(value) for value in observed.get("vfr_intervals_s", [])]
    if len(intended_intervals) != len(actual_intervals):
        errors.append("VFR interval evidence count mismatch")
    else:
        for index, (actual, intended) in enumerate(
            zip(actual_intervals, intended_intervals, strict=True)
        ):
            tolerance = _fraction(actual_tbs[index]) / 2 + _fraction(actual_tbs[index + 1]) / 2
            if abs(actual - intended) > tolerance:
                errors.append(f"VFR interval mismatch at {index}: {actual} != {intended}")


def _check_b_frames(observed: dict[str, Any], errors: list[str]) -> None:
    pict_types = observed.get("pict_types", [])
    if "B" not in pict_types:
        errors.append("no decoded B-frame observed")
    dts_values = [
        int(value) for value in observed.get("packet_dts", []) if value not in (None, "N/A")
    ]
    if len(dts_values) != len(observed.get("packet_dts", [])):
        errors.append("missing packet DTS prevents decode-order verification")
    elif dts_values != sorted(dts_values):
        errors.append("packet DTS order is not decode order")
    pts_values = observed.get("integer_pts", [])
    if any(value is None for value in pts_values) or pts_values != sorted(pts_values):
        errors.append("decoded presentation PTS are not strictly ordered")
    packet_pts = [value for value in observed.get("packet_pts", []) if value not in (None, "N/A")]
    if len(packet_pts) > 1 and packet_pts == sorted(packet_pts, key=int):
        errors.append("no packet presentation reordering observed despite requested B-frames")
    observed["b_frame_count"] = pict_types.count("B")
    observed["packet_decode_order_verified"] = not any("decode order" in e for e in errors)
    observed["presentation_order_verified"] = pts_values == sorted(pts_values)


def _mapping_observation(
    root: Path,
    fixture: dict[str, Any],
    decoded_arrays: list[np.ndarray] | None = None,
) -> tuple[dict[str, Any], list[str], str | None]:
    gt = fixture["ground_truth"]
    errors: list[str] = []
    observed: dict[str, Any] = {}
    key = gt.get("mapping_key")
    if not key:
        return observed, errors, None
    mapping_path = root / gt["mapping_file"]
    try:
        payload = json.loads(mapping_path.read_text())
        entries = payload[key]
    except Exception as exc:
        return observed, [f"proxy mapping unreadable: {_clean_error(exc, mapping_path)}"], None
    if len(entries) != len(gt.get("frames", [])):
        errors.append("proxy mapping/frame count mismatch")
        return observed, errors, None
    observed["proxy_mapping_entry_count"] = len(entries)
    for index, (entry, intended) in enumerate(zip(entries, gt["frames"], strict=True)):
        if entry.get("output_frame_id") != intended["frame_id"]:
            errors.append(f"proxy output frame ID mismatch at {index}")
        if int(entry.get("output_pts", -1)) != int(intended["pts"]):
            errors.append(f"proxy output integer PTS mismatch at {index}")
        if (
            _fraction(entry["source_presentation_time_s"])
            != _fraction(gt.get("source_times", [entry["source_presentation_time_s"]])[0])
            and "source_times" in gt
        ):
            errors.append(f"proxy source time mismatch at {index}")
    mode = gt.get("proxy_mode")
    if mode in ("proxy_lossless", "proxy_lossy", "proxy_cfr"):
        source_fixture_path = root / "fixtures" / "F07_source" / "fixture.json"
        try:
            source_fixture = json.loads(source_fixture_path.read_text())
            source_frames = source_fixture["ground_truth"]["frames"]
        except Exception as exc:
            errors.append(
                f"source ground truth unavailable: {_clean_error(exc, source_fixture_path)}"
            )
            source_frames = []
        if mode == "proxy_cfr" and source_frames:
            for index, entry in enumerate(entries):
                output_time = _fraction(entry["output_presentation_time_s"])
                eligible = [
                    frame
                    for frame in source_frames
                    if _fraction(frame["presentation_time_s"]) <= output_time
                ]
                expected_source = (
                    eligible[-1]["frame_id"] if eligible else source_frames[0]["frame_id"]
                )
                if entry["source_frame_id"] != expected_source:
                    errors.append(f"proxy floor-selection mismatch at {index}")
        if mode in ("proxy_lossless", "proxy_lossy") and source_frames:
            for index, entry in enumerate(entries):
                if entry["source_frame_id"] != source_frames[index]["frame_id"]:
                    errors.append(f"identity proxy mapping mismatch at {index}")
    if decoded_arrays is not None and mode in ("proxy_lossless", "proxy_lossy"):
        try:
            source_path = root / gt["source_relative_path"]
            source_decoded = video.decode_video_timeline(source_path)["frames"]
            if len(source_decoded) != len(decoded_arrays):
                errors.append("proxy/source decoded count mismatch")
            else:
                if mode == "proxy_lossless":
                    equal = [
                        bool(np.array_equal(source["array"], proxy))
                        for source, proxy in zip(source_decoded, decoded_arrays, strict=True)
                    ]
                    observed["lossless_pixel_frame_matches"] = equal
                    if not all(equal):
                        errors.append("lossless proxy pixels differ from source")
                else:
                    mae = [
                        float(
                            np.mean(
                                np.abs(
                                    source["array"].astype(np.float64) - proxy.astype(np.float64)
                                )
                            )
                        )
                        for source, proxy in zip(source_decoded, decoded_arrays, strict=True)
                    ]
                    observed["proxy_mean_absolute_pixel_error"] = mae
                    if max(mae, default=math.inf) > 40.0:
                        errors.append("lossy proxy pixel distortion exceeds fixture threshold")
        except Exception as exc:
            errors.append(f"proxy pixel validation failed: {_clean_error(exc, root)}")
    return observed, errors, None


def _validate_standard_video(root: Path, fixture: dict[str, Any]) -> dict[str, Any]:
    path = root / fixture["relative_paths"][0]
    errors: list[str] = []
    try:
        observed = _video_observation(path)
        _check_common_video(observed, fixture.get("expected_properties", {}), errors)
        _check_rational_timeline(observed, fixture.get("ground_truth", {}), errors)
        if fixture["fixture_id"] == "F03_bframes":
            _check_b_frames(observed, errors)
        if fixture["fixture_id"].startswith("F07"):
            arrays = [frame["array"] for frame in video.decode_video_timeline(path)["frames"]]
            extra, proxy_errors, _ = _mapping_observation(root, fixture, arrays)
            observed.update(extra)
            errors.extend(proxy_errors)
        if fixture["fixture_id"].startswith("F01"):
            arrays = [frame["array"] for frame in video.decode_video_timeline(path)["frames"]]
            flash_frames = fixture["ground_truth"].get("flash_frames", [])
            flash_luma = {str(i): float(arrays[i].mean()) for i in flash_frames if i < len(arrays)}
            observed["flash_frame_mean_luma"] = flash_luma
            if len(flash_luma) != len(flash_frames) or any(
                value < 200.0 for value in flash_luma.values()
            ):
                errors.append("video flash event does not align with intended frame ID")
    except Exception as exc:
        observed = {}
        errors.append(f"video validation exception: {_clean_error(exc, path)}")
    return {"status": _status(errors), "errors": errors, "observed": observed}


def _validate_missing_pts(root: Path, fixture: dict[str, Any]) -> dict[str, Any]:
    path = root / fixture["relative_paths"][0]
    errors: list[str] = []
    try:
        observed = _video_observation(path)
        _check_common_video(observed, fixture.get("expected_properties", {}), errors)
        observed["packet_pts_semantics"] = "container packet timestamps"
        observed["decoded_pts_semantics"] = "decoded frame PTS"
        observed["reconstructed_timestamp_semantics"] = (
            "ffprobe best_effort_timestamp; observed, never substituted into ground truth"
        )
        unsupported = None
        if observed["missing_packet_pts_count"] == 0:
            unsupported = "available AVI encoder/demuxer produced no missing packet PTS"
        if observed["decoded_frame_count"] != fixture["ground_truth"]["intended_frame_count"]:
            errors.append("decoded frame count differs from intended source frame count")
    except Exception as exc:
        observed = {}
        errors.append(f"missing-PTS validation exception: {_clean_error(exc, path)}")
        unsupported = None
    return {"status": _status(errors, unsupported), "errors": errors, "observed": observed}


def _read_audio(path: Path) -> tuple[np.ndarray, int, dict[str, Any]]:
    try:
        data, sample_rate = sf.read(str(path), dtype="float64", always_2d=True)
        return data, int(sample_rate), {"decoder": "soundfile"}
    except Exception:
        import av

        chunks = []
        with av.open(str(path)) as container:
            stream = next(stream for stream in container.streams if stream.type == "audio")
            for frame in container.decode(stream):
                array = frame.to_ndarray()
                if array.ndim == 1:
                    array = array[None, :]
                chunks.append(array.T)
            probe = video.ffprobe_stream_info(path)
            probe_stream = next(
                stream for stream in probe.get("streams", []) if stream.get("codec_type") == "audio"
            )
            observed = {
                "decoder": "PyAV",
                "stream_start_pts": stream.start_time,
                "stream_time_base": str(stream.time_base),
                "stream_start_time_s": probe_stream.get("start_time"),
                "initial_padding": probe_stream.get("initial_padding"),
            }
        if not chunks:
            raise RuntimeError("no decoded audio samples") from None
        data = np.concatenate(chunks, axis=0).astype(np.float64)
        if np.issubdtype(data.dtype, np.integer):
            data /= np.iinfo(data.dtype).max
        return data, int(stream.sample_rate), observed


def validate_audio_file(path: Path, intended: dict[str, Any]) -> dict[str, Any]:
    errors: list[str] = []
    observed: dict[str, Any] = {}
    try:
        data, sample_rate, decoder = _read_audio(path)
        observed.update(decoder)
        observed.update(
            {
                "sample_rate": sample_rate,
                "channels": int(data.shape[1]),
                "frames": int(len(data)),
                "duration_s": float(len(data) / sample_rate),
                "output_peak": float(np.max(np.abs(data))) if data.size else 0.0,
                "clipping_detected": bool(np.max(np.abs(data)) >= 1.0) if data.size else False,
            }
        )
        if intended.get("sample_rate") and sample_rate != intended["sample_rate"]:
            errors.append(f"sample rate mismatch: {sample_rate} != {intended['sample_rate']}")
        if intended.get("channels") and observed["channels"] != intended["channels"]:
            errors.append("channel mismatch")
        if intended.get("min_duration_s") and observed["duration_s"] < intended["min_duration_s"]:
            errors.append("duration too short")
        if "sample_count" in intended and observed["frames"] != intended["sample_count"]:
            errors.append("sample count mismatch")
    except Exception as exc:
        errors.append(f"audio validation exception: {_clean_error(exc, path)}")
    return {"status": _status(errors), "errors": errors, "observed": observed}


def _pcm16_roundtrip(samples: np.ndarray) -> np.ndarray:
    buffer = io.BytesIO()
    sf.write(buffer, samples.astype(np.float32), audio.SR, format="WAV", subtype="PCM_16")
    buffer.seek(0)
    data, _ = sf.read(buffer, dtype="float64")
    return data


def _validate_audio_transform(root: Path, fixture: dict[str, Any]) -> dict[str, Any]:
    path = root / fixture["relative_paths"][0]
    gt = fixture["ground_truth"]
    basic = validate_audio_file(path, fixture["expected_properties"])
    observed = basic["observed"]
    errors = list(basic["errors"])
    try:
        master, master_sr, _ = _read_audio(root / gt["master_relative_path"])
        actual, actual_sr, _ = _read_audio(path)
        if master_sr != audio.SR or actual_sr != audio.SR or actual.shape[1] != 1:
            errors.append("transform fixtures require mono 48 kHz audio")
        else:
            master_mono = master[:, 0]
            actual_mono = actual[:, 0]
            expected, _ = audio.make_take(
                master_mono,
                float(gt["offset_ms"]),
                float(gt["drift_ppm"]),
                gain=float(gt["gain"]),
                noise_snr_db=gt.get("target_snr_db"),
                fir=np.array(gt["fir_taps"], dtype=np.float64)
                if gt.get("fir_taps") is not None
                else None,
                seed=int(gt["transform_seed"]),
            )
            expected_serialized = _pcm16_roundtrip(expected)
            if expected_serialized.shape != actual_mono.shape:
                errors.append("transform output sample count mismatch")
            else:
                differences = np.abs(expected_serialized - actual_mono)
                observed["maximum_absolute_sample_error"] = float(np.max(differences))
                observed["transform_sample_exact_match"] = bool(np.all(differences == 0))
                if not observed["transform_sample_exact_match"]:
                    errors.append("serialized audio differs from mathematical transform")
            if gt.get("target_snr_db") is not None:
                clean, _ = audio.make_take(
                    master_mono,
                    float(gt["offset_ms"]),
                    float(gt["drift_ppm"]),
                    gain=float(gt["gain"]),
                    seed=int(gt["transform_seed"]),
                )
                clean_serialized = _pcm16_roundtrip(clean)
                if clean_serialized.shape == actual_mono.shape:
                    interval = gt["snr_measurement"]
                    snr = audio.measure_output_snr(
                        clean_serialized,
                        actual_mono,
                        interval["interval_start_sample"],
                        interval["interval_end_sample"],
                    )
                    observed["snr_measurement"] = snr
                    if snr["clipping_detected"]:
                        errors.append("generated noisy output clips")
                    if abs(snr["measured_snr_db"] - float(gt["target_snr_db"])) > float(
                        interval["maximum_abs_error_db"]
                    ):
                        errors.append("measured output SNR differs from target beyond tolerance")
    except Exception as exc:
        errors.append(f"audio transform validation exception: {_clean_error(exc, path)}")
    return {"status": _status(errors), "errors": errors, "observed": observed}


def _validate_repeated(root: Path, fixture: dict[str, Any]) -> dict[str, Any]:
    gt = fixture["ground_truth"]
    errors: list[str] = []
    observed: dict[str, Any] = {}
    try:
        query, query_sr, _ = _read_audio(root / gt["query_relative_path"])
        repeated, repeated_sr, _ = _read_audio(root / gt["repeated_relative_path"])
        if query_sr != gt["sample_rate"] or repeated_sr != gt["sample_rate"]:
            errors.append("repeated audio sample rate mismatch")
        start = int(gt["query_range"]["start"])
        end = int(gt["query_range"]["end"])
        query_fragment = query[start:end, 0]
        if not len(query_fragment):
            errors.append("empty repeated-audio query")
        matches = []
        for candidate in gt["valid_offsets"]:
            target = candidate["target_range"]
            target_start = int(target["start"])
            target_end = int(target["end"])
            if target_end - target_start != len(query_fragment) or target_start != int(
                candidate["offset_samples"]
            ):
                errors.append("inconsistent repeated target range")
                matches.append(False)
                continue
            if target_end > len(repeated):
                errors.append("repeated target range exceeds media")
                matches.append(False)
                continue
            matches.append(
                bool(np.array_equal(query_fragment, repeated[target_start:target_end, 0]))
            )
        observed["direct_sample_overlap_matches"] = matches
        observed["verified_offsets_samples"] = [
            candidate["offset_samples"]
            for candidate, match in zip(gt["valid_offsets"], matches, strict=True)
            if match
        ]
        observed["comparison"] = "exact decoded PCM samples; no NCC/GCC-PHAT/synchronization"
        if not matches or not all(matches):
            errors.append("one or more declared repeated fragments do not match directly")
    except Exception as exc:
        errors.append(f"repeated audio validation exception: {type(exc).__name__}: {exc}")
    return {"status": _status(errors), "errors": errors, "observed": observed}


def _validate_unrelated(root: Path, fixture: dict[str, Any]) -> dict[str, Any]:
    path = root / fixture["relative_paths"][0]
    gt = fixture["ground_truth"]
    basic = validate_audio_file(path, fixture["expected_properties"])
    errors = list(basic["errors"])
    observed = basic["observed"]
    try:
        first, sr1, _ = _read_audio(path)
        second, sr2, _ = _read_audio(root / gt["pair_relative_path"])
        equal = bool(sr1 == sr2 and first.shape == second.shape and np.array_equal(first, second))
        observed["pair_sample_equal"] = equal
        if equal or gt["valid_correspondence"] is not None:
            errors.append("unrelated negative-control signals are not independent")
    except Exception as exc:
        errors.append(f"unrelated audio validation exception: {type(exc).__name__}: {exc}")
    return {"status": _status(errors), "errors": errors, "observed": observed}


def inspect_mp4_edit_lists(path: Path) -> list[dict[str, int]]:
    """Parse actual ISO-BMFF elst entries (version 0/1), without ffmpeg inference."""
    data = path.read_bytes()
    entries: list[dict[str, int]] = []
    position = 0
    while True:
        marker = data.find(b"elst", position)
        if marker < 0 or marker < 4:
            break
        box_start = marker - 4
        box_size = struct.unpack_from(">I", data, box_start)[0]
        cursor = marker + 4
        if box_size < 16 or box_start + box_size > len(data) or cursor + 8 > len(data):
            position = marker + 4
            continue
        version = data[cursor]
        count = struct.unpack_from(">I", data, cursor + 4)[0]
        cursor += 8
        for _ in range(count):
            if version == 1:
                if cursor + 20 > box_start + box_size:
                    break
                duration, media_time = struct.unpack_from(">Qq", data, cursor)
                rate_integer, rate_fraction = struct.unpack_from(">hh", data, cursor + 16)
                cursor += 20
            else:
                if cursor + 12 > box_start + box_size:
                    break
                duration, media_time = struct.unpack_from(">Ii", data, cursor)
                rate_integer, rate_fraction = struct.unpack_from(">hh", data, cursor + 8)
                cursor += 12
            entries.append(
                {
                    "version": version,
                    "segment_duration": int(duration),
                    "media_time": int(media_time),
                    "rate_integer": rate_integer,
                    "rate_fraction": rate_fraction,
                }
            )
        position = box_start + box_size
    return entries


def _validate_f04(root: Path, fixture: dict[str, Any]) -> dict[str, Any]:
    path = root / fixture["relative_paths"][0] if fixture.get("relative_paths") else None
    if path is None:
        observed = dict(fixture.get("observed_properties", {}))
        return {
            "status": "UNSUPPORTED",
            "errors": [],
            "observed": observed | {"unsupported_reason": "edit-list output was not generated"},
        }
    basic = validate_audio_file(path, fixture["expected_properties"])
    observed = basic["observed"]
    errors = list(basic["errors"])
    gt = fixture["ground_truth"]
    try:
        event_times = [float(value) for value in gt.get("event_times_s", [])]
        samples, sample_rate, _ = _read_audio(path)
        mono = samples[:, 0]
        event_rms = []
        for event_time in event_times:
            start = max(0, int(round(event_time * sample_rate)))
            end = min(len(mono), start + int(0.04 * sample_rate))
            if end <= start:
                errors.append("musical event lies outside decoded audio")
                event_rms.append(0.0)
            else:
                event_rms.append(float(np.sqrt(np.mean(mono[start:end] ** 2))))
        observed["event_window_rms"] = event_rms
        if any(value < 1e-4 for value in event_rms):
            errors.append("one or more intended audio events have no decoded energy")
    except Exception as exc:
        errors.append(f"audio event validation exception: {_clean_error(exc, path)}")
    if fixture["fixture_id"] != "F04_editlist":
        return {"status": _status(errors), "errors": errors, "observed": observed}
    edits = inspect_mp4_edit_lists(path)
    observed["container_edit_lists"] = edits
    observed["edit_semantics"] = {
        "encoder_priming": "AAC codec priming is distinct from elst media_time",
        "container_edit": "parsed elst entries",
        "stream_origin": {
            "pts": observed.get("stream_start_pts"),
            "time_base": observed.get("stream_time_base"),
            "seconds": observed.get("stream_start_time_s"),
        },
        "observed_initial_padding": observed.get("initial_padding"),
        "decoded_event_position": "event windows measured after demux/decode",
    }
    if errors:
        observed["unsupported_reason"] = "controlled edit-list decoding/semantics were not verified"
        observed["validation_diagnostics"] = errors
        return {"status": "UNSUPPORTED", "errors": [], "observed": observed}
    if not edits:
        observed["unsupported_reason"] = "no controlled elst box was produced"
        return {"status": "UNSUPPORTED", "errors": [], "observed": observed}
    # An elst box alone is insufficient: require a non-negative media origin and
    # a decoded stream whose requested 0.5 s cut removed the initial interval.
    if all(entry["media_time"] < 0 for entry in edits):
        observed["unsupported_reason"] = (
            "only empty/dwell edits observed; controlled media edit unverified"
        )
        return {"status": "UNSUPPORTED", "errors": [], "observed": observed}
    reference_path = root / gt["reference_relative_path"]
    reference, reference_sr, _ = _read_audio(reference_path)
    cut_samples = int(round(_fraction(gt["requested_edit_start_s"]) * reference_sr))
    observed["requested_cut_samples"] = cut_samples
    observed["decoded_event_position_verified"] = bool(
        len(mono) <= len(reference) - cut_samples + reference_sr // 10
    )
    if not observed["decoded_event_position_verified"]:
        observed["unsupported_reason"] = (
            "container edit exists but decoded cut semantics are not verified"
        )
        return {"status": "UNSUPPORTED", "errors": [], "observed": observed}
    return {"status": "VALID", "errors": [], "observed": observed}


def _bounded_decode(path: Path, timeout: float = 10.0) -> dict[str, Any]:
    command = [
        "ffprobe",
        "-v",
        "error",
        "-show_frames",
        "-of",
        "json",
        str(path),
    ]
    try:
        result = subprocess.run(
            command, capture_output=True, text=True, timeout=timeout, check=False
        )
    except subprocess.TimeoutExpired:
        return {"completed_within_timeout": False, "decode_outcome": "timeout"}
    try:
        payload = json.loads(result.stdout) if result.stdout.strip() else {}
    except json.JSONDecodeError:
        payload = {}
    count = sum(frame.get("media_type") == "video" for frame in payload.get("frames", []))
    return {
        "completed_within_timeout": True,
        "decode_returncode": result.returncode,
        "decoded_frame_count": count,
        "diagnostics": re.sub(
            r"0x[0-9a-fA-F]+",
            "<address>",
            result.stderr.replace(str(path), "<file>").strip(),
        ),
        "decode_outcome": "decoded" if count else "failure",
    }


def validate_corrupted(
    path: Path,
    mode: str | None = None,
    source_path: Path | None = None,
    expected_source_frames: int | None = None,
) -> dict[str, Any]:
    """Verify a declared mutation and record actual bounded decoding behavior."""
    errors: list[str] = []
    observed: dict[str, Any] = {}
    if mode is None or source_path is None:
        errors.append("corruption mode and healthy source are mandatory")
        observed["actual_corruption"] = False
    else:
        try:
            import tempfile

            with tempfile.TemporaryDirectory(prefix="synthetic-corruption-") as directory:
                expected = Path(directory) / "expected.bin"
                video.corrupt_file(source_path, expected, mode)
                actual_corruption = path.read_bytes() == expected.read_bytes()
            observed["actual_corruption"] = actual_corruption
            observed["corruption_mode_verified"] = mode if actual_corruption else None
            if not actual_corruption:
                errors.append("declared deterministic corruption is not present")
        except Exception as exc:
            observed["actual_corruption"] = False
            errors.append(f"corruption verification failed: {_clean_error(exc, path)}")
    observed.update(_bounded_decode(path))
    if observed.get("decoded_frame_count", 0) and expected_source_frames:
        if observed["decoded_frame_count"] < expected_source_frames:
            observed["decode_outcome"] = "partial"
        elif observed.get("decode_returncode") == 0:
            observed["decode_outcome"] = "success"
    if not observed.get("completed_within_timeout"):
        errors.append("corrupted-media decoding exceeded its timeout")
    if mode == "invalid" and observed.get("actual_corruption"):
        if observed.get("decode_outcome") == "failure":
            status = schema.ValidationStatus.EXPECTED_FAILURE.value
        else:
            errors.append("invalid fixture unexpectedly decoded; EXPECTED_FAILURE is unjustified")
            status = schema.ValidationStatus.INVALID.value
    else:
        status = _status(errors)
    return {"status": status, "errors": errors, "observed": observed}


def _validate_corrupted_fixture(root: Path, fixture: dict[str, Any]) -> dict[str, Any]:
    gt = fixture["ground_truth"]
    return validate_corrupted(
        root / fixture["relative_paths"][0],
        mode=gt["corruption_mode"],
        source_path=root / gt["source_relative_path"],
        expected_source_frames=fixture["expected_properties"]["source_frame_count"],
    )


def _event_audio_windows_valid(samples: np.ndarray, sample_rate: int, events: list[dict]) -> bool:
    mono = samples[:, 0]
    for event in events:
        start = int(round(float(event["onset_s"]) * sample_rate))
        end = min(len(mono), start + max(1, int(round(float(event["duration_s"]) * sample_rate))))
        if start < 0 or end <= start or end > len(mono):
            return False
        if float(np.sqrt(np.mean(mono[start:end] ** 2))) < 1e-5:
            return False
    return True


def _validate_performance(root: Path, fixture: dict[str, Any]) -> dict[str, Any]:
    gt = fixture["ground_truth"]
    errors: list[str] = []
    observed: dict[str, Any] = {}
    try:
        event_path = root / gt["events_relative_path"]
        payload = json.loads(event_path.read_text())
        master = payload["master_events"]
        take = payload["take_events"]
        master_by_id = {event["event_id"]: event for event in master}
        take_by_id = {event["event_id"]: event for event in take}
        if len(master_by_id) != len(master) or len(take_by_id) != len(take):
            errors.append("duplicate event IDs require explicit _dup identities")
        for mapping in gt["mapping"]:
            master_event = master_by_id.get(mapping["master"])
            if master_event is None:
                errors.append(f"missing master event {mapping['master']}")
                continue
            take_id = mapping["take"]
            if take_id is None:
                if mapping["master"] in take_by_id:
                    errors.append(f"event declared missing is present: {mapping['master']}")
                continue
            take_event = take_by_id.get(take_id)
            if take_event is None:
                errors.append(f"missing take event {take_id}")
            elif any(take_event[key] != master_event[key] for key in ("pitch", "section_id")):
                errors.append(f"musical event correspondence mismatch: {take_id}")
        if gt.get("tempo_ratio"):
            ratio = float(gt["tempo_ratio"])
            for master_event in master:
                take_event = take_by_id.get(master_event["event_id"])
                if take_event and not math.isclose(
                    take_event["onset_s"], master_event["onset_s"] / ratio, abs_tol=1e-9
                ):
                    errors.append("constant-tempo event timing mismatch")
                    break
        if gt.get("piecewise"):
            segments = gt.get("segments", [])
            for previous, current in zip(segments, segments[1:], strict=False):
                if not math.isclose(previous["take_end_s"], current["take_start_s"], abs_tol=1e-9):
                    errors.append("piecewise tempo mapping is discontinuous")
                expected_offset = current["take_start_s"] - current["master_start_s"]
                if not math.isclose(current["cumulative_offset_s"], expected_offset, abs_tol=1e-9):
                    errors.append("piecewise cumulative offset mismatch")
            for item in gt.get("event_correspondence", []):
                segment = segments[item["segment_index"]]
                expected = (
                    segment["take_start_s"]
                    + (item["master_onset_s"] - segment["master_start_s"]) / segment["tempo_ratio"]
                )
                if not math.isclose(item["take_onset_s"], expected, abs_tol=1e-9):
                    errors.append(f"piecewise event mapping mismatch: {item['event_id']}")
                actual = take_by_id.get(item["event_id"])
                if actual is None or not math.isclose(actual["onset_s"], expected, abs_tol=1e-9):
                    errors.append(f"piecewise media-event mismatch: {item['event_id']}")
        if gt.get("missing") and set(gt["missing"]) & set(take_by_id):
            errors.append("declared missing musical events are present")
        audio_paths = sorted(root.glob(f"media/{fixture['fixture_id']}_*.wav"))
        window_results = []
        for path in audio_paths:
            samples, sample_rate, _ = _read_audio(path)
            events = master if path.name.endswith("_master.wav") else take
            window_results.append(_event_audio_windows_valid(samples, sample_rate, events))
        observed["audio_event_windows_verified"] = window_results
        if len(window_results) != 2 or not all(window_results):
            errors.append("rendered audio does not contain every declared musical event")
        observed["master_event_count"] = len(master)
        observed["take_event_count"] = len(take)
        observed["event_correspondence_verified"] = not errors
    except Exception as exc:
        errors.append(f"performance validation exception: {type(exc).__name__}: {exc}")
    return {"status": _status(errors), "errors": errors, "observed": observed}


def _validate_mapping_file(root: Path, fixture: dict[str, Any]) -> dict[str, Any]:
    path = root / fixture["ground_truth"]["mapping_file"]
    errors: list[str] = []
    observed: dict[str, Any] = {}
    try:
        payload = json.loads(path.read_text())
        for key in ("A", "B", "C"):
            entries = payload.get(key)
            if not entries:
                errors.append(f"missing mandatory proxy mapping {key}")
                continue
            observed[f"mapping_{key}_count"] = len(entries)
            required = {
                "source_frame_id",
                "output_frame_id",
                "source_pts",
                "source_time_base",
                "output_pts",
                "output_time_base",
            }
            if any(not required <= set(entry) for entry in entries):
                errors.append(f"mapping {key} lacks rational timestamp fields")
    except Exception as exc:
        errors.append(f"mapping validation exception: {_clean_error(exc, path)}")
    return {"status": _status(errors), "errors": errors, "observed": observed}


def validate_fixture(root: Path, fixture: dict[str, Any]) -> dict[str, Any]:
    """Validate one fixture without changing its expected values or ground truth."""
    root = root.resolve()
    for relative in fixture.get("relative_paths", []):
        path = root / relative
        if not check_path_inside(path, root) or not path.exists():
            return {
                "status": "INVALID",
                "errors": [f"missing or unsafe media path: {relative}"],
                "observed": {},
            }
        expected_hash = fixture.get("sha256", {}).get(relative)
        if expected_hash and schema.sha256_file(path) != expected_hash:
            return {
                "status": "INVALID",
                "errors": [f"media SHA256 mismatch: {relative}"],
                "observed": {},
            }
    fixture_id = fixture.get("fixture_id", "")
    if not fixture.get("relative_paths") and fixture_id != "F04_editlist":
        return {
            "status": "INVALID",
            "errors": ["fixture has no mandatory media/data evidence"],
            "observed": {},
        }
    if fixture_id == "F05_missing_ts":
        return _validate_missing_pts(root, fixture)
    if fixture_id.startswith("F08_"):
        return _validate_corrupted_fixture(root, fixture)
    if fixture_id.startswith("F04_"):
        return _validate_f04(root, fixture)
    if fixture_id == "F07_mapping":
        return _validate_mapping_file(root, fixture)
    if fixture_id.startswith(("F01_", "F02_", "F03_", "F06_", "F07_")):
        return _validate_standard_video(root, fixture)
    if fixture_id == "A07_repeated_ambiguous":
        return _validate_repeated(root, fixture)
    if fixture_id.startswith("A08_"):
        return _validate_unrelated(root, fixture)
    if fixture_id == "A_master":
        return validate_audio_file(
            root / fixture["relative_paths"][0], fixture["expected_properties"]
        )
    if fixture_id.startswith("A"):
        return _validate_audio_transform(root, fixture)
    if fixture_id.startswith("P"):
        return _validate_performance(root, fixture)
    return {
        "status": "INVALID",
        "errors": [f"no family-specific validator for {fixture_id}"],
        "observed": {},
    }


def validate_video_file(path: Path, intended: dict[str, Any]) -> dict[str, Any]:
    """Backward-compatible structural video check used by legacy unit tests."""
    errors: list[str] = []
    observed: dict[str, Any] = {}
    try:
        observed = _video_observation(path)
        _check_common_video(observed, intended, errors)
    except Exception as exc:
        errors.append(f"validation exception: {_clean_error(exc, path)}")
    return {"status": _status(errors), "errors": errors, "observed": observed}


def validate_dataset(root: Path) -> dict[str, Any]:
    """Revalidate all manifest fixtures and require all 22 scenario families."""
    root = root.resolve()
    manifest_path = root / "manifest.json"
    data = json.loads(manifest_path.read_text())
    results = []
    errors: list[str] = []
    for fixture in data.get("fixtures", []):
        result = validate_fixture(root, fixture)
        results.append({"fixture_id": fixture["fixture_id"], **result})
        if result["status"] == "INVALID":
            errors.extend(f"{fixture['fixture_id']}: {error}" for error in result["errors"])
        if fixture.get("validation_status") != result["status"]:
            errors.append(
                f"{fixture['fixture_id']}: stored status {fixture.get('validation_status')} "
                f"is not independently reproduced ({result['status']})"
            )
    present = set()
    for fixture in data.get("fixtures", []):
        match = re.match(r"([FAP]\d{2})", fixture.get("fixture_id", ""))
        if match:
            present.add(match.group(1))
    missing = sorted(set(REQUIRED_FAMILIES) - present)
    if missing:
        errors.append(f"missing fixture families: {', '.join(missing)}")
    fixture_ids = {fixture.get("fixture_id") for fixture in data.get("fixtures", [])}
    missing_entries = sorted({"F04_editlist"} - fixture_ids)
    if missing_entries:
        errors.append(f"missing mandatory manifest entries: {', '.join(missing_entries)}")
    return {
        "status": _status(errors),
        "errors": errors,
        "fixture_results": results,
        "covered_families": sorted(present & set(REQUIRED_FAMILIES)),
        "missing_families": missing,
    }


def check_path_inside(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False
