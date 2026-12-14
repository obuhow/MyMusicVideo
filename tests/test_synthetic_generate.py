from __future__ import annotations

from pathlib import Path

from mymusicvideo.synthetic import generate


def test_generate_smoke(tmp_path: Path):
    fixtures = generate.generate(tmp_path, family="all", seed=42, profile="smoke")
    # F04_editlist is emitted even when its controlled semantics are UNSUPPORTED.
    assert len(fixtures) == 43
    assert (tmp_path / "manifest.json").exists()
    assert not [fx for fx in fixtures if fx["validation_status"] == "INVALID"]
    families = {fx["fixture_id"][:3] for fx in fixtures}
    expected = (
        {f"F{i:02d}" for i in range(1, 9)}
        | {f"A{i:02d}" for i in range(1, 9)}
        | {f"P{i:02d}" for i in range(1, 7)}
    )
    assert expected <= families


def test_generate_single_family(tmp_path: Path):
    fixtures = generate.generate(tmp_path, family="timeline", seed=42, profile="smoke")
    assert all(f["family"] == "F" for f in fixtures)
