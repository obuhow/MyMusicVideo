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
