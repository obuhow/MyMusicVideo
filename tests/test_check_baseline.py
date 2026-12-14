"""Tests for scripts/check_baseline.py."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "check_baseline.py"
PYTHON = sys.executable


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True)


def _make_repo(tmp_path: Path) -> tuple[Path, str]:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.email", "test@example.com")
    _git(repo, "config", "user.name", "Test")
    (repo / "file.txt").write_text("hello\n", encoding="utf-8")
    _git(repo, "add", "file.txt")
    _git(repo, "commit", "-q", "-m", "init")
    sha = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True, check=True
    ).stdout.strip()
    _git(repo, "branch", "-M", "main")
    return repo, sha


def test_check_baseline_success(tmp_path: Path) -> None:
    repo, sha = _make_repo(tmp_path)
    result = subprocess.run(
        [PYTHON, str(SCRIPT), "--repo", str(repo), "--expected-sha", sha, "--branch", "main"],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    assert data["status"] == "PASS"


def test_check_baseline_dirty_tree_fails(tmp_path: Path) -> None:
    repo, sha = _make_repo(tmp_path)
    (repo / "file.txt").write_text("changed\n", encoding="utf-8")
    result = subprocess.run(
        [PYTHON, str(SCRIPT), "--repo", str(repo), "--expected-sha", sha, "--branch", "main"],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 1
    data = json.loads(result.stdout)
    assert data["status"] == "FAIL"
    assert any("clean" in e or "uncommitted" in e for e in data["errors"])


def test_check_baseline_wrong_sha_fails(tmp_path: Path) -> None:
    repo, _ = _make_repo(tmp_path)
    result = subprocess.run(
        [
            PYTHON,
            str(SCRIPT),
            "--repo",
            str(repo),
            "--expected-sha",
            "0" * 40,
            "--branch",
            "main",
        ],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 1
    data = json.loads(result.stdout)
    assert data["status"] == "FAIL"
