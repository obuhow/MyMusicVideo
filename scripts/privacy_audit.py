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
import re
import subprocess
from pathlib import Path
from typing import Any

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
    args = parser.parse_args(argv)

    root = Path(args.path if args.path else args.paths[0])
    try:
        result = audit(root, tracked=args.tracked)
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"status": "ERROR", "errors": [_redact_user_paths(str(exc))]}, indent=2))
        return 2

    text = json.dumps(result, indent=2)
    print(text)
    if args.output:
        Path(args.output).write_text(text + "\n", encoding="utf-8")
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
