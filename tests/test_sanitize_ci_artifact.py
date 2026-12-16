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


def test_sanitize_text_preserves_measurements_and_relative_paths() -> None:
    text = "tests=123 failures=0 time=1.234s sha256=abc media/F02_vfr.mkv"
    assert sanitizer.sanitize_text(text) == text


def test_cli_sanitizes_files_and_skips_missing(tmp_path, capsys) -> None:
    artifact = tmp_path / "junit.xml"
    artifact.write_text(
        '<testsuite tests="1"><testcase name="x"><failure message="home '
        + "/home/"
        + 'alice/x"/></testcase></testsuite>',
        encoding="utf-8",
    )
    missing = tmp_path / "missing.xml"

    assert sanitizer.main(["--path", str(artifact), "--path", str(missing)]) == 1
    cleaned = artifact.read_text(encoding="utf-8")
    assert "/home/" + "alice" not in cleaned
    assert not missing.exists()
    import xml.etree.ElementTree as ET
    assert ET.parse(artifact).getroot().get("tests") == "1"
    output = capsys.readouterr().out
    assert "processed: 1; rejected: 1" in output
    assert str(tmp_path) not in output


def test_junit_sanitizer_rejects_malformed_xml(tmp_path: Path) -> None:
    artifact = tmp_path / "bad.xml"
    artifact.write_text("<testsuite", encoding="utf-8")
    assert sanitizer.sanitize_file(artifact) is False


def test_junit_sanitizer_rejects_document_type_declarations(tmp_path: Path) -> None:
    artifact = tmp_path / "unsafe.xml"
    artifact.write_text(
        '<!DOCTYPE testsuite [<!ENTITY detail "private">]>'
        '<testsuite tests="0" failures="0" errors="0" skipped="0"/>',
        encoding="utf-8",
    )
    assert sanitizer.sanitize_file(artifact) is False


def test_junit_sanitizer_preserves_counts_and_failure_status(tmp_path: Path) -> None:
    import xml.etree.ElementTree as ET

    artifact = tmp_path / "junit.xml"
    artifact.write_text(
        '<testsuite tests="2" failures="1"><testcase name="ok"/>'
        '<testcase name="bad"><failure message="private detail"/></testcase></testsuite>',
        encoding="utf-8",
    )
    assert sanitizer.sanitize_file(artifact)
    suite = ET.parse(artifact).getroot()
    assert (suite.get("tests"), suite.get("failures")) == ("2", "1")
    assert len(suite.findall(".//failure")) == 1
    assert "private detail" not in artifact.read_text(encoding="utf-8")


def test_junit_sanitizer_removes_free_form_output_and_keeps_result_semantics(
    tmp_path: Path,
) -> None:
    import xml.etree.ElementTree as ET

    artifact = tmp_path / "junit.xml"
    artifact.write_text(
        '<?xml version="1.0" encoding="utf-8"?>'
        '<testsuites tests="3" failures="1" errors="0" skipped="1">'
        '<testsuite tests="3" failures="1" errors="0" skipped="1" time="0.3" '
        'hostname="qa-runner-42">'
        '<properties><property name="uid" value="4242"/></properties>'
        '<testcase classname="suite" name="ok" time="0.1"/>'
        '<testcase classname="suite" name="bad" time="0.1">'
        '<failure message="private detail">bus unix:path=/run/user/4242/bus</failure>'
        '<system-out>PID=91 /run/user/4242</system-out></testcase>'
        '<testcase classname="suite" name="skip" time="0.1">'
        '<skipped message="private reason">UID=4242</skipped></testcase>'
        '</testsuite></testsuites>',
        encoding="utf-8",
    )

    assert sanitizer.sanitize_file(artifact)
    content = artifact.read_text(encoding="utf-8")
    if "hostname=" in content or "qa-runner-42" in content:
        raise AssertionError("sanitized JUnit contains a runner identifier")
    suite = ET.fromstring(content).find("testsuite")
    assert suite is not None
    assert (suite.get("tests"), suite.get("failures"), suite.get("skipped")) == (
        "3",
        "1",
        "1",
    )
    cases = list(suite.iter("testcase"))
    assert len(cases) == 3
    assert [case.get("name") for case in cases] == ["ok", "bad", "skip"]
    assert [case.find("failure") is not None for case in cases] == [False, True, False]
    assert [case.find("skipped") is not None for case in cases] == [False, False, True]
    assert not suite.findall(".//system-out")
    assert not suite.findall(".//properties")
    for prohibited in ("4242", "91", "/run/user/", "unix:path", "private detail"):
        assert prohibited not in content
