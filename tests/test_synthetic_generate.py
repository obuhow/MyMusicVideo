from __future__ import annotations

from pathlib import Path

from mymusicvideo.synthetic import generate


def test_generate_smoke(tmp_path: Path):
    fixtures = generate.generate(tmp_path, family="all", seed=42, profile="smoke")
    assert len(fixtures) == 42
    assert (tmp_path / "manifest.json").exists()


def test_generate_single_family(tmp_path: Path):
    fixtures = generate.generate(tmp_path, family="timeline", seed=42, profile="smoke")
    assert all(f["family"] == "F" for f in fixtures)
