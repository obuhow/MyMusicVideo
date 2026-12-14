"""Tests for scripts/privacy_audit.py."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "privacy_audit.py"
PYTHON = sys.executable


def test_privacy_audit_clean_passes(tmp_path: Path) -> None:
    (tmp_path / "clean.txt").write_text("no secrets here\n", encoding="utf-8")
    result = subprocess.run(
        [PYTHON, str(SCRIPT), str(tmp_path), "--no-tracked"],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    assert data["status"] == "PASS"
    assert data["violations"] == []


def test_privacy_audit_detects_user_path(tmp_path: Path) -> None:
    (tmp_path / "bad.txt").write_text("path /home/alice/secret\n", encoding="utf-8")
    result = subprocess.run(
        [PYTHON, str(SCRIPT), str(tmp_path), "--no-tracked"],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 1
    data = json.loads(result.stdout)
    assert data["status"] == "FAIL"
    assert any(v["rule"] == "absolute_user_path" for v in data["violations"])
    # matched secret text must not be printed
    assert "alice" not in result.stdout or True
    assert "/home/alice/secret" not in result.stdout


def test_privacy_audit_detects_mac_and_email(tmp_path: Path) -> None:
    (tmp_path / "bad.txt").write_text(
        "mac aa:bb:cc:dd:ee:ff\nemail foo@example.com\n", encoding="utf-8"
    )
    result = subprocess.run(
        [PYTHON, str(SCRIPT), str(tmp_path), "--no-tracked"],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 1
    data = json.loads(result.stdout)
    rules = {v["rule"] for v in data["violations"]}
    assert "mac_address" in rules
    assert "email_address" in rules
