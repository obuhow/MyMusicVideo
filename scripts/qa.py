"""Run locked dependency verification, Ruff, pytest and privacy checks.

Usage:
    uv run python scripts/qa.py

Exit codes:
    0 - all checks passed
    1 - one or more checks failed
    2 - usage/configuration error

No tracked files are modified. JUnit XML is written to a gitignored path.
"""

from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path
from typing import Any

SUBPROCESS_TIMEOUT = 600
JUNIT_PATH = Path("reports/r1-t2/junit.xml")


def _run(command: list[str], cwd: Path, timeout: int = SUBPROCESS_TIMEOUT) -> dict[str, Any]:
    try:
        completed = subprocess.run(
            command,
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError) as exc:
        return {
            "command": command,
            "returncode": 127,
            "passed": False,
            "stdout_tail": "",
            "stderr_tail": str(exc),
            "timeout": isinstance(exc, subprocess.TimeoutExpired),
        }
    return {
        "command": command,
        "returncode": completed.returncode,
        "passed": completed.returncode == 0,
        "stdout_tail": (completed.stdout or "")[-2000:],
        "stderr_tail": (completed.stderr or "")[-2000:],
        "timeout": False,
    }


def run_qa(
    repo: Path,
    skip_sync: bool = False,
    skip_ruff: bool = False,
    skip_tests: bool = False,
    skip_privacy: bool = False,
    timeout: int = SUBPROCESS_TIMEOUT,
) -> dict[str, Any]:
    repo = repo.resolve()
    checks: dict[str, dict[str, Any]] = {}
    errors: list[str] = []

    if not skip_sync:
        res = _run(
            ["uv", "sync", "--locked", "--group", "dev", "--group", "research"], repo, timeout
        )
        checks["locked_dependencies"] = res
        if not res["passed"]:
            errors.append("locked dependency verification failed")

    if not skip_ruff:
        res = _run(["uv", "run", "ruff", "check", "."], repo, timeout)
        checks["ruff"] = res
        if not res["passed"]:
            errors.append("ruff failed")

    if not skip_tests:
        JUNIT_PATH.parent.mkdir(parents=True, exist_ok=True)
        res = _run(
            ["uv", "run", "pytest", "-v", f"--junitxml={JUNIT_PATH}"],
            repo,
            timeout,
        )
        checks["pytest"] = res
        if not res["passed"]:
            errors.append("pytest failed")

    if not skip_privacy:
        res = _run(["uv", "run", "python", "scripts/privacy_audit.py"], repo, timeout)
        # parse status from stdout if possible
        privacy_passed = res["passed"]
        checks["privacy_audit"] = res
        if not privacy_passed:
            errors.append("privacy audit failed")

    passed = len(errors) == 0
    return {
        "status": "PASS" if passed else "FAIL",
        "repo": str(repo),
        "checks": checks,
        "errors": errors,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run QA checks.")
    parser.add_argument("--repo", "--path", "--directory", dest="repo", default=".")
    parser.add_argument("--skip-sync", action="store_true")
    parser.add_argument("--skip-ruff", action="store_true")
    parser.add_argument("--skip-tests", action="store_true")
    parser.add_argument("--skip-privacy", action="store_true")
    parser.add_argument("--timeout", type=int, default=SUBPROCESS_TIMEOUT)
    parser.add_argument("--output", "-o", dest="output", default=None)
    args = parser.parse_args(argv)

    try:
        result = run_qa(
            Path(args.repo),
            skip_sync=args.skip_sync,
            skip_ruff=args.skip_ruff,
            skip_tests=args.skip_tests,
            skip_privacy=args.skip_privacy,
            timeout=args.timeout,
        )
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"status": "ERROR", "errors": [str(exc)]}, indent=2))
        return 2

    text = json.dumps(result, indent=2)
    print(text)
    if args.output:
        Path(args.output).write_text(text + "\n", encoding="utf-8")
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
