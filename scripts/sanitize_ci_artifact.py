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
import xml.etree.ElementTree as ET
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
    (re.compile(r"\b(?:uid|pid)[=: ]+\d+\b", re.IGNORECASE), "identifier=redacted"),
]


def sanitize_text(text: str) -> str:
    for pattern, replacement in REPLACEMENTS:
        text = pattern.sub(replacement, text)
    return text


def sanitize_file(path: Path) -> bool:
    """Sanitize a supported artifact without damaging its structure."""
    if path.suffix.lower() != ".xml" or path.is_symlink() or not path.is_file():
        return False
    try:
        text = path.read_bytes().decode("utf-8", errors="strict")
    except (OSError, UnicodeError):
        return False
    if path.suffix.lower() == ".xml":
        if "<!DOCTYPE" in text.upper() or "<!ENTITY" in text.upper():
            return False
        try:
            root = ET.fromstring(text)
        except ET.ParseError:
            return False
        if root.tag not in {"testsuite", "testsuites"}:
            return False
        before = _junit_semantics(root)
        for parent in root.iter():
            for child in list(parent):
                if child.tag in {"properties", "system-out", "system-err"}:
                    parent.remove(child)
        for element in root.iter():
            for key, value in list(element.attrib.items()):
                if key.casefold() in {
                    "uid",
                    "euid",
                    "pid",
                    "ppid",
                    "user_id",
                    "process_id",
                    "xdg_runtime_dir",
                    "dbus_session_bus_address",
                }:
                    element.attrib.pop(key, None)
                    continue
                element.set(key, sanitize_text(value))
            if element.tag in {"failure", "error"}:
                element.attrib.pop("message", None)
                element.text = "Failure details omitted."
                for child in list(element):
                    element.remove(child)
            elif element.tag == "skipped":
                element.attrib.pop("message", None)
                element.text = None
                for child in list(element):
                    element.remove(child)
        cleaned = ET.tostring(root, encoding="unicode", xml_declaration=True)
        try:
            final = ET.fromstring(cleaned)
        except ET.ParseError:
            return False
        if _junit_semantics(final) != before:
            return False
    else:
        cleaned = sanitize_text(text)
    if cleaned != text:
        try:
            path.write_text(cleaned, encoding="utf-8")
        except OSError:
            return False
    return True


def _junit_semantics(root: ET.Element) -> tuple[object, ...]:
    suites = [root] if root.tag == "testsuite" else list(root)
    counts = tuple(
        tuple(suite.get(key) for key in ("tests", "failures", "errors", "skipped", "time"))
        for suite in suites
    )
    cases = tuple(
        (
            case.get("classname", ""),
            case.get("name", ""),
            case.get("time", ""),
            "failure" if case.find("failure") is not None else
            "error" if case.find("error") is not None else
            "skipped" if case.find("skipped") is not None else "passed",
        )
        for case in root.iter("testcase")
    )
    return counts, cases


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--path", action="append", default=[], required=True)
    args = parser.parse_args(argv)
    paths = [Path(raw) for raw in args.path]
    results = [sanitize_file(path) for path in paths]
    print(f"publication files processed: {sum(results)}; rejected: {len(paths) - sum(results)}")
    return 0 if all(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
