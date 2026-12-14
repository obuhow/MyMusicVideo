"""Verify repository baseline: expected SHA, branch, ancestry and clean tree.

Usage:
    uv run python scripts/check_baseline.py --expected-sha <sha> --branch <name>
    uv run python scripts/check_baseline.py --expected-sha <sha> --branch <name> --exact

Exit codes:
    0 - all checks passed
    1 - one or more checks failed
    2 - usage/configuration error
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

SUBPROCESS_TIMEOUT = 30


def _run_git(
    repo: Path, args: list[str], timeout: int = SUBPROCESS_TIMEOUT
) -> tuple[int, str, str]:
    try:
        completed = subprocess.run(
            ["git", *args],
            cwd=repo,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError) as exc:
        return 127, "", str(exc)
    return completed.returncode, completed.stdout.strip(), completed.stderr.strip()


def inspect_repository(repo: Path) -> dict[str, Any]:
    rc, head, err = _run_git(repo, ["rev-parse", "HEAD"])
    if rc != 0:
        raise RuntimeError(f"cannot read HEAD: {err}")
    rc, branch, err = _run_git(repo, ["branch", "--show-current"])
    if rc != 0:
        raise RuntimeError(f"cannot read branch: {err}")
    rc, status, err = _run_git(repo, ["status", "--porcelain"])
    if rc != 0:
        raise RuntimeError(f"cannot read status: {err}")
    return {
        "head_sha": head,
        "branch": branch,
        "clean": status == "",
        "status_porcelain": status,
    }


def check_baseline(
    repo: Path,
    expected_sha: str | None = None,
    expected_branch: str | None = None,
    require_clean: bool = True,
    exact: bool = False,
    timeout: int = SUBPROCESS_TIMEOUT,
) -> dict[str, Any]:
    repo = Path(repo).resolve()
    info = inspect_repository(repo)
    checks: dict[str, dict[str, Any]] = {}
    errors: list[str] = []

    # SHA ancestry / exact
    if expected_sha is not None:
        rc, _, err = _run_git(
            repo, ["cat-file", "-e", f"{expected_sha}^{{commit}}"], timeout=timeout
        )
        if rc != 0:
            checks["expected_sha_exists"] = {
                "passed": False,
                "message": f"expected SHA not found: {err}",
            }
            errors.append("expected SHA does not exist")
        else:
            checks["expected_sha_exists"] = {"passed": True, "message": "expected SHA exists"}
            rc, _, _ = _run_git(
                repo,
                ["merge-base", "--is-ancestor", expected_sha, info["head_sha"]],
                timeout=timeout,
            )
            ancestor = rc == 0
            checks["sha_ancestry"] = {
                "passed": ancestor,
                "message": "expected SHA is ancestor of HEAD"
                if ancestor
                else "expected SHA is NOT ancestor of HEAD",
            }
            if not ancestor:
                errors.append("expected SHA is not an ancestor of HEAD")
            if exact:
                exact_match = info["head_sha"] == expected_sha
                checks["sha_exact"] = {
                    "passed": exact_match,
                    "message": "HEAD equals expected SHA"
                    if exact_match
                    else "HEAD differs from expected SHA",
                }
                if not exact_match:
                    errors.append("HEAD does not equal expected SHA")

    # Branch
    if expected_branch is not None:
        branch_ok = info["branch"] == expected_branch
        checks["branch"] = {
            "passed": branch_ok,
            "message": f"branch is {info['branch']}"
            if branch_ok
            else f"branch is {info['branch']}, expected {expected_branch}",
        }
        if not branch_ok:
            errors.append(f"branch mismatch: {info['branch']} != {expected_branch}")

    # Clean tree
    if require_clean:
        checks["clean_tree"] = {
            "passed": info["clean"],
            "message": "working tree clean"
            if info["clean"]
            else "working tree has uncommitted changes",
        }
        if not info["clean"]:
            errors.append("working tree is not clean")

    passed = len(errors) == 0
    return {
        "status": "PASS" if passed else "FAIL",
        "repo": str(repo),
        "head_sha": info["head_sha"],
        "branch": info["branch"],
        "clean": info["clean"],
        "expected_sha": expected_sha,
        "expected_branch": expected_branch,
        "exact": exact,
        "checks": checks,
        "errors": errors,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify repository baseline.")
    parser.add_argument(
        "--repo", "--path", "--directory", dest="repo", default=".", help="Repository path."
    )
    parser.add_argument("--expected-sha", "--sha", "--base-sha", dest="expected_sha", default=None)
    parser.add_argument("--branch", "--expected-branch", dest="expected_branch", default=None)
    parser.add_argument("--exact", action="store_true", help="Require HEAD to equal expected SHA.")
    parser.add_argument(
        "--no-require-clean", dest="require_clean", action="store_false", default=True
    )
    parser.add_argument(
        "--output", "-o", dest="output", default=None, help="Write JSON report to file."
    )
    args = parser.parse_args(argv)

    if args.expected_sha is None and args.expected_branch is None and not args.exact:
        # Allow clean-only check when no SHA/branch specified.
        pass

    try:
        result = check_baseline(
            Path(args.repo),
            expected_sha=args.expected_sha,
            expected_branch=args.expected_branch,
            require_clean=args.require_clean,
            exact=args.exact,
        )
    except RuntimeError as exc:
        print(json.dumps({"status": "ERROR", "errors": [str(exc)]}, indent=2), file=sys.stdout)
        return 2

    text = json.dumps(result, indent=2)
    print(text)
    if args.output:
        Path(args.output).write_text(text + "\n", encoding="utf-8")
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
