"""Basic tests for scripts/qa.py orchestration."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "qa.py"
PYTHON = sys.executable


def test_qa_all_skips_passes(tmp_path: Path) -> None:
    result = subprocess.run(
        [
            PYTHON,
            str(SCRIPT),
            "--repo",
            str(tmp_path),
            "--skip-sync",
            "--skip-ruff",
            "--skip-tests",
            "--skip-privacy",
        ],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    assert data["status"] == "PASS"


def test_qa_propagates_failed_privacy_check(tmp_path: Path) -> None:
    bad = "/home/" + "bob" + "/secret"
    (tmp_path / "secret.txt").write_text("token " + bad + "\n", encoding="utf-8")
    result = subprocess.run(
        [
            PYTHON,
            str(SCRIPT),
            "--repo",
            str(tmp_path),
            "--skip-sync",
            "--skip-ruff",
            "--skip-tests",
        ],
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 1, result.stderr
    data = json.loads(result.stdout)
    assert data["status"] == "FAIL"
    assert "privacy audit failed" in data["errors"]


def test_qa_timeout_handling() -> None:
    import importlib.util

    spec = importlib.util.spec_from_file_location("qa_module", SCRIPT)
    assert spec is not None and spec.loader is not None
    qa_module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(qa_module)
    result = qa_module._run(["sleep", "5"], Path("."), timeout=1)
    assert result["passed"] is False
    assert result["timeout"] is True
    assert result["returncode"] == 127 or result["returncode"] != 0
