"""Orchestration of synthetic dataset generation."""

from __future__ import annotations

import subprocess
from fractions import Fraction
from pathlib import Path
from typing import Any

from mymusicvideo import synthetic as pkg

from . import audio, manifest, performance, schema, validation, video

SCHEMA_VERSION = schema.SCHEMA_VERSION


def _tool_versions() -> dict[str, Any]:
    return manifest.tool_versions()


def _safe_output(output: Path) -> Path:
    output = output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    return output


def _write_fixture_json(output: Path, fixture: dict[str, Any]) -> Path:
    fx_dir = output / "fixtures" / fixture["fixture_id"]
    fx_dir.mkdir(parents=True, exist_ok=True)
    path = fx_dir / "fixture.json"
    schema.write_json(path, fixture)
    return path


def _rel(output: Path, p: Path) -> str:
    return str(p.resolve().relative_to(output.resolve()))


def _sha_size(output: Path, p: Path) -> tuple[str, int]:
    return schema.sha256_file(p), p.stat().st_size


def _run_ffmpeg(args: list[str], timeout: int = 60) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-threads", "2", *args],
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


# ---------------------------------------------------------------------------
# Frame counts
# ---------------------------------------------------------------------------


def frames_for_profile(profile: str) -> int:
    return 24 if profile == "smoke" else 96


# ---------------------------------------------------------------------------
# Family F
# ---------------------------------------------------------------------------


def gen_f01(output: Path, seed: int, profile: str) -> list[dict[str, Any]]:
    n = frames_for_profile(profile)
    fps_list = [Fraction(24, 1), Fraction(25, 1), Fraction(30, 1), Fraction(30000, 1001)]
    fixtures = []
    for fps in fps_list:
        fid = f"F01_{str(fps).replace('/', '_')}"
        # frame count ~ n, adjust to at least 4s? keep n
        num_frames = n
        frames = [
            video.make_base_frame(video.WIDTH, video.HEIGHT, i, num_frames, flash=(i % 10 == 0))
            for i in range(num_frames)
        ]
        # event ids for flashes
        flash_frames = [i for i in range(num_frames) if i % 10 == 0]
        out_path = output / "media" / f"{fid}.mkv"
        video.encode_cfr_video(frames, out_path, fps, codec="libx264", crf=18, pix_fmt="yuv420p")
        intended_ids = list(range(num_frames))
        gt_times = video.frame_times_cfr(num_frames, fps)
        fixture = {
            "schema_version": SCHEMA_VERSION,
            "dataset_id": pkg.DATASET_ID,
            "fixture_id": fid,
            "family": "F",
            "description": f"CFR video at {fps} fps",
            "seed": seed,
            "generator_version": pkg.GENERATOR_VERSION,
            "generation_parameters": {
                "fps": str(fps),
                "num_frames": num_frames,
                "resolution": [video.WIDTH, video.HEIGHT],
            },
            "expected_properties": {
                "width": video.WIDTH,
                "height": video.HEIGHT,
                "frame_count": num_frames,
                "frame_ids": intended_ids,
            },
            "observed_properties": {},
            "ground_truth": {
                "intended_frame_rate": str(fps),
                "intended_timestamp_time_base": str(Fraction(1, 1) / fps),
                "frames": [
                    {
                        "frame_id": i,
                        "pts": i,
                        "presentation_time_s": str(gt_times[i]),
                    }
                    for i in intended_ids
                ],
                "flash_frames": flash_frames,
            },
            "validation_status": "INVALID",
            "validation_errors": [],
            "media_files": [],
            "relative_paths": [],
            "sha256": {},
            "size_bytes": {},
            "tool_versions": _tool_versions(),
            "reproduction_parameters": {
                "command": (
                    "uv run python -m mymusicvideo.synthetic generate "
                    f"--family timeline --profile {profile} --seed {seed}"
                )
            },
        }
        # validate
        rel = _rel(output, out_path)
        fixture["relative_paths"] = [rel]
        fixture["media_files"] = [{"relative_path": rel, "media_type": "video", "role": "cfr"}]
        s, sz = _sha_size(output, out_path)
        fixture["sha256"] = {rel: s}
        fixture["size_bytes"] = {rel: sz}
        vres = validation.validate_video_file(out_path, fixture["expected_properties"])
        fixture["observed_properties"] = vres["observed"]
        fixture["validation_status"] = vres["status"]
        fixture["validation_errors"] = vres["errors"]
        _write_fixture_json(output, fixture)
        fixtures.append(fixture)
    return fixtures


def gen_f02(output: Path, seed: int, profile: str) -> list[dict[str, Any]]:
    n = frames_for_profile(profile)
    schedule = [20, 40, 80, 120]
    times = video.vfr_presentation_times(n, schedule)
    # time_base 1/1000 ms; pts=int(ms)
    pts_list = [int(t * 1000) for t in times]
    frames = [
        video.make_base_frame(video.WIDTH, video.HEIGHT, i, n, flash=(i % 7 == 0)) for i in range(n)
    ]
    out_path = output / "media" / "F02_vfr.mkv"
    tb = Fraction(1, 1000)
    video.encode_vfr_video(frames, pts_list, out_path, tb, codec="libx264", crf=18)
    intended_ids = list(range(n))
    fixture = {
        "schema_version": SCHEMA_VERSION,
        "dataset_id": pkg.DATASET_ID,
        "fixture_id": "F02_vfr",
        "family": "F",
        "description": "VFR video with deterministic frame durations",
        "seed": seed,
        "generator_version": pkg.GENERATOR_VERSION,
        "generation_parameters": {"schedule_ms": schedule, "num_frames": n},
        "expected_properties": {
            "width": video.WIDTH,
            "height": video.HEIGHT,
            "frame_count": n,
            "frame_ids": intended_ids,
        },
        "observed_properties": {},
        "ground_truth": {
            "intended_frame_rate": None,
            "intended_timestamp_time_base": "1/1000",
            "frames": [
                {
                    "frame_id": i,
                    "pts": pts_list[i],
                    "presentation_time_s": str(times[i]),
                }
                for i in intended_ids
            ],
            "presentation_times_ms": pts_list,
            "durations_ms": [schedule[i % len(schedule)] for i in range(n - 1)],
            "schedule_ms": schedule,
        },
        "validation_status": "INVALID",
        "validation_errors": [],
        "media_files": [],
        "relative_paths": [],
        "sha256": {},
        "size_bytes": {},
        "tool_versions": _tool_versions(),
        "reproduction_parameters": {
            "command": (
                "uv run python -m mymusicvideo.synthetic generate "
                f"--family timeline --profile {profile} --seed {seed}"
            )
        },
    }
    rel = _rel(output, out_path)
    fixture["relative_paths"] = [rel]
    fixture["media_files"] = [{"relative_path": rel, "media_type": "video", "role": "vfr"}]
    s, sz = _sha_size(output, out_path)
    fixture["sha256"] = {rel: s}
    fixture["size_bytes"] = {rel: sz}
    vres = validation.validate_video_file(out_path, fixture["expected_properties"])
    fixture["observed_properties"] = vres["observed"]
    fixture["validation_status"] = vres["status"]
    fixture["validation_errors"] = vres["errors"]
    # additional: check multiple intervals present (observed via pts)
    _write_fixture_json(output, fixture)
    return [fixture]


def gen_f03(output: Path, seed: int, profile: str) -> list[dict[str, Any]]:
    n = frames_for_profile(profile)
    fps = Fraction(30, 1)
    frames = [video.make_base_frame(video.WIDTH, video.HEIGHT, i, n, flash=False) for i in range(n)]
    out_path = output / "media" / "F03_bframes.mp4"
    video.encode_cfr_video(
        frames,
        out_path,
        fps,
        codec="libx264",
        crf=18,
        pix_fmt="yuv420p",
        max_b_frames=2,
    )
    intended_ids = list(range(n))
    fixture = {
        "schema_version": SCHEMA_VERSION,
        "dataset_id": pkg.DATASET_ID,
        "fixture_id": "F03_bframes",
        "family": "F",
        "description": "H.264 video with B-frames",
        "seed": seed,
        "generator_version": pkg.GENERATOR_VERSION,
        "generation_parameters": {"fps": "30", "num_frames": n, "bf": 2},
        "expected_properties": {
            "width": video.WIDTH,
            "height": video.HEIGHT,
            "frame_count": n,
            "frame_ids": intended_ids,
        },
        "observed_properties": {},
        "ground_truth": {
            "intended_frame_rate": "30",
            "intended_timestamp_time_base": "1/30",
            "frames": [
                {
                    "frame_id": i,
                    "pts": i,
                    "presentation_time_s": str(Fraction(i, 30)),
                }
                for i in intended_ids
            ],
            "bframes_requested": True,
            "max_b_frames": 2,
            "decode_order": "packets ordered by DTS; frames validated in presentation order",
        },
        "validation_status": "INVALID",
        "validation_errors": [],
        "media_files": [],
        "relative_paths": [],
        "sha256": {},
        "size_bytes": {},
        "tool_versions": _tool_versions(),
        "reproduction_parameters": {
            "command": (
                "uv run python -m mymusicvideo.synthetic generate "
                f"--family timeline --profile {profile} --seed {seed}"
            )
        },
    }
    rel = _rel(output, out_path)
    fixture["relative_paths"] = [rel]
    fixture["media_files"] = [{"relative_path": rel, "media_type": "video", "role": "bframes"}]
    s, sz = _sha_size(output, out_path)
    fixture["sha256"] = {rel: s}
    fixture["size_bytes"] = {rel: sz}
    vres = validation.validate_video_file(out_path, fixture["expected_properties"])
    # observed b-frames
    try:
        vres["observed"]["has_b_frames"] = video.has_b_frames(out_path)
    except Exception as exc:
        vres["observed"]["has_b_frames_error"] = str(exc)
    fixture["observed_properties"] = vres["observed"]
    fixture["validation_status"] = vres["status"]
    fixture["validation_errors"] = vres["errors"]
    if not fixture["observed_properties"].get("has_b_frames"):
        fixture["validation_errors"].append("no B-frames observed")
        fixture["validation_status"] = "INVALID"
    _write_fixture_json(output, fixture)
    return [fixture]


def gen_f04(output: Path, seed: int, profile: str) -> list[dict[str, Any]]:
    dur = 4.0 if profile != "smoke" else 2.0
    master, times, _amps = audio.master_signal(dur, seed)
    pcm_path = output / "media" / "F04_reference.wav"
    aac_path = output / "media" / "F04_aac.mp4"
    editlist_path = output / "media" / "F04_editlist.mp4"
    audio.save_wav(pcm_path, master)
    encoded = _run_ffmpeg(
        ["-i", str(pcm_path), "-c:a", "aac", "-b:a", "128k", "-bitexact", str(aac_path)]
    )
    if encoded.returncode != 0:
        raise RuntimeError(f"AAC generation failed: {encoded.stderr.strip()}")

    def base_fixture(fid: str, description: str) -> dict[str, Any]:
        return {
            "schema_version": SCHEMA_VERSION,
            "dataset_id": pkg.DATASET_ID,
            "fixture_id": fid,
            "family": "F",
            "description": description,
            "seed": seed,
            "generator_version": pkg.GENERATOR_VERSION,
            "generation_parameters": {"duration_s": dur},
            "expected_properties": {
                "sample_rate": 48000,
                "channels": 1,
                "min_duration_s": dur * 0.4,
            },
            "observed_properties": {},
            "ground_truth": {"event_times_s": [float(t) for t in times]},
            "validation_status": "INVALID",
            "validation_errors": [],
            "media_files": [],
            "relative_paths": [],
            "sha256": {},
            "size_bytes": {},
            "tool_versions": _tool_versions(),
            "reproduction_parameters": {
                "command": (
                    "uv run python -m mymusicvideo.synthetic generate "
                    f"--family timeline --profile {profile} --seed {seed}"
                )
            },
        }

    fixtures = []
    for path, fid, role in [
        (pcm_path, "F04_pcm", "pcm"),
        (aac_path, "F04_aac", "aac"),
    ]:
        fx = base_fixture(fid, f"PCM/AAC event timeline ({role})")
        if role == "aac":
            fx["ground_truth"]["reference_relative_path"] = _rel(output, pcm_path)
            fx["ground_truth"]["event_alignment_tolerance_s"] = 0.05
        rel = _rel(output, path)
        fx["relative_paths"] = [rel]
        fx["media_files"] = [{"relative_path": rel, "media_type": "audio", "role": role}]
        fx["sha256"] = {rel: schema.sha256_file(path)}
        fx["size_bytes"] = {rel: path.stat().st_size}
        fixtures.append(fx)

    edit = _run_ffmpeg(
        ["-bitexact", "-i", str(aac_path), "-ss", "0.5", "-c", "copy", str(editlist_path)]
    )
    fx = base_fixture("F04_editlist", "Controlled MP4 edit-list variant")
    fx["generation_parameters"].update(
        {"requested_start_s": 0.5, "ffmpeg_returncode": edit.returncode}
    )
    fx["ground_truth"].update(
        {
            "source_event_times_s": [float(t) for t in times],
            "event_times_s": [float(t - 0.5) for t in times if t >= 0.5],
            "requested_edit_start_s": "1/2",
            "reference_relative_path": _rel(output, aac_path),
            "requires_verified_container_edit": True,
        }
    )
    if edit.returncode == 0 and editlist_path.exists():
        rel = _rel(output, editlist_path)
        fx["relative_paths"] = [rel]
        fx["media_files"] = [{"relative_path": rel, "media_type": "audio", "role": "edit_list"}]
        fx["sha256"] = {rel: schema.sha256_file(editlist_path)}
        fx["size_bytes"] = {rel: editlist_path.stat().st_size}
    else:
        fx["observed_properties"] = {
            "generation_error": edit.stderr.replace(str(editlist_path), "<file>").strip()
        }
    fixtures.append(fx)
    return fixtures


def gen_f05(output: Path, seed: int, profile: str) -> list[dict[str, Any]]:
    # Try AVI generation; inspect missing PTS
    n = frames_for_profile(profile)
    Fraction(30, 1)
    frames = [video.make_base_frame(video.WIDTH, video.HEIGHT, i, n) for i in range(n)]
    avi_path = output / "media" / "F05_missing_ts.avi"
    # encode via ffmpeg rawvideo to avi mpeg4
    raw_path = output / "media" / "F05_raw.yuv"
    with raw_path.open("wb") as f:
        for fr in frames:
            f.write(fr.astype("uint8").tobytes())
    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-threads",
        "2",
        "-bitexact",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{video.WIDTH}x{video.HEIGHT}",
        "-r",
        "30",
        "-i",
        str(raw_path),
        "-c:v",
        "mpeg4",
        "-q:v",
        "5",
        "-bf",
        "2",
        str(avi_path),
    ]
    subprocess.run(cmd, capture_output=True, text=True, timeout=60, check=False)
    try:
        raw_path.unlink()
    except FileNotFoundError:
        pass
    intended = {
        "width": video.WIDTH,
        "height": video.HEIGHT,
        "frame_count": n,
        "frame_ids": list(range(n)),
    }
    fixture = {
        "schema_version": SCHEMA_VERSION,
        "dataset_id": pkg.DATASET_ID,
        "fixture_id": "F05_missing_ts",
        "family": "F",
        "description": "AVI with potentially missing packet PTS",
        "seed": seed,
        "generator_version": pkg.GENERATOR_VERSION,
        "generation_parameters": {"num_frames": n},
        "expected_properties": intended,
        "observed_properties": {},
        "ground_truth": {
            "intended_frame_rate": "30",
            "intended_timestamp_time_base": "1/30",
            "intended_frame_count": n,
            "scenario": (
                "packet PTS may be absent; decoded/reconstructed PTS are observed separately"
            ),
            "reconstruction_method": (
                "decoder best-effort timestamps; not ground-truth substitution"
            ),
        },
        "validation_status": "INVALID",
        "validation_errors": [],
        "media_files": [],
        "relative_paths": [],
        "sha256": {},
        "size_bytes": {},
        "tool_versions": _tool_versions(),
        "reproduction_parameters": {},
    }
    if avi_path.exists():
        rel = _rel(output, avi_path)
        fixture["relative_paths"] = [rel]
        fixture["media_files"] = [{"relative_path": rel, "media_type": "video", "role": "avi"}]
        s, sz = _sha_size(output, avi_path)
        fixture["sha256"] = {rel: s}
        fixture["size_bytes"] = {rel: sz}
        vres = validation.validate_video_file(avi_path, intended)
        fixture["observed_properties"] = vres["observed"]
        fixture["validation_status"] = vres["status"]
        fixture["validation_errors"] = vres["errors"]
    else:
        # metadata fixture
        meta_path = output / "media" / "F05_missing_ts.json"
        schema.write_json(meta_path, {"missing_packet_pts": True, "synthetic_metadata": True})
        rel = _rel(output, meta_path)
        fixture["relative_paths"] = [rel]
        fixture["media_files"] = [{"relative_path": rel, "media_type": "data", "role": "metadata"}]
        fixture["validation_status"] = "UNSUPPORTED"
        fixture["validation_errors"] = ["real AVI generation failed; metadata fixture provided"]
        fixture["observed_properties"] = {"synthetic_metadata": True}
    _write_fixture_json(output, fixture)
    return [fixture]


def gen_f06(output: Path, seed: int, profile: str) -> list[dict[str, Any]]:
    n = frames_for_profile(profile)
    fps = Fraction(30, 1)
    frames = [video.make_base_frame(video.WIDTH, video.HEIGHT, i, n) for i in range(n)]
    out_path = output / "media" / "F06_nonzero_start.mkv"
    # deterministic non-zero start via PTS offset (1.5s at 30 fps = 45 ticks)
    video.encode_cfr_video(frames, out_path, fps, codec="libx264", crf=18, pts_offset=45)
    intended = {
        "width": video.WIDTH,
        "height": video.HEIGHT,
        "frame_count": n,
        "frame_ids": list(range(n)),
    }
    fixture = {
        "schema_version": SCHEMA_VERSION,
        "dataset_id": pkg.DATASET_ID,
        "fixture_id": "F06_nonzero_start",
        "family": "F",
        "description": "Stream with non-zero start time",
        "seed": seed,
        "generator_version": pkg.GENERATOR_VERSION,
        "generation_parameters": {"intended_offset_s": 1.5},
        "expected_properties": intended,
        "observed_properties": {},
        "ground_truth": {
            "intended_frame_rate": "30",
            "intended_timestamp_time_base": "1/30",
            "frames": [
                {
                    "frame_id": i,
                    "pts": i + 45,
                    "presentation_time_s": str(Fraction(i + 45, 30)),
                }
                for i in range(n)
            ],
            "intended_start_offset_s": "3/2",
        },
        "validation_status": "INVALID",
        "validation_errors": [],
        "media_files": [],
        "relative_paths": [],
        "sha256": {},
        "size_bytes": {},
        "tool_versions": _tool_versions(),
        "reproduction_parameters": {},
    }
    rel = _rel(output, out_path)
    fixture["relative_paths"] = [rel]
    fixture["media_files"] = [
        {"relative_path": rel, "media_type": "video", "role": "nonzero_start"}
    ]
    s, sz = _sha_size(output, out_path)
    fixture["sha256"] = {rel: s}
    fixture["size_bytes"] = {rel: sz}
    vres = validation.validate_video_file(out_path, intended)
    # observed start time
    try:
        info = video.ffprobe_stream_info(out_path)
        vs = next((s for s in info["streams"] if s["codec_type"] == "video"), {})
        vres["observed"]["start_time"] = vs.get("start_time")
        fmt = info.get("format", {})
        vres["observed"]["format_start_time"] = fmt.get("start_time")
    except Exception:
        pass
    fixture["observed_properties"] = vres["observed"]
    fixture["validation_status"] = vres["status"]
    fixture["validation_errors"] = vres["errors"]
    _write_fixture_json(output, fixture)
    return [fixture]


def gen_f07(output: Path, seed: int, profile: str) -> list[dict[str, Any]]:
    # Base VFR source
    n = frames_for_profile(profile)
    schedule = [20, 40, 80, 120]
    times = video.vfr_presentation_times(n, schedule)
    pts_list = [int(t * 1000) for t in times]
    frames = [video.make_base_frame(video.WIDTH, video.HEIGHT, i, n) for i in range(n)]
    src_path = output / "media" / "F07_source_vfr.mkv"
    tb = Fraction(1, 1000)
    video.encode_lossless_video(frames, src_path, pts_list=pts_list, time_base=tb)
    fixtures = []
    # A: lossless same timeline identical pixels
    proxy_a = output / "media" / "F07_proxy_lossless.mkv"
    video.encode_lossless_video(frames, proxy_a, pts_list=pts_list, time_base=tb)
    mapping = [
        {
            "source_frame_id": i,
            "output_frame_id": i,
            "source_pts": pts_list[i],
            "source_time_base": "1/1000",
            "source_presentation_time_s": str(times[i]),
            "output_pts": pts_list[i],
            "output_time_base": "1/1000",
        }
        for i in range(n)
    ]
    mapping_b = [dict(entry) for entry in mapping]
    # B: lossy same timeline
    proxy_b = output / "media" / "F07_proxy_lossy.mkv"
    # lossy same frames/timestamps via VFR encode
    video.encode_vfr_video(frames, pts_list, proxy_b, tb, codec="libx264", crf=23)
    # C: VFR->CFR at 30 fps
    out_fps = Fraction(30, 1)
    out_frames_count = int((times[-1]) * 30) + 1
    # cap
    if out_frames_count > n * 4:
        out_frames_count = n * 2
    selected = []
    mapping_c = []
    for k in range(out_frames_count):
        t_out = Fraction(k, 30)
        # floor source: largest source time <= t_out
        src_idx = 0
        for i in range(n):
            if times[i] <= t_out:
                src_idx = i
            else:
                break
        selected.append(frames[src_idx])
        mapping_c.append(
            {
                "output_frame_index": k,
                "output_frame_id": src_idx,
                "source_frame_id": src_idx,
                "source_pts": pts_list[src_idx],
                "source_time_base": "1/1000",
                "source_presentation_time_s": str(times[src_idx]),
                "output_pts": k,
                "output_time_base": "1/30",
                "output_presentation_time_s": str(t_out),
            }
        )
    proxy_c = output / "media" / "F07_proxy_cfr.mkv"
    video.encode_cfr_video(selected, proxy_c, out_fps, codec="libx264", crf=18)
    # Write proxy mapping json
    mapping_path = output / "media" / "F07_mapping.json"
    schema.write_json(
        mapping_path,
        {
            "A": mapping,
            "B": mapping_b,
            "C": mapping_c,
            "policy": "A/B: identity; C: floor (largest source pts <= output pts)",
        },
    )
    # fixture for source + proxies
    intended = {
        "width": video.WIDTH,
        "height": video.HEIGHT,
        "frame_count": n,
        "frame_ids": list(range(n)),
    }
    for pth, fid, role in [
        (src_path, "F07_source", "source"),
        (proxy_a, "F07_proxy_lossless", "proxy_lossless"),
        (proxy_b, "F07_proxy_lossy", "proxy_lossy"),
        (proxy_c, "F07_proxy_cfr", "proxy_cfr"),
    ]:
        fx = {
            "schema_version": SCHEMA_VERSION,
            "dataset_id": pkg.DATASET_ID,
            "fixture_id": fid,
            "family": "F",
            "description": f"Proxy mapping {role}",
            "seed": seed,
            "generator_version": pkg.GENERATOR_VERSION,
            "generation_parameters": {"role": role},
            "expected_properties": intended
            if role != "proxy_cfr"
            else {
                "width": video.WIDTH,
                "height": video.HEIGHT,
                "frame_count": out_frames_count,
                "frame_ids": [entry["source_frame_id"] for entry in mapping_c],
            },
            "observed_properties": {},
            "ground_truth": (
                {
                    "intended_frame_rate": None,
                    "intended_timestamp_time_base": "1/1000",
                    "frames": [
                        {
                            "frame_id": i,
                            "pts": pts_list[i],
                            "presentation_time_s": str(times[i]),
                        }
                        for i in range(n)
                    ],
                    "source_relative_path": _rel(output, src_path),
                }
                if role in ("source", "proxy_lossless", "proxy_lossy")
                else {
                    "intended_frame_rate": "30",
                    "intended_timestamp_time_base": "1/30",
                    "frames": [
                        {
                            "frame_id": entry["source_frame_id"],
                            "pts": entry["output_pts"],
                            "presentation_time_s": entry["output_presentation_time_s"],
                        }
                        for entry in mapping_c
                    ],
                    "source_relative_path": _rel(output, src_path),
                }
            )
            | {
                "mapping_file": "media/F07_mapping.json",
                "mapping_key": {"proxy_lossless": "A", "proxy_lossy": "B", "proxy_cfr": "C"}.get(
                    role
                ),
                "proxy_mode": role,
            },
            "validation_status": "INVALID",
            "validation_errors": [],
            "media_files": [],
            "relative_paths": [],
            "sha256": {},
            "size_bytes": {},
            "tool_versions": _tool_versions(),
            "reproduction_parameters": {},
        }
        rel = _rel(output, pth)
        fx["relative_paths"] = [rel]
        fx["media_files"] = [{"relative_path": rel, "media_type": "video", "role": role}]
        s, sz = _sha_size(output, pth)
        fx["sha256"] = {rel: s}
        fx["size_bytes"] = {rel: sz}
        vres = validation.validate_video_file(pth, fx["expected_properties"])
        fx["observed_properties"] = vres["observed"]
        fx["validation_status"] = vres["status"]
        fx["validation_errors"] = vres["errors"]
        # marker decode check for proxy B/C: ensure ids
        _write_fixture_json(output, fx)
        fixtures.append(fx)
    # mapping file fixture
    mrel = _rel(output, mapping_path)
    fxm = {
        "schema_version": SCHEMA_VERSION,
        "dataset_id": pkg.DATASET_ID,
        "fixture_id": "F07_mapping",
        "family": "F",
        "description": "Proxy mapping data",
        "seed": seed,
        "generator_version": pkg.GENERATOR_VERSION,
        "generation_parameters": {},
        "expected_properties": {},
        "observed_properties": {},
        "ground_truth": {"mapping_file": mrel},
        "validation_status": "VALID",
        "validation_errors": [],
        "media_files": [],
        "relative_paths": [mrel],
        "sha256": {mrel: schema.sha256_file(mapping_path)},
        "size_bytes": {mrel: mapping_path.stat().st_size},
        "tool_versions": _tool_versions(),
        "reproduction_parameters": {},
    }
    _write_fixture_json(output, fxm)
    fixtures.append(fxm)
    return fixtures


def gen_f08(output: Path, seed: int, profile: str) -> list[dict[str, Any]]:
    # base small video
    n = 12
    fps = Fraction(30, 1)
    frames = [video.make_base_frame(video.WIDTH, video.HEIGHT, i, n) for i in range(n)]
    base = output / "media" / "F08_base.mkv"
    video.encode_cfr_video(frames, base, fps, codec="libx264", crf=18)
    fixtures = []
    for mode in ("truncated", "invalid", "partial"):
        dst = output / "media" / f"F08_{mode}.bin"
        video.corrupt_file(base, dst, mode)
        vres = validation.validate_corrupted(dst)
        rel = _rel(output, dst)
        fx = {
            "schema_version": SCHEMA_VERSION,
            "dataset_id": pkg.DATASET_ID,
            "fixture_id": f"F08_{mode}",
            "family": "F",
            "description": f"Corrupted media: {mode}",
            "seed": seed,
            "generator_version": pkg.GENERATOR_VERSION,
            "generation_parameters": {"mode": mode},
            "expected_properties": {
                "corruption_mode": mode,
                "expected_decoding": "failure" if mode == "invalid" else "recorded_outcome",
                "source_frame_count": n,
            },
            "observed_properties": vres["observed"],
            "ground_truth": {
                "corruption_mode": mode,
                "source_relative_path": _rel(output, base),
                "deterministic_mutation": True,
            },
            "validation_status": vres["status"],
            "validation_errors": vres["errors"],
            "media_files": [],
            "relative_paths": [rel],
            "sha256": {rel: schema.sha256_file(dst)},
            "size_bytes": {rel: dst.stat().st_size},
            "tool_versions": _tool_versions(),
            "reproduction_parameters": {},
        }
        fx["media_files"] = [{"relative_path": rel, "media_type": "data", "role": "corrupted"}]
        _write_fixture_json(output, fx)
        fixtures.append(fx)
    return fixtures


# ---------------------------------------------------------------------------
# Family A
# ---------------------------------------------------------------------------


def gen_family_a(output: Path, seed: int, profile: str) -> list[dict[str, Any]]:
    dur = 10.0 if profile != "smoke" else 4.0
    fixtures = []
    # A01 positive offset 137ms
    master, times, amps = audio.master_signal(dur, seed)
    # save master
    master_path = output / "media" / "A_master.wav"
    audio.save_wav(master_path, master)
    scenarios = [
        ("A01_positive_offset", 137.0, 0.0, 1.0, None, None),
        ("A02_negative_offset", -137.0, 0.0, 1.0, None, None),
    ]
    gain_list = [0.25, 0.5, 2.0]
    for g in gain_list:
        scenarios.append((f"A03_gain_{g}", 0.0, 0.0, g, None, None))
    for snr in [20, 10, 0]:
        scenarios.append((f"A04_noise_{snr}db", 0.0, 0.0, 1.0, float(snr), None))
    for drift in [0, 100, -100, 500, -500]:
        scenarios.append((f"A05_drift_{drift}ppm", 137.0, float(drift), 1.0, None, None))
    # A06 FIR
    fir = audio.fir_lowpass(seed)
    scenarios.append(("A06_fir", 0.0, 0.0, 1.0, None, fir))
    # A07 repeated ambiguous
    # A08 unrelated
    master_path_rel = _rel(output, master_path)
    audio.save_wav(master_path, master)
    # All derived PCM fixtures use the actual serialized master as reference,
    # so validation does not compare transforms against pre-quantization audio.
    master, _ = audio.load_wav(master_path)
    msha, msz = _sha_size(output, master_path)
    # master fixture
    fxm = {
        "schema_version": SCHEMA_VERSION,
        "dataset_id": pkg.DATASET_ID,
        "fixture_id": "A_master",
        "family": "A",
        "description": "Master audio for sync fixtures",
        "seed": seed,
        "generator_version": pkg.GENERATOR_VERSION,
        "generation_parameters": {"duration_s": dur},
        "expected_properties": {"sample_rate": 48000, "channels": 1, "min_duration_s": dur * 0.9},
        "observed_properties": {},
        "ground_truth": {"event_times_s": [float(t) for t in times]},
        "validation_status": "INVALID",
        "validation_errors": [],
        "media_files": [],
        "relative_paths": [master_path_rel],
        "sha256": {master_path_rel: msha},
        "size_bytes": {master_path_rel: msz},
        "tool_versions": _tool_versions(),
        "reproduction_parameters": {},
    }
    vres = validation.validate_audio_file(master_path, fxm["expected_properties"])
    fxm["observed_properties"] = vres["observed"]
    fxm["validation_status"] = vres["status"]
    fxm["validation_errors"] = vres["errors"]
    _write_fixture_json(output, fxm)
    fixtures.append(fxm)

    for sid, offset, drift, gain, snr, fir in scenarios:
        take, info = audio.make_take(
            master, offset, drift, gain=gain, noise_snr_db=snr, fir=fir, seed=seed
        )
        take_path = output / "media" / f"{sid}.wav"
        audio.save_wav(take_path, take)
        rel = _rel(output, take_path)
        intended = {"sample_rate": 48000, "channels": 1, "min_duration_s": 1.0}
        fx = {
            "schema_version": SCHEMA_VERSION,
            "dataset_id": pkg.DATASET_ID,
            "fixture_id": sid,
            "family": "A",
            "description": f"Audio sync scenario {sid}",
            "seed": seed,
            "generator_version": pkg.GENERATOR_VERSION,
            "generation_parameters": {
                "offset_ms": offset,
                "drift_ppm": drift,
                "gain": gain,
                "snr_db": snr,
            },
            "expected_properties": intended | {"sample_count": info["n_samples"]},
            "observed_properties": {},
            "ground_truth": {
                "master_relative_path": master_path_rel,
                "transform_seed": seed,
                "fir_taps": fir.tolist() if fir is not None else None,
                "model": "t_take = (t_master - offset_s) * (1 + drift_ppm*1e-6)",
                "offset_ms": offset,
                "drift_ppm": drift,
                "gain": gain,
                "a": 1.0 + drift * 1e-6,
                "b_s": -(offset / 1000.0) * (1.0 + drift * 1e-6),
                "offset_samples_nominal": int(round(offset / 1000.0 * 48000)),
                "target_snr_db": snr,
                "analytically_predicted_snr_db": info.get("analytically_predicted_snr_db"),
                "snr_measurement": {
                    "interval_start_sample": 0,
                    "interval_end_sample": info["n_samples"],
                    "alignment": "same sample indices; PCM16 quantization included",
                    "maximum_abs_error_db": 0.5,
                }
                if snr is not None
                else None,
                "info": info,
            },
            "validation_status": "INVALID",
            "validation_errors": [],
            "media_files": [],
            "relative_paths": [rel],
            "sha256": {},
            "size_bytes": {},
            "tool_versions": _tool_versions(),
            "reproduction_parameters": {},
        }
        s, sz = _sha_size(output, take_path)
        fx["sha256"] = {rel: s}
        fx["size_bytes"] = {rel: sz}
        fx["media_files"] = [{"relative_path": rel, "media_type": "audio", "role": "take"}]
        vres = validation.validate_audio_file(take_path, intended)
        fx["observed_properties"] = vres["observed"]
        fx["validation_status"] = vres["status"]
        fx["validation_errors"] = vres["errors"]
        _write_fixture_json(output, fx)
        fixtures.append(fx)

    # A07 repeated ambiguous
    query_r, sig_r, repeat_gt = audio.make_repeated_fragments(dur, seed)
    qp = output / "media" / "A07_query.wav"
    rp = output / "media" / "A07_repeated.wav"
    audio.save_wav(qp, query_r)
    audio.save_wav(rp, sig_r)
    query_rel = _rel(output, qp)
    rel = _rel(output, rp)
    fx = {
        "schema_version": SCHEMA_VERSION,
        "dataset_id": pkg.DATASET_ID,
        "fixture_id": "A07_repeated_ambiguous",
        "family": "A",
        "description": "Repeated fragments with ambiguous offset",
        "seed": seed,
        "generator_version": pkg.GENERATOR_VERSION,
        "generation_parameters": {},
        "expected_properties": {"sample_rate": 48000, "channels": 1, "min_duration_s": 1.0},
        "observed_properties": {},
        "ground_truth": repeat_gt
        | {"query_relative_path": query_rel, "repeated_relative_path": rel},
        "validation_status": "INVALID",
        "validation_errors": [],
        "media_files": [],
        "relative_paths": [query_rel, rel],
        "sha256": {},
        "size_bytes": {},
        "tool_versions": _tool_versions(),
        "reproduction_parameters": {},
    }
    qs, qsz = _sha_size(output, qp)
    s, sz = _sha_size(output, rp)
    fx["sha256"] = {query_rel: qs, rel: s}
    fx["size_bytes"] = {query_rel: qsz, rel: sz}
    fx["media_files"] = [
        {"relative_path": query_rel, "media_type": "audio", "role": "query"},
        {"relative_path": rel, "media_type": "audio", "role": "repeated"},
    ]
    vres = validation.validate_audio_file(rp, fx["expected_properties"])
    fx["observed_properties"] = vres["observed"]
    fx["validation_status"] = vres["status"]
    fx["validation_errors"] = vres["errors"]
    _write_fixture_json(output, fx)
    fixtures.append(fx)

    # A08 unrelated
    s1, s2 = audio.make_unrelated(seed, dur)
    p1 = output / "media" / "A08_unrelated_a.wav"
    p2 = output / "media" / "A08_unrelated_b.wav"
    audio.save_wav(p1, s1)
    audio.save_wav(p2, s2)
    for pth, fid in [(p1, "A08_unrelated_a"), (p2, "A08_unrelated_b")]:
        rel = _rel(output, pth)
        fx = {
            "schema_version": SCHEMA_VERSION,
            "dataset_id": pkg.DATASET_ID,
            "fixture_id": fid,
            "family": "A",
            "description": "Independent signals without common source",
            "seed": seed,
            "generator_version": pkg.GENERATOR_VERSION,
            "generation_parameters": {},
            "expected_properties": {"sample_rate": 48000, "channels": 1, "min_duration_s": 1.0},
            "observed_properties": {},
            "ground_truth": {
                "valid_correspondence": None,
                "pair_relative_path": _rel(output, p2 if pth == p1 else p1),
                "negative_control": "signals are independently seeded and must not be sample-equal",
            },
            "validation_status": "INVALID",
            "validation_errors": [],
            "media_files": [],
            "relative_paths": [rel],
            "sha256": {},
            "size_bytes": {},
            "tool_versions": _tool_versions(),
            "reproduction_parameters": {},
        }
        s, sz = _sha_size(output, pth)
        fx["sha256"] = {rel: s}
        fx["size_bytes"] = {rel: sz}
        fx["media_files"] = [{"relative_path": rel, "media_type": "audio", "role": "unrelated"}]
        vres = validation.validate_audio_file(pth, fx["expected_properties"])
        fx["observed_properties"] = vres["observed"]
        fx["validation_status"] = vres["status"]
        fx["validation_errors"] = vres["errors"]
        _write_fixture_json(output, fx)
        fixtures.append(fx)

    return fixtures


# ---------------------------------------------------------------------------
# Family P
# ---------------------------------------------------------------------------


def gen_family_p(output: Path, seed: int, profile: str) -> list[dict[str, Any]]:
    fixtures = []
    gens = {
        "P01_constant_tempo": performance.make_p01,
        "P02_piecewise_tempo": performance.make_p02,
        "P03_extra_pause": performance.make_p03,
        "P04_missing": performance.make_p04,
        "P05_repeated": performance.make_p05,
        "P06_reordered": performance.make_p06,
    }
    for fid, gen in gens.items():
        master, take, gt = gen(seed)
        # render audio
        master_dur = max(e["onset_s"] + e["duration_s"] for e in master) + 1.0
        take_dur = max(e["onset_s"] + e["duration_s"] for e in take) + 1.0
        msig = performance.render_tones(master, master_dur)
        tsig = performance.render_tones(take, take_dur)
        mp = output / "media" / f"{fid}_master.wav"
        tp = output / "media" / f"{fid}_take.wav"
        audio.save_wav(mp, msig)
        audio.save_wav(tp, tsig)
        # event json
        ej = output / "media" / f"{fid}_events.json"
        schema.write_json(ej, {"master_events": master, "take_events": take, "ground_truth": gt})
        # one fixture per P scenario referencing both
        rels = [_rel(output, mp), _rel(output, tp), _rel(output, ej)]
        fx = {
            "schema_version": SCHEMA_VERSION,
            "dataset_id": pkg.DATASET_ID,
            "fixture_id": fid,
            "family": "P",
            "description": f"Performance alignment scenario {fid}",
            "seed": seed,
            "generator_version": pkg.GENERATOR_VERSION,
            "generation_parameters": {},
            "expected_properties": {"sample_rate": 48000, "channels": 1, "min_duration_s": 1.0},
            "observed_properties": {},
            "ground_truth": gt | {"events_relative_path": _rel(output, ej)},
            "validation_status": "INVALID",
            "validation_errors": [],
            "media_files": [],
            "relative_paths": rels,
            "sha256": {r: schema.sha256_file(output / r) for r in rels},
            "size_bytes": {r: (output / r).stat().st_size for r in rels},
            "tool_versions": _tool_versions(),
            "reproduction_parameters": {},
        }
        fx["media_files"] = [
            {
                "relative_path": r,
                "media_type": "audio" if r.endswith(".wav") else "data",
                "role": "audio" if r.endswith(".wav") else "data",
            }
            for r in rels
        ]
        # validate audio
        vres = validation.validate_audio_file(mp, fx["expected_properties"])
        fx["observed_properties"] = {"master": vres["observed"]}
        _write_fixture_json(output, fx)
        fixtures.append(fx)
    return fixtures


# ---------------------------------------------------------------------------
# Top-level
# ---------------------------------------------------------------------------


def generate(
    output: Path, family: str, seed: int, profile: str, fixture: str | None = None
) -> list[dict[str, Any]]:
    output = _safe_output(output)
    (output / "media").mkdir(parents=True, exist_ok=True)
    (output / "fixtures").mkdir(parents=True, exist_ok=True)
    all_fixtures: list[dict[str, Any]] = []
    family = family.lower()
    if family in ("timeline", "f", "all"):
        if fixture is None or fixture.startswith("F01"):
            all_fixtures += gen_f01(output, seed, profile)
        if fixture is None or fixture.startswith("F02"):
            all_fixtures += gen_f02(output, seed, profile)
        if fixture is None or fixture.startswith("F03"):
            all_fixtures += gen_f03(output, seed, profile)
        if fixture is None or fixture.startswith("F04"):
            all_fixtures += gen_f04(output, seed, profile)
        if fixture is None or fixture.startswith("F05"):
            all_fixtures += gen_f05(output, seed, profile)
        if fixture is None or fixture.startswith("F06"):
            all_fixtures += gen_f06(output, seed, profile)
        if fixture is None or fixture.startswith("F07"):
            all_fixtures += gen_f07(output, seed, profile)
        if fixture is None or fixture.startswith("F08"):
            all_fixtures += gen_f08(output, seed, profile)
    if family in ("audio", "a", "all"):
        if fixture is None or fixture.startswith("A"):
            all_fixtures += gen_family_a(output, seed, profile)
    if family in ("performance", "p", "all"):
        if fixture is None or fixture.startswith("P"):
            all_fixtures += gen_family_p(output, seed, profile)
    # A single independent validation pass owns final observed values/status.
    # Ground truth is never repaired from encoded timestamps or other output.
    for fixture_item in all_fixtures:
        result = validation.validate_fixture(output, fixture_item)
        fixture_item["observed_properties"] = result["observed"]
        fixture_item["validation_status"] = result["status"]
        fixture_item["validation_errors"] = result["errors"]
        _write_fixture_json(output, fixture_item)
    # write aggregate manifest
    manifest_obj = manifest.build_manifest(output, all_fixtures)
    manifest.write_manifest(output / "manifest.json", manifest_obj)
    # also copy to datasets/manifests? done by caller maybe
    return all_fixtures
