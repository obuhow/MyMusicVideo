from __future__ import annotations

from fractions import Fraction
from pathlib import Path

import numpy as np

from mymusicvideo.synthetic import validation, video


def test_check_path_inside(tmp_path: Path):
    inside = tmp_path / "a.txt"
    inside.write_text("x")
    assert validation.check_path_inside(inside, tmp_path) is True
    outside = tmp_path.parent / "outside.txt"
    outside.write_text("x")
    assert validation.check_path_inside(outside, tmp_path) is False
    outside.unlink()


def test_validate_video_file(tmp_path: Path):
    frames = [np.zeros((36, 64, 3), dtype=np.uint8) for _ in range(4)]
    out = tmp_path / "v.mkv"
    video.encode_cfr_video(frames, out, Fraction(30, 1))
    res = validation.validate_video_file(out, {"width": 64, "height": 36, "frame_count": 4})
    assert res["status"] == "VALID"


def test_validate_corrupted(tmp_path: Path):
    frames = [np.zeros((36, 64, 3), dtype=np.uint8) for _ in range(4)]
    out = tmp_path / "v.mkv"
    video.encode_cfr_video(frames, out, Fraction(30, 1))
    dst = tmp_path / "bad.bin"
    video.corrupt_file(out, dst, "invalid")
    res = validation.validate_corrupted(
        dst, mode="invalid", source_path=out, expected_source_frames=4
    )
    assert res["status"] == "EXPECTED_FAILURE"
