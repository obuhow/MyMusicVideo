"""Audit published files for privacy violations (docs/protocols/privacy.md).

Usage:
    uv run python scripts/privacy_audit.py [--path <file-or-dir>] [--tracked]

Exit codes:
    0 - no violations found
    1 - violations found
    2 - usage/configuration error (including a missing audit path)

Machine-readable JSON is printed to stdout. Matched secret text is never printed.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import stat
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any
from xml.parsers import expat

SUBPROCESS_TIMEOUT = 30

EXCLUDED_DIRS = {
    ".git",
    ".venv",
    ".pytest_cache",
    ".ruff_cache",
    "__pycache__",
    "node_modules",
    "datasets/local",
}

TEXT_SUFFIXES = None  # scan all files but skip binary by decoding attempt

RULES: list[tuple[str, re.Pattern[str]]] = [
    ("absolute_user_path", re.compile(r"/home/[A-Za-z0-9_.-]+/")),
    ("absolute_user_path", re.compile(r"/Users/[A-Za-z0-9_.-]+/")),
    ("mac_address", re.compile(r"(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}")),
    ("email_address", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")),
    ("device_node", re.compile(r"/dev/(?:nvme|sd|hd|vd)[a-zA-Z0-9]*")),
    ("cgroup_path", re.compile(r"/sys/fs/cgroup")),
    ("private_key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("github_token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b")),
    ("openai_like_token", re.compile(r"\bsk-[A-Za-z0-9]{20,}\b")),
    ("hostname_placeholder", re.compile(r"\b(?:app-ai|user-\d+)\b")),
]

# Precise exceptions for known synthetic fixture values and sanitized
# documentation references. Keyed by (relative path, rule, matched text).
# These do NOT exempt whole directories; any other value on any line is still
# reported.
SAFE_EXCEPTIONS: set[tuple[str, str, str]] = {
    ("tests/test_privacy_audit.py", "absolute_user_path", "/home/alice/"),
    ("tests/test_check_baseline.py", "email_address", "test@example.com"),
    ("tests/test_privacy_audit.py", "email_address", "foo@example.com"),
    ("tests/test_privacy_audit.py", "mac_address", "aa:bb:cc:dd:ee:ff"),
    ("tests/test_dataset_revalidation.py", "absolute_user_path", "/home/alice/"),
    ("tests/test_dataset_revalidation.py", "absolute_user_path", "/Users/bob/"),
    ("reports/r1-t4.1/acceptance-report.md", "cgroup_path", "/sys/fs/cgroup"),
    ("reports/r1-t4.1/agent-telemetry.json", "cgroup_path", "/sys/fs/cgroup"),
    ("tools/resource-guard/resource_guard/cgroup.py", "cgroup_path", "/sys/fs/cgroup"),
}


def _redact_user_paths(text: str) -> str:
    """Remove user-identifying absolute path prefixes from published output."""
    return re.sub(r"/(?:home|Users)/[^/\s\"']+", "<redacted>", text)


def _display_root(root: Path) -> str:
    """Describe the audited root without publishing a runner/user path."""
    try:
        return str(root.relative_to(Path.cwd().resolve()))
    except ValueError:
        return _redact_user_paths(str(root))


def _is_excluded(path: Path, root: Path) -> bool:
    try:
        rel = path.relative_to(root)
    except ValueError:
        return False
    parts = rel.parts
    for excluded in EXCLUDED_DIRS:
        ex_parts = tuple(excluded.split("/"))
        if parts[: len(ex_parts)] == ex_parts:
            return True
    return False


def _git_tracked_files(repo: Path) -> list[Path] | None:
    rc, out, _ = _run_git(repo, ["ls-files", "-z"])
    if rc != 0:
        return None
    files: list[Path] = []
    for entry in out.split("\x00"):
        if not entry:
            continue
        p = repo / entry
        if p.is_file():
            files.append(p)
    return files


def _run_git(repo: Path, args: list[str]) -> tuple[int, str, str]:
    try:
        completed = subprocess.run(
            ["git", *args],
            cwd=repo,
            capture_output=True,
            text=True,
            timeout=SUBPROCESS_TIMEOUT,
            check=False,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        return 127, "", "git unavailable"
    return completed.returncode, completed.stdout, completed.stderr


def collect_files(root: Path, tracked: bool) -> list[Path]:
    root = root.resolve()
    if root.is_file():
        return [root]
    if tracked:
        tracked_files = _git_tracked_files(root)
        if tracked_files is not None:
            return sorted(tracked_files)
    result: list[Path] = []
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        if _is_excluded(path, root):
            continue
        result.append(path)
    return sorted(result)


def audit_file(path: Path, root: Path) -> list[dict[str, Any]]:
    violations: list[dict[str, Any]] = []
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except (OSError, UnicodeError):
        return violations
    if path == root:
        rel = path.name
    elif path.is_relative_to(root):
        rel = str(path.relative_to(root))
    else:
        rel = _redact_user_paths(str(path))
    for line_no, line in enumerate(text.splitlines(), start=1):
        for rule_name, pattern in RULES:
            match = pattern.search(line)
            if not match:
                continue
            # Allowlist common legitimate occurrences in protocol docs?
            # The protocol itself contains regex examples; skip markdown docs that define rules.
            if rel.startswith("docs/protocols/privacy.md"):
                continue
            if rel == "scripts/privacy_audit.py":
                continue
            matched_text = match.group(0)
            if (rel, rule_name, matched_text) in SAFE_EXCEPTIONS:
                continue
            violations.append(
                {
                    "path": rel,
                    "line": line_no,
                    "rule": rule_name,
                }
            )
    # de-duplicate same path/line/rule
    unique: list[dict[str, Any]] = []
    seen: set[tuple[str, int, str]] = set()
    for v in violations:
        key = (v["path"], v["line"], v["rule"])
        if key in seen:
            continue
        seen.add(key)
        unique.append(v)
    return unique


def audit(root: Path, tracked: bool = True) -> dict[str, Any]:
    root = root.resolve()
    if not root.exists():
        # Fail closed: a missing publication target cannot be certified as safe.
        raise FileNotFoundError("audit path does not exist")
    files = collect_files(root, tracked=tracked)
    all_violations: list[dict[str, Any]] = []
    for f in files:
        all_violations.extend(audit_file(f, root))
    return {
        "status": "PASS" if not all_violations else "FAIL",
        "root": _display_root(root),
        "tracked": tracked,
        "scanned_files": len(files),
        "violations": all_violations,
        "errors": [],
    }


PUBLICATION_JSON_FIELDS = {
    "revalidation-report.json": {
        "schema_version",
        "task",
        "dataset_id",
        "seed",
        "generated_at",
        "command_timeout",
        "environment",
        "runs",
        "reproducibility",
        "historical_comparisons",
        "focus",
        "mae",
        "f04",
        "f04_preserved",
        "open_limitations",
        "resources_passed",
        "checks",
        "gates_passed",
    },
    "sha256-maps.json": {
        "schema_version",
        "task",
        "dataset_id",
        "seed",
        "content_sha256_recipe",
        "runs",
        "within_profile_reproducibility",
        "historical_comparisons",
    },
    "fixture-results.json": {"schema_version", "task", "runs"},
    "resource-measurements.json": {
        "schema_version",
        "task",
        "max_rss_mib_gate",
        "min_free_disk_bytes",
        "command_timeout_seconds",
        "runs",
    },
    "tool-versions.json": {
        "schema_version",
        "task",
        "os",
        "cpu_count",
        "mem_total_bytes",
        "disk_free_bytes",
        "python",
        "libraries",
        "tools",
        "git",
        "ci",
    },
}
PUBLICATION_MARKDOWN_HEADINGS = (
    "# R1-FINAL-GATE-C - Dataset Revalidation Report",
    "## 1. Execution contract",
    "## 2. Resource environment and Resource Guard",
    "## 3. Runs",
    "## 4. Semantic validation (acceptance)",
    "## 5. Current reproducibility (within profile)",
    "## 6. Historical evidence comparison",
    "## 7. F02/F03/F05/F07 revalidation",
    "## 8. Lossy proxy MAE calibration",
    "## 9. F04 preservation and L01-L06",
    "## 10. Resource measurements",
    "## 11. Tool versions",
    "## 12. Classification summary and limitations",
    "## 13. Artifacts and JUnit",
)
PUBLICATION_RUN_LABELS = {"smoke-a", "smoke-b", "full-a", "full-b"}
PUBLICATION_RUN_FIELDS = {
    "profile",
    "run",
    "label",
    "directory_label",
    "disk_free_bytes_before",
    "generate",
    "validate",
    "files_sha256",
    "media_sha256",
    "content_sha256",
    "file_count",
    "media_count",
    "total_bytes",
    "manifest_tool_versions",
    "semantic",
    "peak_rss_mib",
    "disk_free_bytes_after",
    "manifest_status",
    "run_failure_category",
}
PUBLICATION_PROCESS_FIELDS = {
    "label",
    "returncode",
    "timed_out",
    "timeout_seconds",
    "wall_seconds",
    "user_cpu_seconds",
    "system_cpu_seconds",
    "percent_cpu",
    "max_rss_kib",
    "max_rss_mib",
    "measured_with_gnu_time",
    "failure_category",
}
PUBLICATION_ENVIRONMENT_FIELDS = {
    "schema_version",
    "task",
    "os",
    "cpu_count",
    "mem_total_bytes",
    "disk_free_bytes",
    "python",
    "libraries",
    "tools",
    "git",
    "ci",
}
PUBLICATION_CI_FIELDS = {
    "github_workflow",
    "github_run_id",
    "github_run_attempt",
    "github_sha",
    "github_ref_name",
    "runner_os",
    "runner_arch",
    "image_os",
    "image_version",
}
PUBLICATION_FILES = {
    "junit.xml",
    "revalidation-report.md",
    *PUBLICATION_JSON_FIELDS,
}
DATASET_PUBLICATION_FILES = PUBLICATION_FILES
PUBLICATION_RULES = RULES + [
    ("runtime_directory", re.compile(r"/run/user/\d+")),
    ("bus_address", re.compile(r"unix:(?:path|abstract)=[^\s\"']+")),
    ("uid_pid", re.compile(r"\b(?:uid|pid)[=: ]+\d+\b", re.IGNORECASE)),
    (
        "runtime_or_bus_field",
        re.compile(
            r"^(?:XDG_RUNTIME_DIR|DBUS_SESSION_BUS_ADDRESS)(?:\s*[:=].*)?$",
            re.IGNORECASE,
        ),
    ),
    (
        "uid_pid_field",
        re.compile(
            r"^(?:uid|euid|pid|ppid|user_id|process_id)(?:\s*[:=]\s*\d+)?$",
            re.IGNORECASE,
        ),
    ),
]


def _lstat_without_symlink_components(path: Path) -> os.stat_result:
    current = Path(path.anchor)
    result = current.lstat()
    for part in path.parts[1:]:
        current = current / part
        result = current.lstat()
        if stat.S_ISLNK(result.st_mode):
            raise ValueError("publication payload contains a symlink")
    return result


def _read_regular_file(path: Path) -> bytes:
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(path, flags)
    with os.fdopen(descriptor, "rb") as handle:
        if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
            raise OSError("unsupported file type")
        return handle.read()


def _reject_json_constant(_value: str) -> None:
    raise ValueError("non-standard JSON number")


def _finite_json_float(value: str) -> float:
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("non-finite JSON number")
    return number


def _unique_json_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def _parse_publication_junit(raw: bytes) -> ET.Element:
    builder = ET.TreeBuilder()
    parser = expat.ParserCreate(encoding="utf-8", namespace_separator="}")

    def reject(*_args: object) -> None:
        raise ValueError("unsupported XML structure")

    def check_declaration(version: str, encoding: str | None, _standalone: int) -> None:
        if version != "1.0" or (encoding is not None and encoding.lower() != "utf-8"):
            reject()

    # Reject markup that the JUnit tree would otherwise discard, including
    # comments and instructions before or after the root element.
    parser.CommentHandler = reject
    parser.ProcessingInstructionHandler = reject
    parser.StartDoctypeDeclHandler = reject
    parser.StartNamespaceDeclHandler = reject
    parser.StartCdataSectionHandler = reject
    parser.XmlDeclHandler = check_declaration
    parser.StartElementHandler = builder.start
    parser.EndElementHandler = builder.end
    parser.CharacterDataHandler = builder.data
    parser.Parse(raw, True)
    return builder.close()


def _validate_junit(root: ET.Element) -> bool:
    if any(
        key.rsplit("}", 1)[-1].casefold() == "hostname"
        for elem in root.iter()
        for key in elem.attrib
    ):
        return False
    if root.tag == "testsuite":
        suites = [root]
    elif root.tag == "testsuites":
        suites = list(root)
        if any(suite.tag != "testsuite" for suite in suites):
            return False
    else:
        return False
    if not suites:
        return False

    totals = {"tests": 0, "failures": 0, "errors": 0, "skipped": 0}
    for suite in suites:
        cases = [child for child in suite if child.tag == "testcase"]
        if len(cases) != len(list(suite)):
            return False
        try:
            counts = {
                key: int(suite.attrib[key])
                for key in ("tests", "failures", "errors", "skipped")
            }
        except (KeyError, ValueError):
            return False
        if any(value < 0 for value in counts.values()) or counts["tests"] != len(cases):
            return False
        try:
            suite_time = float(suite.attrib["time"]) if "time" in suite.attrib else 0.0
            if not math.isfinite(suite_time) or suite_time < 0:
                return False
        except ValueError:
            return False
        for case in cases:
            if case.tag != "testcase":
                return False
            outcomes = list(case)
            if any(outcome.tag not in {"failure", "error", "skipped"} for outcome in outcomes):
                return False
            if len(outcomes) > 1 or any(list(outcome) for outcome in outcomes):
                return False
            if "time" in case.attrib:
                try:
                    case_time = float(case.attrib["time"])
                    if not math.isfinite(case_time) or case_time < 0:
                        return False
                except ValueError:
                    return False
        observed = {
            "tests": len(cases),
            "failures": sum(case.find("failure") is not None for case in cases),
            "errors": sum(case.find("error") is not None for case in cases),
            "skipped": sum(case.find("skipped") is not None for case in cases),
        }
        if observed != counts:
            return False
        for key, value in counts.items():
            totals[key] += value

    if root.tag == "testsuites":
        for key, expected in totals.items():
            if key in root.attrib:
                try:
                    if int(root.attrib[key]) != expected:
                        return False
                except ValueError:
                    return False
        if "time" in root.attrib:
            try:
                root_time = float(root.attrib["time"])
                if not math.isfinite(root_time) or root_time < 0:
                    return False
            except ValueError:
                return False
    return True


def _valid_string_or_none(value: Any) -> bool:
    return value is None or isinstance(value, str)


def _valid_environment(value: Any) -> bool:
    if not isinstance(value, dict) or set(value) != PUBLICATION_ENVIRONMENT_FIELDS:
        return False
    if value.get("schema_version") != 1 or value.get("task") != "R1-FINAL-GATE-C":
        return False
    if not isinstance(value.get("os"), dict) or set(value["os"]) != {
        "system",
        "release",
        "machine",
    }:
        return False
    if not all(isinstance(part, str) for part in value["os"].values()):
        return False
    if not isinstance(value.get("libraries"), dict) or set(value["libraries"]) != {
        "numpy",
        "scipy",
        "soundfile",
        "av",
        "psutil",
    }:
        return False
    if not all(_valid_string_or_none(part) for part in value["libraries"].values()):
        return False
    if not isinstance(value.get("tools"), dict) or set(value["tools"]) != {
        "ffmpeg",
        "ffprobe",
    }:
        return False
    if not all(_valid_string_or_none(part) for part in value["tools"].values()):
        return False
    if not isinstance(value.get("git"), dict) or set(value["git"]) != {"sha", "branch"}:
        return False
    if not all(_valid_string_or_none(part) for part in value["git"].values()):
        return False
    if not isinstance(value.get("ci"), dict) or set(value["ci"]) != PUBLICATION_CI_FIELDS:
        return False
    if not all(_valid_string_or_none(part) for part in value["ci"].values()):
        return False
    return (
        type(value.get("cpu_count")) is int or value.get("cpu_count") is None
    ) and (
        type(value.get("mem_total_bytes")) is int or value.get("mem_total_bytes") is None
    ) and (
        type(value.get("disk_free_bytes")) is int or value.get("disk_free_bytes") is None
    ) and isinstance(value.get("python"), str)


def _valid_process_result(value: Any) -> bool:
    if value is None:
        return True
    if not isinstance(value, dict) or not set(value) <= PUBLICATION_PROCESS_FIELDS:
        return False
    if "returncode" in value and type(value["returncode"]) is not int:
        return False
    if "timed_out" in value and type(value["timed_out"]) is not bool:
        return False
    if "failure_category" in value and value["failure_category"] not in {
        "subprocess_timeout",
        "subprocess_nonzero_exit",
        "subprocess_diagnostic_withheld",
    }:
        return False
    return True


def _valid_revalidation_run(value: Any) -> bool:
    required = {
        "profile",
        "run",
        "label",
        "directory_label",
        "disk_free_bytes_before",
        "generate",
        "validate",
        "files_sha256",
        "media_sha256",
        "content_sha256",
        "semantic",
    }
    if (
        not isinstance(value, dict)
        or not required <= set(value)
        or not set(value) <= PUBLICATION_RUN_FIELDS
    ):
        return False
    if not all(
        isinstance(value.get(key), str)
        for key in ("profile", "run", "label", "directory_label")
    ):
        return False
    if not all(isinstance(value.get(key), dict) for key in ("files_sha256", "media_sha256")):
        return False
    if not _valid_string_or_none(value.get("content_sha256")):
        return False
    if not all(_valid_process_result(value.get(key)) for key in ("generate", "validate")):
        return False
    semantic = value.get("semantic")
    if not isinstance(semantic, dict) or set(semantic) != {
        "fixture_count",
        "family_count",
        "missing_families",
        "status_counts",
        "expected_failure_fixture_ids",
        "checks",
        "passed",
    }:
        return False
    return (
        type(semantic.get("fixture_count")) is int
        and type(semantic.get("family_count")) is int
        and isinstance(semantic.get("missing_families"), list)
        and isinstance(semantic.get("status_counts"), dict)
        and isinstance(semantic.get("expected_failure_fixture_ids"), list)
        and isinstance(semantic.get("checks"), dict)
        and type(semantic.get("passed")) is bool
    )


def _valid_run_labels(value: Any) -> bool:
    return isinstance(value, dict) and set(value) == PUBLICATION_RUN_LABELS


def _publication_json_structure(name: str, content: dict[str, Any]) -> bool:
    if name in {"revalidation-report.json", "tool-versions.json"}:
        if not _valid_environment(content.get("environment", content)):
            return False
    if name == "revalidation-report.json":
        if (
            type(content.get("seed")) is not int
            or type(content.get("command_timeout")) is not int
            or not isinstance(content.get("generated_at"), str)
            or not isinstance(content.get("runs"), dict)
            or set(content["runs"]) != PUBLICATION_RUN_LABELS
            or not all(_valid_revalidation_run(run) for run in content["runs"].values())
            or not isinstance(content.get("checks"), list)
            or not all(
                isinstance(check, dict)
                and set(check) == {"name", "passed", "message", "details"}
                and isinstance(check.get("name"), str)
                and type(check.get("passed")) is bool
                and isinstance(check.get("message"), str)
                and isinstance(check.get("details"), dict)
                for check in content["checks"]
            )
            or not isinstance(content.get("open_limitations"), list)
            or not isinstance(content.get("reproducibility"), dict)
            or not isinstance(content.get("historical_comparisons"), dict)
            or not isinstance(content.get("focus"), dict)
            or not isinstance(content.get("mae"), dict)
            or not isinstance(content.get("f04"), dict)
            or type(content.get("f04_preserved")) is not bool
            or type(content.get("resources_passed")) is not bool
        ):
            return False
    elif name == "sha256-maps.json":
        if (
            type(content.get("seed")) is not int
            or not isinstance(content.get("content_sha256_recipe"), str)
            or not _valid_run_labels(content.get("runs"))
            or not isinstance(content.get("within_profile_reproducibility"), dict)
            or not isinstance(content.get("historical_comparisons"), dict)
        ):
            return False
        allowed_map_fields = {
            "directory_label",
            "file_count",
            "media_count",
            "content_sha256",
            "media_sha256",
            "files_sha256",
        }
        if any(
            not isinstance(run, dict)
            or set(run) != allowed_map_fields
            or not isinstance(run.get("media_sha256"), dict)
            or not isinstance(run.get("files_sha256"), dict)
            for run in content["runs"].values()
        ):
            return False
    elif name == "fixture-results.json":
        if not _valid_run_labels(content.get("runs")):
            return False
        for run in content["runs"].values():
            if not isinstance(run, dict) or set(run) != {
                "directory_label",
                "semantic",
                "fixture_count",
                "fixtures",
            }:
                return False
            if not isinstance(run.get("semantic"), dict) or not isinstance(
                run.get("fixtures"), list
            ):
                return False
    elif name == "resource-measurements.json":
        if not _valid_run_labels(content.get("runs")):
            return False
        allowed_resource_fields = {
            "generate",
            "validate",
            "peak_rss_mib",
            "total_bytes",
            "disk_free_bytes_before",
            "disk_free_bytes_after",
            "run_failure_category",
        }
        for run in content["runs"].values():
            if (
                not isinstance(run, dict)
                or not {"generate", "validate"} <= set(run)
                or not set(run) <= allowed_resource_fields
                or not _valid_process_result(run.get("generate"))
                or not _valid_process_result(run.get("validate"))
            ):
                return False
    return True


def _parse_publication_json(path: Path, text: str) -> Any:
    content = json.loads(
        text,
        parse_constant=_reject_json_constant,
        parse_float=_finite_json_float,
        object_pairs_hook=_unique_json_object,
    )
    expected = PUBLICATION_JSON_FIELDS.get(path.name)
    if expected is None or not isinstance(content, dict) or set(content) != expected:
        raise ValueError("unsupported JSON structure")
    if (
        type(content.get("schema_version")) is not int
        or content.get("schema_version") != 1
        or content.get("task") != "R1-FINAL-GATE-C"
    ):
        raise ValueError("unsupported JSON structure")
    if path.name in {"revalidation-report.json", "sha256-maps.json"}:
        if content.get("dataset_id") != "synthetic-v2":
            raise ValueError("unsupported JSON structure")
    if not _publication_json_structure(path.name, content):
        raise ValueError("unsupported JSON structure")
    return content


def _publication_root(root: Path) -> str:
    try:
        return root.relative_to(Path.cwd().absolute()).as_posix() or "."
    except ValueError:
        return "<external-path>"


def audit_publication(root: Path) -> dict[str, Any]:
    """Strictly inspect an exact upload payload, independent of repository policy."""
    root = Path(os.path.abspath(root))
    try:
        root_stat = _lstat_without_symlink_components(root)
    except OSError as exc:
        raise ValueError("publication payload missing or unsupported") from exc
    if stat.S_ISREG(root_stat.st_mode):
        paths = [root]
        is_directory = False
    elif stat.S_ISDIR(root_stat.st_mode):
        paths = []
        is_directory = True
    else:
        raise ValueError("publication payload missing or unsupported")

    violations: list[dict[str, Any]] = []
    errors: list[str] = []
    if is_directory:
        try:
            with os.scandir(root) as entries:
                for entry in entries:
                    try:
                        mode = entry.stat(follow_symlinks=False).st_mode
                    except OSError:
                        errors.append("payload could not be inspected")
                        continue
                    if stat.S_ISLNK(mode):
                        errors.append("unsupported payload entry")
                    elif stat.S_ISREG(mode):
                        paths.append(root / entry.name)
                    else:
                        errors.append("unsupported payload entry")
        except OSError:
            errors.append("payload could not be inspected")
        if {path.name for path in paths} != DATASET_PUBLICATION_FILES:
            errors.append("publication file set incomplete")

    if not paths:
        errors.append("publication payload is empty")
    files: list[str] = []
    for path in paths:
        try:
            mode = _lstat_without_symlink_components(path).st_mode
            if not stat.S_ISREG(mode) or path.name not in PUBLICATION_FILES:
                errors.append("unsupported payload entry")
                continue
            raw = _read_regular_file(path)
            text = raw.decode("utf-8", errors="strict")
            if text.startswith("\ufeff"):
                raise UnicodeError
            if path.name.endswith(".json"):
                content = _parse_publication_json(path, text)
                strings = _json_strings(content)
            elif path.name == "junit.xml":
                content = _parse_publication_junit(raw)
                if not _validate_junit(content):
                    errors.append("unsupported XML structure")
                    continue
                strings = [
                    value
                    for elem in content.iter()
                    for value in [elem.text, elem.tail, *elem.attrib.values()]
                    if value
                ]
                for elem in content.iter():
                    strings.extend(f"{key}={value}" for key, value in elem.attrib.items())
                    named_field = elem.attrib.get("name", "")
                    named_value = elem.attrib.get("value")
                    if named_field and named_value is not None:
                        strings.append(f"{named_field}={named_value}")
            elif path.name == "revalidation-report.md":
                if any(heading not in text for heading in PUBLICATION_MARKDOWN_HEADINGS):
                    errors.append("scientific report incomplete")
                strings = [text]
            else:
                errors.append("unsupported payload entry")
                continue
            for line_no, line in enumerate(strings, 1):
                for rule, pattern in PUBLICATION_RULES:
                    if pattern.search(line):
                        violations.append(
                            {
                                "path": path.name,
                                "line": line_no,
                                "rule": rule,
                            }
                        )
            files.append(path.name)
        except (OSError, UnicodeError, ValueError, expat.ExpatError):
            errors.append("payload could not be inspected")
    return {
        "status": "PASS" if files and not violations and not errors else "FAIL",
        "root": _publication_root(root),
        "scanned_files": len(files),
        "violations": violations,
        "errors": sorted(set(errors)),
    }


def _json_strings(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        entries: list[str] = []
        for key, child in value.items():
            entries.append(str(key))
            if isinstance(child, (str, int, float)) and not isinstance(child, bool):
                entries.append(f"{key}={child}")
            entries.extend(_json_strings(child))
        return entries
    if isinstance(value, list):
        return [s for child in value for s in _json_strings(child)]
    return []


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit published files for privacy violations.")
    parser.add_argument("paths", nargs="*", default=["."], help="Paths to audit.")
    parser.add_argument("--path", dest="path", default=None, help="Root path to audit.")
    parser.add_argument(
        "--tracked", action="store_true", default=True, help="Use git tracked files when available."
    )
    parser.add_argument(
        "--no-tracked",
        dest="tracked",
        action="store_false",
        help="Walk directory instead of git tracked files.",
    )
    parser.add_argument("--output", "-o", dest="output", default=None)
    parser.add_argument(
        "--publication",
        action="store_true",
        help="Apply strict upload-payload contract.",
    )
    args = parser.parse_args(argv)

    root = Path(args.path if args.path else args.paths[0])
    try:
        result = audit_publication(root) if args.publication else audit(root, tracked=args.tracked)
    except Exception:  # noqa: BLE001
        print(json.dumps({"status": "ERROR", "errors": ["payload audit failed"]}, indent=2))
        return 2

    text = json.dumps(result, indent=2)
    print(text)
    if args.output:
        Path(args.output).write_text(text + "\n", encoding="utf-8")
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
