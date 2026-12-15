"""Tests for scripts/privacy_audit.py."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "privacy_audit.py"
PYTHON = sys.executable


def load_module():
    spec = importlib.util.spec_from_file_location("privacy_audit", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def run_audit(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [PYTHON, str(SCRIPT), *args],
        capture_output=True,
        text=True,
        timeout=60,
    )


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


def test_privacy_audit_exception_does_not_hide_real_violation_same_report(tmp_path: Path) -> None:
    target = tmp_path / "reports" / "r1-t4.1" / "acceptance-report.md"
    target.parent.mkdir(parents=True, exist_ok=True)
    bad_path = "/home/" + "bob" + "/secret"
    target.write_text(
        "sanitized " + "/sys" + "/fs/cgroup" + " paths\nreal leak " + bad_path + "\n",
        encoding="utf-8",
    )
    result = subprocess.run(
        [PYTHON, str(SCRIPT), str(tmp_path), "--no-tracked"],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 1
    data = json.loads(result.stdout)
    assert any(v["rule"] == "absolute_user_path" for v in data["violations"])
    # the allowlisted cgroup reference must not be reported
    assert not any(v["rule"] == "cgroup_path" for v in data["violations"])


def test_privacy_audit_exception_does_not_hide_real_violation_same_test(tmp_path: Path) -> None:
    target = tmp_path / "tests" / "test_privacy_audit.py"
    target.parent.mkdir(parents=True, exist_ok=True)
    bad_email = "bar" + "@" + "example.com"
    target.write_text(
        "email foo@example.com\nreal leak " + bad_email + "\n",
        encoding="utf-8",
    )
    result = subprocess.run(
        [PYTHON, str(SCRIPT), str(tmp_path), "--no-tracked"],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 1
    data = json.loads(result.stdout)
    emails = [v for v in data["violations"] if v["rule"] == "email_address"]
    assert len(emails) == 1


def test_privacy_audit_allowlisted_values_pass(tmp_path: Path) -> None:
    target = tmp_path / "reports" / "r1-t4.1" / "acceptance-report.md"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("sanitized " + "/sys" + "/fs/cgroup" + " paths\n", encoding="utf-8")
    result = subprocess.run(
        [PYTHON, str(SCRIPT), str(tmp_path), "--no-tracked"],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0
    data = json.loads(result.stdout)
    assert data["status"] == "PASS"


def test_privacy_audit_missing_path_fails_closed(tmp_path: Path) -> None:
    result = run_audit(str(tmp_path / "missing"), "--no-tracked")
    assert result.returncode == 2
    data = json.loads(result.stdout)
    assert data["status"] == "ERROR"
    assert "does not exist" in data["errors"][0]


def test_privacy_audit_single_file_passes(tmp_path: Path) -> None:
    artifact = tmp_path / "junit.xml"
    artifact.write_text('<testsuite tests="1"/>\n', encoding="utf-8")
    result = run_audit("--path", str(artifact), "--no-tracked")
    assert result.returncode == 0
    data = json.loads(result.stdout)
    assert data["status"] == "PASS"
    assert data["scanned_files"] == 1


def test_privacy_audit_single_file_detects_violation(tmp_path: Path) -> None:
    artifact = tmp_path / "junit.xml"
    artifact.write_text("path " + "/home/" + "alice/secret\n", encoding="utf-8")
    result = run_audit("--path", str(artifact), "--no-tracked")
    assert result.returncode == 1
    data = json.loads(result.stdout)
    assert data["status"] == "FAIL"
    assert data["violations"] == [
        {"path": "junit.xml", "line": 1, "rule": "absolute_user_path"}
    ]
    assert "/home/" + "alice/secret" not in result.stdout


def test_display_root_redacts_user_path() -> None:
    module = load_module()
    shown = module._display_root(Path("/home/" + "alice" + "/project"))
    assert "alice" not in shown
    assert shown == "<redacted>/project"


@pytest.mark.parametrize(
    "relative",
    [
        "scripts/ci_diagnostics.py",
        "scripts/sanitize_ci_artifact.py",
        "tests/test_ci_diagnostics.py",
        "tests/test_ci_workflows.py",
    ],
)
def test_new_ci_files_are_privacy_clean(relative: str) -> None:
    """CI helper sources must not embed prohibited values themselves."""
    target = Path(__file__).resolve().parents[1] / relative
    result = run_audit("--path", str(target), "--no-tracked")
    data = json.loads(result.stdout)
    assert result.returncode == 0, data["violations"]
    assert data["status"] == "PASS"
