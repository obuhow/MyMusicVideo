"""Smoke tests for the environment diagnostics module.

Tests never change the system environment. External commands and package
metadata are mocked for negative scenarios.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from importlib import metadata
from pathlib import Path
from unittest import mock

import pytest

import mymusicvideo
from mymusicvideo import environment

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_package_imports() -> None:
    assert mymusicvideo.__version__ == "0.1.0"
    assert environment.SCHEMA_VERSION == 1


def test_cli_prints_valid_json() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "mymusicvideo.environment"],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        check=True,
    )
    report = json.loads(result.stdout)
    assert isinstance(report, dict)


def test_report_has_required_fields() -> None:
    report = environment.collect_environment(PROJECT_ROOT)

    assert report["schema_version"] == 1
    assert set(report) >= {
        "python",
        "platform",
        "libraries",
        "tools",
        "memory",
        "disk",
    }
    assert report["python"]["version"].startswith("3.10.")
    assert report["platform"]["system"]
    assert report["platform"]["machine"]

    for name in environment.REQUIRED_LIBRARIES:
        assert name in report["libraries"]
        assert report["libraries"][name]["installed"] is True
        assert report["libraries"][name]["version"]

    assert report["tools"]["ffmpeg"]["available"] is True
    assert report["tools"]["ffprobe"]["available"] is True

    assert isinstance(report["memory"]["total_bytes"], int)
    assert isinstance(report["memory"]["available_bytes"], int)
    assert 0 < report["memory"]["available_bytes"] <= report["memory"]["total_bytes"]

    assert report["disk"]["total_bytes"] > 0
    assert report["disk"]["free_bytes"] >= 0


def test_report_is_json_serialisable() -> None:
    payload = environment.render_report(environment.collect_environment(PROJECT_ROOT))
    decoded = json.loads(payload)
    assert decoded["tools"]["ffmpeg"]["status"] in {"ok", "missing", "timeout", "error"}


def test_missing_ffmpeg_is_reported_without_exception() -> None:
    with mock.patch.object(subprocess, "run", side_effect=FileNotFoundError):
        tool = environment.probe_tool("ffmpeg")

    assert tool == {
        "available": False,
        "status": "missing",
        "version": None,
        "error": "not found",
    }


def test_missing_ffmpeg_does_not_break_report() -> None:
    def fake_run(command, **kwargs):
        if command[0] == "ffmpeg":
            raise FileNotFoundError
        return subprocess.CompletedProcess(
            command, 0, stdout="ffprobe version 9.9.9\n", stderr=""
        )

    with mock.patch.object(subprocess, "run", side_effect=fake_run):
        report = environment.collect_environment(PROJECT_ROOT)

    assert report["tools"]["ffmpeg"]["available"] is False
    assert report["tools"]["ffmpeg"]["status"] == "missing"
    assert report["tools"]["ffprobe"]["version"] == "9.9.9"
    json.dumps(report)


def test_probe_timeout_is_reported() -> None:
    with mock.patch.object(
        subprocess,
        "run",
        side_effect=subprocess.TimeoutExpired(cmd="ffmpeg", timeout=5.0),
    ):
        tool = environment.probe_tool("ffmpeg", timeout=5.0)

    assert tool["available"] is False
    assert tool["status"] == "timeout"
    assert "5s" in tool["error"]


def test_nonzero_exit_code_is_reported() -> None:
    completed = subprocess.CompletedProcess(
        ["ffmpeg", "-version"], 1, stdout="", stderr="boom"
    )
    with mock.patch.object(subprocess, "run", return_value=completed):
        tool = environment.probe_tool("ffmpeg")

    assert tool["available"] is False
    assert tool["status"] == "error"
    assert tool["returncode"] == 1
    assert "boom" not in tool["error"]


def test_library_version_is_read_from_metadata() -> None:
    with mock.patch.object(metadata, "version", return_value="1.2.3"):
        info = environment.library_info("numpy")

    assert info == {"installed": True, "version": "1.2.3"}


def test_missing_library_is_reported() -> None:
    with mock.patch.object(
        metadata,
        "version",
        side_effect=metadata.PackageNotFoundError("not-installed"),
    ):
        info = environment.library_info("not-installed")

    assert info == {"installed": False, "version": None}


def test_report_contains_no_secrets_or_identity() -> None:
    report = environment.collect_environment(PROJECT_ROOT)
    serialised = environment.render_report(report)

    forbidden_keys = {"env", "environ", "user", "username", "hostname", "token", "password"}
    for key in _walk_keys(report):
        assert key.lower() not in forbidden_keys

    for value in os.environ.values():
        if len(value) >= 8:
            assert value not in serialised

    home = os.path.expanduser("~")
    assert home not in serialised
    assert os.uname().nodename not in serialised


def _walk_keys(node: object) -> list[str]:
    keys: list[str] = []
    if isinstance(node, dict):
        for key, value in node.items():
            keys.append(str(key))
            keys.extend(_walk_keys(value))
    elif isinstance(node, list):
        for item in node:
            keys.extend(_walk_keys(item))
    return keys


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("ffmpeg version 4.4.2-0ubuntu0.22.04.1 Copyright (c) 2000-2021", "4.4.2-0ubuntu0.22.04.1"),
        ("ffprobe version 6.0 Copyright (c) 2007-2023", "6.0"),
    ],
)
def test_tool_version_parsing(line: str, expected: str) -> None:
    completed = subprocess.CompletedProcess(["tool", "-version"], 0, stdout=line + "\n", stderr="")
    with mock.patch.object(subprocess, "run", return_value=completed):
        assert environment.probe_tool("tool")["version"] == expected
