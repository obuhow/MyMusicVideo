from __future__ import annotations

import json
from pathlib import Path

from mymusicvideo.synthetic import schema


def test_validation_status_values():
    assert schema.ValidationStatus.VALID.value == "VALID"
    vals = {s.value for s in schema.ValidationStatus}
    assert vals >= {"VALID", "INVALID", "UNSUPPORTED", "EXPECTED_FAILURE"}


def test_sha256_file(tmp_path: Path):
    p = tmp_path / "a.txt"
    p.write_text("abc")
    assert len(schema.sha256_file(p)) == 64


def test_write_json(tmp_path: Path):
    p = tmp_path / "x.json"
    schema.write_json(p, {"a": 1})
    assert json.loads(p.read_text()) == {"a": 1}


def test_safe_relative_ok(tmp_path: Path):
    p = tmp_path / "sub" / "f.txt"
    p.parent.mkdir()
    p.write_text("x")
    assert schema.safe_relative(p, tmp_path) == str(p.resolve().relative_to(tmp_path.resolve()))


def test_safe_relative_escape(tmp_path: Path):
    import pytest

    outside = tmp_path.parent / "outside.txt"
    outside.write_text("x")
    with pytest.raises(ValueError):
        schema.safe_relative(outside, tmp_path)
    outside.unlink()
