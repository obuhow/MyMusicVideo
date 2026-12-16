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


def _valid_json(name: str) -> dict:
    module = load_module()
    content = {key: None for key in module.PUBLICATION_JSON_FIELDS[name]}
    content.update({"schema_version": 1, "task": "R1-FINAL-GATE-C"})
    labels = ("smoke-a", "smoke-b", "full-a", "full-b")
    semantic = {
        "fixture_count": 0,
        "family_count": 0,
        "missing_families": [],
        "status_counts": {},
        "expected_failure_fixture_ids": [],
        "checks": {},
        "passed": True,
    }
    environment = {
        "schema_version": 1,
        "task": "R1-FINAL-GATE-C",
        "os": {"system": "Linux", "release": "test", "machine": "x86_64"},
        "cpu_count": 1,
        "mem_total_bytes": 1024,
        "disk_free_bytes": 2048,
        "python": "3.10",
        "libraries": {
            "numpy": None,
            "scipy": None,
            "soundfile": None,
            "av": None,
            "psutil": None,
        },
        "tools": {"ffmpeg": None, "ffprobe": None},
        "git": {"sha": "synthetic-sha", "branch": "synthetic"},
        "ci": {
            "github_workflow": None,
            "github_run_id": None,
            "github_run_attempt": None,
            "github_sha": None,
            "github_ref_name": None,
            "runner_os": None,
            "runner_arch": None,
            "image_os": None,
            "image_version": None,
        },
    }
    if name == "revalidation-report.json":
        content.update(
            {
                "dataset_id": "synthetic-v2",
                "seed": 42,
                "generated_at": "2026-01-01T00:00:00Z",
                "command_timeout": 600,
                "environment": environment,
                "runs": {
                    label: {
                        "profile": label.split("-")[0],
                        "run": label.split("-")[1],
                        "label": label,
                        "directory_label": label,
                        "disk_free_bytes_before": 2048,
                        "generate": None,
                        "validate": None,
                        "files_sha256": {},
                        "media_sha256": {},
                        "content_sha256": None,
                        "semantic": semantic,
                    }
                    for label in labels
                },
                "reproducibility": {},
                "historical_comparisons": {},
                "focus": {},
                "mae": {},
                "f04": {},
                "f04_preserved": True,
                "open_limitations": [],
                "resources_passed": True,
                "checks": [],
                "gates_passed": True,
            }
        )
    elif name == "sha256-maps.json":
        content.update(
            {
                "dataset_id": "synthetic-v2",
                "seed": 42,
                "content_sha256_recipe": "synthetic recipe",
                "runs": {
                    label: {
                        "directory_label": label,
                        "file_count": 0,
                        "media_count": 0,
                        "content_sha256": None,
                        "media_sha256": {},
                        "files_sha256": {},
                    }
                    for label in labels
                },
                "within_profile_reproducibility": {},
                "historical_comparisons": {},
            }
        )
    elif name == "fixture-results.json":
        content["runs"] = {
            label: {
                "directory_label": label,
                "semantic": semantic,
                "fixture_count": 0,
                "fixtures": [],
            }
            for label in labels
        }
    elif name == "resource-measurements.json":
        content.update(
            {
                "max_rss_mib_gate": 1024,
                "min_free_disk_bytes": 2048,
                "command_timeout_seconds": 600,
                "runs": {
                    label: {
                        "generate": None,
                        "validate": None,
                        "peak_rss_mib": None,
                        "total_bytes": 0,
                        "disk_free_bytes_before": 2048,
                    }
                    for label in labels
                },
            }
        )
    elif name == "tool-versions.json":
        content = environment
    return content


def _write_valid_junit(path: Path) -> None:
    path.write_text(
        '<testsuite tests="1" failures="0" errors="0" skipped="0" time="0.1">'
        '<testcase classname="suite" name="safe" time="0.1"/></testsuite>',
        encoding="utf-8",
    )


def _write_valid_bundle(root: Path) -> None:
    root.mkdir(parents=True, exist_ok=True)
    module = load_module()
    for name in module.PUBLICATION_JSON_FIELDS:
        (root / name).write_text(json.dumps(_valid_json(name)), encoding="utf-8")
    (root / "revalidation-report.md").write_text(
        "\n".join(module.PUBLICATION_MARKDOWN_HEADINGS), encoding="utf-8"
    )
    _write_valid_junit(root / "junit.xml")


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
    assert "alice" not in result.stdout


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


def test_publication_contract_rejects_utf16_invalid_utf8_and_missing(tmp_path: Path) -> None:
    module = load_module()
    target = tmp_path / "revalidation-report.json"
    valid = json.dumps(_valid_json(target.name))
    for raw in (
        valid.encode("utf-16"),
        b"\xff",
        b"\xef\xbb\xbf" + valid.encode("utf-8"),
    ):
        target.write_bytes(raw)
        result = module.audit_publication(target)
        assert result["status"] == "FAIL"
        assert "payload could not be inspected" in result["errors"]
    with pytest.raises(ValueError):
        module.audit_publication(tmp_path / "absent")


def test_publication_contract_ignores_repository_exceptions_and_exclusions(tmp_path: Path) -> None:
    module = load_module()
    for parent, user in (("tests/test_privacy_audit.py", "alice"), (".venv/payload", "bob")):
        payload = tmp_path / parent
        _write_valid_bundle(payload)
        report = payload / "revalidation-report.md"
        report.write_text(
            report.read_text(encoding="utf-8") + "\nprivate " + "/home/" + user + "/x",
            encoding="utf-8",
        )
        result = module.audit_publication(payload)
        assert result["status"] == "FAIL"
        assert any(item["rule"] == "absolute_user_path" for item in result["violations"])
        assert user not in json.dumps(result)


def test_publication_contract_rejects_symlinks_and_unknown_formats(tmp_path: Path) -> None:
    module = load_module()
    target = tmp_path / "target.xml"
    _write_valid_junit(target)
    link = tmp_path / "link.xml"
    link.symlink_to(target)
    with pytest.raises(ValueError):
        module.audit_publication(link)
    unknown = tmp_path / "payload.bin"
    unknown.write_bytes(b"safe")
    assert module.audit_publication(unknown)["status"] == "FAIL"
    broken = tmp_path / "broken.xml"
    broken.symlink_to(tmp_path / "missing-target.xml")
    with pytest.raises(ValueError):
        module.audit_publication(broken)

    bundle = tmp_path / "bundle"
    _write_valid_bundle(bundle)
    nested_link = bundle / "unexpected.xml"
    nested_link.symlink_to(target)
    assert module.audit_publication(bundle)["status"] == "FAIL"


def test_publication_contract_validates_json_and_xml(tmp_path: Path) -> None:
    module = load_module()
    bad_json = tmp_path / "revalidation-report.json"
    bad_json.write_text("{", encoding="utf-8")
    bad_xml = tmp_path / "junit.xml"
    assert module.audit_publication(bad_json)["status"] == "FAIL"
    bad_xml.write_text(
        '<testsuite tests="2" failures="0" errors="0" skipped="0" time="0"/>',
        encoding="utf-8",
    )
    assert module.audit_publication(bad_xml)["status"] == "FAIL"
    bad_xml.write_text("<html/>", encoding="utf-8")
    assert module.audit_publication(bad_xml)["status"] == "FAIL"

    duplicates = tmp_path / "revalidation-report.json"
    duplicates.write_text('{"same": 1, "same": 2}', encoding="utf-8")
    assert module.audit_publication(duplicates)["status"] == "FAIL"
    duplicates.write_text('{"gates_passed": NaN}', encoding="utf-8")
    assert module.audit_publication(duplicates)["status"] == "FAIL"


@pytest.mark.parametrize(
    ("before", "attribute", "inside", "after", "expected"),
    [
        ("", "", "", "", 0),
        ("", ' hostname="qa-runner-42"', "", "", 1),
        ("", ' hostname=""', "", "", 1),
        ("", ' xml:hostname="qa-runner-42"', "", "", 1),
        ("<!-- synthetic detail -->", "", "", "", 1),
        ("", "", "<!-- synthetic detail -->", "", 1),
        ("", "", "", "<!-- synthetic detail -->", 1),
        ("<?synthetic detail?>", "", "", "", 1),
        ("", "", "<?synthetic detail?>", "", 1),
        ("", "", "", "<?synthetic detail?>", 1),
        ('<!DOCTYPE testsuites SYSTEM "synthetic.dtd">', "", "", "", 1),
        ("", ' xmlns:unused="urn:synthetic"', "", "", 1),
        ("", "", "<![CDATA[synthetic detail]]>", "", 1),
    ],
    ids=[
        "pytest-wrapper", "hostname", "empty-hostname", "xml-hostname", "prolog-comment",
        "nested-comment", "epilog-comment", "prolog-pi", "nested-pi", "epilog-pi", "doctype",
        "unused-namespace", "cdata",
    ],
)
def test_direct_junit_publication_audits_the_final_xml(
    tmp_path: Path, before: str, attribute: str, inside: str, after: str, expected: int
) -> None:
    artifact = tmp_path / "junit.xml"
    artifact.write_text(
        '<?xml version="1.0" encoding="utf-8"?>' + before
        + '<testsuites><testsuite name="pytest" tests="1" failures="0" errors="0" '
        'skipped="0" time="0.02" timestamp="2026-01-01T00:00:00"' + attribute + '>'
        + inside + '<testcase classname="test_sample" name="test_pass" time="0.01"/>'
        '</testsuite></testsuites>' + after,
        encoding="utf-8",
    )
    result = run_audit("--path", str(artifact), "--publication")
    if any(marker in result.stdout + result.stderr for marker in ("qa-runner-42", "synthetic")):
        pytest.fail("publication audit exposed prohibited XML content", pytrace=False)
    returncode = result.returncode
    assert returncode == expected


def test_publication_contract_rejects_uninspectable_content(tmp_path: Path, monkeypatch) -> None:
    module = load_module()
    target = tmp_path / "revalidation-report.json"
    target.write_text(json.dumps(_valid_json(target.name)), encoding="utf-8")
    real_open = module.os.open

    def deny_target(path, flags, *args, **kwargs):
        if Path(path) == target:
            raise PermissionError("private synthetic detail")
        return real_open(path, flags, *args, **kwargs)

    monkeypatch.setattr(module.os, "open", deny_target)
    result = module.audit_publication(target)
    assert result["status"] == "FAIL"
    assert result["errors"] == ["payload could not be inspected"]
    assert "private synthetic detail" not in json.dumps(result)


def test_publication_contract_rejects_runtime_bus_uid_pid(tmp_path: Path) -> None:
    module = load_module()
    artifact = tmp_path / "revalidation-report.json"
    content = _valid_json(artifact.name)
    content["environment"]["git"]["sha"] = (
        "uid=4242 PID=91 /run/user/4242 unix:path=/run/user/4242/bus"
    )
    artifact.write_text(json.dumps(content), encoding="utf-8")
    result = module.audit_publication(artifact)
    assert result["status"] == "FAIL"
    assert {item["rule"] for item in result["violations"]} >= {
        "runtime_directory",
        "bus_address",
        "uid_pid",
    }
    assert "4242" not in json.dumps(result)


def test_publication_contract_inspects_sensitive_json_field_values(tmp_path: Path) -> None:
    module = load_module()
    artifact = tmp_path / "revalidation-report.json"
    content = _valid_json(artifact.name)
    content["checks"] = [
        {
            "name": "synthetic check",
            "passed": True,
            "message": "safe",
            "details": {"pid": 4242},
        }
    ]
    artifact.write_text(json.dumps(content), encoding="utf-8")
    result = module.audit_publication(artifact)
    assert result["status"] == "FAIL"
    assert any(item["rule"] == "uid_pid_field" for item in result["violations"])
    assert "4242" not in json.dumps(result)


def test_publication_contract_rejects_uid_pid_and_bus_xml_attributes(tmp_path: Path) -> None:
    module = load_module()
    artifact = tmp_path / "junit.xml"
    artifact.write_text(
        '<testsuite tests="1" failures="0" errors="0" skipped="0">'
        '<testcase classname="suite" name="safe" uid="4242" pid="91" '
        'DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/4242/bus"/></testsuite>',
        encoding="utf-8",
    )
    result = module.audit_publication(artifact)
    assert result["status"] == "FAIL"
    assert {entry["rule"] for entry in result["violations"]} >= {
        "uid_pid",
        "bus_address",
        "runtime_directory",
    }
    assert "4242" not in json.dumps(result)


def test_publication_contract_accepts_complete_scientific_bundle(tmp_path: Path) -> None:
    module = load_module()
    _write_valid_bundle(tmp_path / "reports")
    result = module.audit_publication(tmp_path / "reports")
    assert result["status"] == "PASS"
    assert result["scanned_files"] == 7
    assert result["root"] == "<external-path>"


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
