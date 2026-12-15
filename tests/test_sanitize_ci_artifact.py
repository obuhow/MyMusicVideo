"""Tests for scripts/sanitize_ci_artifact.py."""

from __future__ import annotations

import importlib.util
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "scripts" / "sanitize_ci_artifact.py"


def load_module():
    spec = importlib.util.spec_from_file_location("sanitize_ci_artifact", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


sanitizer = load_module()


def test_sanitize_text_removes_prohibited_values() -> None:
    raw_values = {
        "hostname": "runner-1",
        "home": "/home/" + "alice/project",
        "runtime": "/run/user/" + "1000",
        "bus": "unix:path=" + "/run/user/1000/bus",
        "cgroup": "/sys" + "/fs/cgroup/work",
        "device": "/dev/" + "nvme0n1",
        "mac": "aa:bb:" + "cc:dd:ee:ff",
        "email": "foo@" + "example.com",
        "user": "user-" + "1000",
        "host": "app-" + "ai",
    }
    text = "\n".join(
        [
            'hostname="runner-1"',
            "home " + raw_values["home"],
            "runtime " + raw_values["runtime"],
            "bus " + raw_values["bus"],
            "cgroup " + raw_values["cgroup"],
            "device " + raw_values["device"],
            "mac " + raw_values["mac"],
            "email " + raw_values["email"],
            "ids " + raw_values["user"] + " " + raw_values["host"],
        ]
    )
    cleaned = sanitizer.sanitize_text(text)
    for label, raw in raw_values.items():
        assert raw not in cleaned, label
    assert 'hostname="redacted"' in cleaned


def test_sanitize_text_preserves_measurements_and_relative_paths() -> None:
    text = "tests=123 failures=0 time=1.234s sha256=abc media/F02_vfr.mkv"
    assert sanitizer.sanitize_text(text) == text


def test_cli_sanitizes_files_and_skips_missing(tmp_path, capsys) -> None:
    artifact = tmp_path / "junit.xml"
    artifact.write_text("home " + "/home/" + "alice/x\n", encoding="utf-8")
    missing = tmp_path / "missing.xml"

    assert sanitizer.main(["--path", str(artifact), "--path", str(missing)]) == 0
    cleaned = artifact.read_text(encoding="utf-8")
    assert "/home/" + "alice" not in cleaned
    assert not missing.exists()
    output = capsys.readouterr().out
    assert "sanitized files: 1; missing files skipped: 1" in output
    assert str(tmp_path) not in output
