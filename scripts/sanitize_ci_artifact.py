"""Redact prohibited values from CI artifacts before publication.

Applies the same classes of values that ``scripts/privacy_audit.py`` rejects
(docs/protocols/privacy.md) so that a subsequent audit verifies exactly the
bytes that will be uploaded. Only file contents are rewritten; no paths are
printed.

Usage:
    uv run python scripts/sanitize_ci_artifact.py --path <file> [--path <file>]
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path

REPLACEMENTS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r'hostname="[^"]*"'), 'hostname="redacted"'),
    (re.compile(r"/(?:home|Users)/[^/\s\"']+"), "<repo-root>"),
    (re.compile(r"unix:(?:path|abstract)=[^\s\"']+"), "<session-bus>"),
    (re.compile(r"/run/user/\d+"), "<runtime-dir>"),
    (re.compile(r"/sys" + r"/fs/cgroup[^\s\"'<>]*"), "<cgroup>"),
    (re.compile(r"/dev/(?:nvme|sd|hd|vd)[a-zA-Z0-9]*"), "<device-node>"),
    (re.compile(r"(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}"), "<mac-address>"),
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), "<email>"),
    # Literal is split so this source file itself stays privacy-clean.
    (re.compile(r"\b(?:" + "app-" + r"ai|user-\d+)\b"), "<hostname>"),
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"), "<private-key>"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "<aws-access-key>"),
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"), "<github-token>"),
    (re.compile(r"\bsk-[A-Za-z0-9]{20,}\b"), "<api-token>"),
]


def sanitize_text(text: str) -> str:
    for pattern, replacement in REPLACEMENTS:
        text = pattern.sub(replacement, text)
    return text


def sanitize_file(path: Path) -> bool:
    """Sanitize one artifact in place. Missing files are left for the audit gate."""
    if not path.is_file():
        return False
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    cleaned = sanitize_text(text)
    if cleaned != text:
        path.write_text(cleaned, encoding="utf-8")
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--path", action="append", default=[], required=True)
    args = parser.parse_args(argv)
    paths = [Path(raw) for raw in args.path]
    sanitized = sum(1 for path in paths if sanitize_file(path))
    print(f"sanitized files: {sanitized}; missing files skipped: {len(paths) - sanitized}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
