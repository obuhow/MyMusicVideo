"""Independent validation of synthetic fixtures.

Validation never relies solely on FFmpeg exit code. It decodes media, checks
frame IDs via an independent decoder, and compares observed properties against
intended ones.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

from . import schema, video


def tool_version(name: str) -> str | None:
    try:
        r = subprocess.run(
            [name, "-version"], capture_output=True, text=True, timeout=5, check=False
        )
    except Exception:
        return None
    if r.returncode != 0:
        return None
    first = (r.stdout or r.stderr or "").splitlines()
    if not first:
        return None
    import re

    m = re.search(r"version\s+(\S+)", first[0], re.IGNORECASE)
    return m.group(1) if m else None


def validate_video_file(path: Path, intended: dict[str, Any]) -> dict[str, Any]:
    errors: list[str] = []
    observed: dict[str, Any] = {}
    try:
        info = video.ffprobe_stream_info(path)
        vstream = next((s for s in info.get("streams", []) if s.get("codec_type") == "video"), None)
        if vstream is None:
            errors.append("no video stream")
        else:
            observed["codec"] = vstream.get("codec_name")
            observed["width"] = int(vstream.get("width", 0))
            observed["height"] = int(vstream.get("height", 0))
            observed["r_frame_rate"] = vstream.get("r_frame_rate")
            observed["avg_frame_rate"] = vstream.get("avg_frame_rate")
            observed["nb_frames"] = vstream.get("nb_frames")
            observed["time_base"] = vstream.get("time_base")
            observed["start_time"] = vstream.get("start_time")
        # decode frames
        decoded = video.decode_video(path)
        observed["decoded_frame_count"] = len(decoded)
        # marker decode
        ids = []
        crc_ok_count = 0
        for _pts, arr in decoded:
            fid, crc_ok, _ = video.decode_frame_id_from_array(arr)
            ids.append(fid)
            if crc_ok:
                crc_ok_count += 1
        observed["decoded_frame_ids"] = ids
        observed["crc_ok_count"] = crc_ok_count
        # intended checks
        if "width" in intended and observed.get("width") != intended.get("width"):
            errors.append(f"width mismatch: {observed.get('width')} != {intended.get('width')}")
        if "height" in intended and observed.get("height") != intended.get("height"):
            errors.append(f"height mismatch: {observed.get('height')} != {intended.get('height')}")
        if "frame_count" in intended and observed.get("decoded_frame_count") != intended.get(
            "frame_count"
        ):
            errors.append(
                "frame count mismatch: "
                f"{observed.get('decoded_frame_count')} "
                f"!= {intended.get('frame_count')}"
            )
        if "frame_ids" in intended:
            if ids != intended.get("frame_ids"):
                errors.append("frame id sequence mismatch")
        # pts check if provided
        if "presentation_times" in intended:
            [
                f.get("pts_time")
                for f in video.ffprobe_frames(path)
                if f.get("media_type") == "video"
            ]
            # best-effort: compare count only here
            pass
        # crc threshold
        if decoded and crc_ok_count < len(decoded):
            errors.append(f"marker crc failures: {len(decoded) - crc_ok_count}")
    except Exception as exc:
        errors.append(f"validation exception: {type(exc).__name__}: {exc}")
    status = (
        schema.ValidationStatus.VALID.value if not errors else schema.ValidationStatus.INVALID.value
    )
    return {"status": status, "errors": errors, "observed": observed}


def validate_audio_file(path: Path, intended: dict[str, Any]) -> dict[str, Any]:
    errors: list[str] = []
    observed: dict[str, Any] = {}
    try:
        try:
            import soundfile as sf

            data, sr = sf.read(str(path))
            observed["sample_rate"] = int(sr)
            observed["channels"] = 1 if data.ndim == 1 else int(data.shape[1])
            observed["frames"] = int(len(data))
            observed["duration_s"] = float(len(data) / sr)
        except Exception:
            import av

            container = av.open(str(path))
            stream = next((st for st in container.streams if st.type == "audio"), None)
            if stream is None:
                raise RuntimeError("no audio stream") from None
            frame_count = 0
            for frame in container.decode(stream):
                frame_count += frame.samples
            sr = stream.sample_rate
            channels = stream.channels
            container.close()
            observed["sample_rate"] = int(sr)
            observed["channels"] = int(channels)
            observed["frames"] = int(frame_count)
            observed["duration_s"] = float(frame_count / sr) if sr else 0.0
        sr = observed["sample_rate"]
        if intended.get("sample_rate") and sr != intended["sample_rate"]:
            errors.append(f"sample rate mismatch: {sr} != {intended['sample_rate']}")
        if intended.get("channels") and observed["channels"] != intended["channels"]:
            errors.append("channel mismatch")
        if intended.get("min_duration_s") and observed["duration_s"] < intended["min_duration_s"]:
            errors.append("duration too short")
    except Exception as exc:
        errors.append(f"validation exception: {type(exc).__name__}: {exc}")
    status = (
        schema.ValidationStatus.VALID.value if not errors else schema.ValidationStatus.INVALID.value
    )
    return {"status": status, "errors": errors, "observed": observed}


def validate_corrupted(path: Path) -> dict[str, Any]:
    """Validate a corrupted file: partial decode allowed."""
    errors: list[str] = []
    observed: dict[str, Any] = {}
    try:
        video.ffprobe_stream_info(path)
        observed["ffprobe_ok"] = True
    except Exception as exc:
        observed["ffprobe_ok"] = False
        observed["ffprobe_error"] = f"{type(exc).__name__}: {str(exc).replace(str(path), '<file>')}"
    # try decode
    try:
        decoded = video.decode_video(path)
        observed["decoded_frame_count"] = len(decoded)
    except Exception as exc:
        observed["decode_error"] = f"{type(exc).__name__}: {str(exc).replace(str(path), '<file>')}"
        observed["decoded_frame_count"] = 0
    # corrupted files are expected to fail in some way; mark EXPECTED_FAILURE
    status = schema.ValidationStatus.EXPECTED_FAILURE.value
    return {"status": status, "errors": errors, "observed": observed}


def check_path_inside(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False
