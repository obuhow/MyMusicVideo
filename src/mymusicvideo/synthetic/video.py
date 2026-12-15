"""Deterministic synthetic video generation, encoding and decoding helpers."""

from __future__ import annotations

import hashlib
import struct
import subprocess
from collections.abc import Iterable
from fractions import Fraction
from pathlib import Path

import numpy as np

try:
    import av
except Exception:  # pragma: no cover
    av = None


WIDTH = 640
HEIGHT = 360


def _require_av() -> None:
    if av is None:
        raise RuntimeError("PyAV (av) is required for video encoding")


def crc8(data: bytes) -> int:
    crc = 0
    for b in data:
        crc ^= b
        for _ in range(8):
            if crc & 0x80:
                crc = ((crc << 1) ^ 0x07) & 0xFF
            else:
                crc = (crc << 1) & 0xFF
    return crc


GRID = 8
MARKER_BITS = GRID * GRID


def _block_size(width: int, height: int) -> int:
    return max(4, min(width, height) // 16)


def encode_frame_id_into_array(frame: np.ndarray, frame_id: int) -> np.ndarray:
    h, w = frame.shape[:2]
    bs = _block_size(w, h)
    bits = [1, 0, 1, 0, 1, 0, 1, 0]
    for i in range(31, -1, -1):
        bits.append((frame_id >> i) & 1)
    payload_bytes = struct.pack(">I", frame_id & 0xFFFFFFFF)
    c = crc8(payload_bytes)
    for i in range(7, -1, -1):
        bits.append((c >> i) & 1)
    while len(bits) < MARKER_BITS:
        bits.append(0)
    bits = bits[:MARKER_BITS]
    out = frame.copy()
    for gy in range(GRID):
        for gx in range(GRID):
            idx = gy * GRID + gx
            val = 255 if bits[idx] else 0
            y0 = gy * bs
            x0 = gx * bs
            out[y0 : y0 + bs, x0 : x0 + bs, :] = val
    return out


def decode_frame_id_from_array(frame: np.ndarray) -> tuple[int, bool, list[int]]:
    h, w = frame.shape[:2]
    bs = _block_size(w, h)
    bits: list[int] = []
    for gy in range(GRID):
        for gx in range(GRID):
            y0 = gy * bs
            x0 = gx * bs
            region = frame[y0 : y0 + bs, x0 : x0 + bs]
            if region.size == 0:
                bits.append(0)
                continue
            lum = region.mean()
            bits.append(1 if lum > 127 else 0)
    id_bits = bits[8:40]
    crc_bits = bits[40:48]
    frame_id = 0
    for b in id_bits:
        frame_id = (frame_id << 1) | b
    crc_val = 0
    for b in crc_bits:
        crc_val = (crc_val << 1) | b
    payload_bytes = struct.pack(">I", frame_id)
    crc_ok = crc8(payload_bytes) == crc_val
    return frame_id, crc_ok, bits


def make_base_frame(
    width: int,
    height: int,
    frame_id: int,
    total_frames: int,
    flash: bool = False,
    event_ids: list[int] | None = None,
) -> np.ndarray:
    frame = np.zeros((height, width, 3), dtype=np.uint8)
    yy = np.linspace(0, 255, height, dtype=np.uint8)
    frame[:, :, 0] = yy[:, None]
    frame[:, :, 1] = 64
    frame[:, :, 2] = 128
    bar_len = int(width * (frame_id + 1) / max(1, total_frames))
    frame[height - 20 : height - 5, 5 : 5 + bar_len, :] = 200
    if total_frames > 1:
        cx = int((frame_id / (total_frames - 1)) * (width - 40)) + 20
    else:
        cx = width // 2
    cy = height // 2 + int(20 * np.sin(frame_id * 0.3))
    for dy in range(-8, 9):
        for dx in range(-8, 9):
            if dx * dx + dy * dy <= 64:
                y = cy + dy
                x = cx + dx
                if 0 <= y < height and 0 <= x < width:
                    frame[y, x, :] = (255, 255, 0)
    frame = encode_frame_id_into_array(frame, frame_id)
    if flash:
        frame[:] = 255
        frame = encode_frame_id_into_array(frame, frame_id)
    return frame


def frame_times_cfr(num_frames: int, fps: Fraction) -> list[Fraction]:
    return [Fraction(n, 1) / fps for n in range(num_frames)]


def build_vfr_durations(num_frames: int, schedule_ms: list[int]) -> list[Fraction]:
    out: list[Fraction] = []
    for i in range(num_frames - 1):
        out.append(Fraction(schedule_ms[i % len(schedule_ms)], 1000))
    return out


def vfr_presentation_times(num_frames: int, schedule_ms: list[int]) -> list[Fraction]:
    times = [Fraction(0, 1)]
    dur = build_vfr_durations(num_frames, schedule_ms)
    t = Fraction(0, 1)
    for d in dur:
        t = t + d
        times.append(t)
    return times[:num_frames]


def _ensure_parent(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)


def encode_cfr_video(
    frames: Iterable[np.ndarray],
    path: Path,
    fps: Fraction,
    codec: str = "libx264",
    crf: int | None = 18,
    pix_fmt: str = "yuv420p",
    pts_offset: int = 0,
    max_b_frames: int = 0,
) -> None:
    _require_av()
    _ensure_parent(path)
    frames = list(frames)
    if not frames:
        raise ValueError("no frames")
    h, w = frames[0].shape[:2]
    container = av.open(str(path), mode="w")
    container.flags |= 0x0400
    stream = container.add_stream(codec, rate=Fraction(fps))
    stream.width = w
    stream.height = h
    stream.pix_fmt = pix_fmt
    stream.codec_context.flags |= av.codec.context.Flags.bitexact
    stream.codec_context.time_base = Fraction(1, 1) / fps
    stream.codec_context.max_b_frames = max_b_frames
    stream.codec_context.thread_count = 2
    stream.time_base = Fraction(1, 1) / fps
    if codec in ("libx264", "libx265") and crf is not None:
        stream.options = {"crf": str(crf), "preset": "medium", "bf": str(max_b_frames)}
    for i, arr in enumerate(frames):
        vf = av.VideoFrame.from_ndarray(arr.astype(np.uint8), format="rgb24")
        vf = vf.reformat(width=w, height=h, format=pix_fmt)
        vf.pts = int(i + pts_offset)
        for pkt in stream.encode(vf):
            container.mux(pkt)
    for pkt in stream.encode():
        container.mux(pkt)
    container.close()


def encode_vfr_video(
    frames: Iterable[np.ndarray],
    pts_list: list[int],
    path: Path,
    time_base: Fraction,
    codec: str = "libx264",
    crf: int | None = 18,
    pix_fmt: str = "yuv420p",
) -> None:
    _require_av()
    _ensure_parent(path)
    frames = list(frames)
    if len(frames) != len(pts_list):
        raise ValueError("frames and pts length mismatch")
    if not frames:
        raise ValueError("no frames")
    h, w = frames[0].shape[:2]
    container = av.open(str(path), mode="w")
    container.flags |= 0x0400
    stream = container.add_stream(codec)
    stream.width = w
    stream.height = h
    stream.pix_fmt = pix_fmt
    stream.codec_context.flags |= av.codec.context.Flags.bitexact
    # PyAV encodes in codec_context.time_base, then rescales packets to the
    # stream/muxer time base. Setting only stream.time_base silently interprets
    # input PTS in the codec default (1/24 for libx264), corrupting VFR time.
    stream.codec_context.time_base = time_base
    stream.codec_context.max_b_frames = 0
    stream.codec_context.thread_count = 2
    stream.time_base = time_base
    if codec in ("libx264", "libx265") and crf is not None:
        stream.options = {"crf": str(crf), "preset": "medium", "bf": "0"}
    for arr, pts in zip(frames, pts_list, strict=False):
        vf = av.VideoFrame.from_ndarray(arr.astype(np.uint8), format="rgb24")
        vf = vf.reformat(width=w, height=h, format=pix_fmt)
        vf.pts = int(pts)
        for pkt in stream.encode(vf):
            container.mux(pkt)
    for pkt in stream.encode():
        container.mux(pkt)
    container.close()


def encode_lossless_video(
    frames: Iterable[np.ndarray],
    path: Path,
    fps: Fraction | None = None,
    pts_list: list[int] | None = None,
    time_base: Fraction | None = None,
) -> None:
    _require_av()
    _ensure_parent(path)
    frames = list(frames)
    if not frames:
        raise ValueError("no frames")
    if pts_list is not None and len(frames) != len(pts_list):
        raise ValueError("frames and pts length mismatch")
    h, w = frames[0].shape[:2]
    container = av.open(str(path), mode="w")
    container.flags |= 0x0400
    if pts_list is None:
        if fps is None:
            raise ValueError("fps is required without explicit PTS")
        stream = container.add_stream("ffv1", rate=Fraction(fps))
        encode_tb = Fraction(1, 1) / fps
    else:
        if time_base is None:
            raise ValueError("time_base is required with explicit PTS")
        stream = container.add_stream("ffv1")
        encode_tb = time_base
    stream.width = w
    stream.height = h
    stream.pix_fmt = "bgr0"
    stream.codec_context.flags |= av.codec.context.Flags.bitexact
    stream.codec_context.time_base = encode_tb
    stream.codec_context.max_b_frames = 0
    stream.codec_context.thread_count = 2
    stream.time_base = encode_tb
    for i, arr in enumerate(frames):
        vf = av.VideoFrame.from_ndarray(arr.astype(np.uint8), format="rgb24")
        vf = vf.reformat(width=w, height=h, format="bgr0")
        vf.pts = i if pts_list is None else int(pts_list[i])
        for pkt in stream.encode(vf):
            container.mux(pkt)
    for pkt in stream.encode():
        container.mux(pkt)
    container.close()


def decode_video(path: Path) -> list[tuple[int | None, np.ndarray]]:
    _require_av()
    out: list[tuple[int | None, np.ndarray]] = []
    with av.open(str(path)) as container:
        if container.streams.video:
            container.streams.video[0].codec_context.thread_count = 2
        for frame in container.decode(video=0):
            arr = frame.to_ndarray(format="rgb24")
            out.append((frame.pts, arr))
    return out


def decode_video_timeline(path: Path) -> dict:
    """Decode presentation order and retain integer PTS plus rational time."""
    _require_av()
    frames: list[dict] = []
    with av.open(str(path)) as container:
        stream = container.streams.video[0]
        stream.codec_context.thread_count = 2
        stream_tb = Fraction(stream.time_base)
        for frame in container.decode(stream):
            arr = frame.to_ndarray(format="rgb24")
            frame_id, crc_ok, _ = decode_frame_id_from_array(arr)
            frame_tb = Fraction(frame.time_base or stream_tb)
            pts = frame.pts
            frames.append(
                {
                    "pts": pts,
                    "time_base": str(frame_tb),
                    "presentation_time_s": None
                    if pts is None
                    else str(Fraction(pts, 1) * frame_tb),
                    "frame_id": frame_id,
                    "crc_ok": crc_ok,
                    "pict_type": str(frame.pict_type),
                    "array": arr,
                }
            )
    try:
        codec_time_base = str(Fraction(stream.codec_context.time_base))
    except (AttributeError, RuntimeError):
        codec_time_base = None
    return {
        "stream_time_base": str(stream_tb),
        "codec_time_base": codec_time_base,
        "frames": frames,
    }


def ffprobe_stream_info(path: Path, timeout: float = 60.0) -> dict:
    import json

    result = subprocess.run(
        [
            "ffprobe",
            "-threads",
            "2",
            "-v",
            "error",
            "-show_streams",
            "-show_format",
            "-of",
            "json",
            str(path),
        ],
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(f"ffprobe failed: {result.stderr.strip()}")
    return json.loads(result.stdout)


def ffprobe_packets(path: Path, timeout: float = 60.0) -> list[dict]:
    import json

    result = subprocess.run(
        [
            "ffprobe",
            "-threads",
            "2",
            "-v",
            "error",
            "-show_packets",
            "-of",
            "json",
            str(path),
        ],
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(f"ffprobe failed: {result.stderr.strip()}")
    data = json.loads(result.stdout)
    return data.get("packets", [])


def ffprobe_frames(path: Path, timeout: float = 60.0) -> list[dict]:
    import json

    result = subprocess.run(
        [
            "ffprobe",
            "-threads",
            "2",
            "-v",
            "error",
            "-show_frames",
            "-of",
            "json",
            str(path),
        ],
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(f"ffprobe failed: {result.stderr.strip()}")
    data = json.loads(result.stdout)
    return data.get("frames", [])


def has_b_frames(path: Path) -> bool:
    frames = ffprobe_frames(path)
    return any(f.get("pict_type") == "B" for f in frames)


def corrupt_file(src: Path, dst: Path, mode: str) -> None:
    data = src.read_bytes()
    if mode == "truncated":
        cut = max(1, len(data) // 3)
        dst.write_bytes(data[: len(data) - cut])
    elif mode == "invalid":
        dst.write_bytes(bytes((i * 37 + 13) % 256 for i in range(min(len(data), 1024))))
    elif mode == "partial":
        arr = bytearray(data)
        mid = len(arr) // 2
        for i in range(mid, min(mid + 64, len(arr))):
            arr[i] ^= 0xFF
        dst.write_bytes(bytes(arr))
    else:
        raise ValueError(f"unknown corruption mode: {mode}")


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()
