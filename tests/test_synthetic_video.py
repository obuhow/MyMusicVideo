from __future__ import annotations

from fractions import Fraction
from pathlib import Path

import numpy as np

from mymusicvideo.synthetic import video


def test_crc8():
    assert isinstance(video.crc8(b"abc"), int)


def test_encode_decode_frame_id():
    frame = np.zeros((64, 64, 3), dtype=np.uint8)
    enc = video.encode_frame_id_into_array(frame, 42)
    fid, crc_ok, bits = video.decode_frame_id_from_array(enc)
    assert fid == 42
    assert crc_ok is True


def test_frame_times_cfr_exact():
    times = video.frame_times_cfr(5, Fraction(30000, 1001))
    assert times[1] == Fraction(1001, 30000)


def test_vfr_presentation_times():
    times = video.vfr_presentation_times(4, [20, 40])
    assert len(times) == 4
    assert times[0] == 0


def test_corrupt_file_invalid_deterministic(tmp_path: Path):
    src = tmp_path / "src.bin"
    src.write_bytes(b"hello world" * 10)
    dst1 = tmp_path / "d1.bin"
    dst2 = tmp_path / "d2.bin"
    video.corrupt_file(src, dst1, "invalid")
    video.corrupt_file(src, dst2, "invalid")
    assert dst1.read_bytes() == dst2.read_bytes()


def test_encode_cfr_video_roundtrip(tmp_path: Path):
    frames = [np.zeros((36, 64, 3), dtype=np.uint8) for _ in range(4)]
    out = tmp_path / "v.mkv"
    video.encode_cfr_video(frames, out, Fraction(30, 1))
    dec = video.decode_video(out)
    assert len(dec) == 4
