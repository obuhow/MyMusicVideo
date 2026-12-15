"""Emit privacy-safe Resource Guard environment diagnostics for CI.

Only controller names, availability flags and coarse status values are
published. Runner identifiers, runtime directories, bus addresses, environment
variable values and absolute paths are never printed (docs/protocols/privacy.md).

Usage:
    uv run python scripts/ci_diagnostics.py [--proc-mounts <file>]
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

SAFE_CONTROLLER = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
REPORTED_CONTROLLERS = ("cpu", "cpuset", "io", "memory", "pids")
USER_MANAGER_STATES = {
    "running",
    "degraded",
    "offline",
    "starting",
    "stopped",
    "maintenance",
    "unknown",
}


def read_controllers(path: Path) -> list[str] | None:
    """Return bounded controller names, dropping anything path- or id-like."""
    try:
        tokens = path.read_text(encoding="utf-8", errors="replace").split()
    except OSError:
        return None
    return sorted({token for token in tokens if SAFE_CONTROLLER.fullmatch(token)})


def cgroup2_root(proc_mounts: Path) -> Path | None:
    """Locate the cgroup2 mount point without ever publishing it."""
    try:
        lines = proc_mounts.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return None
    for line in lines:
        fields = line.split()
        if len(fields) >= 3 and fields[2] == "cgroup2":
            return Path(fields[1])
    return None


def user_manager_state() -> str:
    """Reduce the user manager output to a coarse, allowlisted state."""
    try:
        completed = subprocess.run(
            ["systemctl", "--user", "is-system-running"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        return "unavailable"
    lines = (completed.stdout or completed.stderr or "").strip().splitlines()
    candidate = lines[0].strip() if lines else "unknown"
    return candidate if candidate in USER_MANAGER_STATES else "unknown"


def session_bus_available(runtime_dir: str | None) -> bool:
    if not runtime_dir:
        return False
    return (Path(runtime_dir) / "bus").is_socket()


def collect(
    proc_mounts: Path = Path("/proc/mounts"),
    runtime_dir: str | None = None,
    uid: int | None = None,
    systemd_run: bool | None = None,
    manager_state: str | None = None,
) -> dict[str, Any]:
    root = cgroup2_root(proc_mounts)
    effective_uid = os.getuid() if uid is None else uid
    root_controllers = read_controllers(root / "cgroup.controllers") if root else None
    user_controllers = None
    if root:
        user_slice = root / "user.slice" / f"user-{effective_uid}.slice"
        user_controllers = read_controllers(user_slice / "cgroup.controllers")
    available = set(root_controllers or ()) | set(user_controllers or ())
    return {
        "cgroup2": root is not None,
        "root_controllers": root_controllers,
        "user_controllers": user_controllers,
        "controllers": {name: name in available for name in REPORTED_CONTROLLERS},
        "systemd_run": (
            shutil.which("systemd-run") is not None if systemd_run is None else systemd_run
        ),
        "runtime_dir_set": bool(runtime_dir),
        "session_bus": session_bus_available(runtime_dir),
        "user_manager": user_manager_state() if manager_state is None else manager_state,
    }


def render(fields: dict[str, Any]) -> list[str]:
    lines = ["### Resource Guard environment", ""]
    lines.append(f"- cgroup2 available: {'yes' if fields['cgroup2'] else 'no'}")
    root = fields["root_controllers"]
    lines.append(f"- root controllers: {' '.join(root) if root else 'unavailable'}")
    user = fields["user_controllers"]
    lines.append(f"- user slice controllers: {' '.join(user) if user else 'unavailable'}")
    for name, available in fields["controllers"].items():
        lines.append(f"- {name} controller: {'available' if available else 'unavailable'}")
    lines.append(f"- systemd-run available: {'yes' if fields['systemd_run'] else 'no'}")
    lines.append(f"- runtime directory set: {'yes' if fields['runtime_dir_set'] else 'no'}")
    lines.append(f"- session bus socket: {'available' if fields['session_bus'] else 'unavailable'}")
    lines.append(f"- user manager: {fields['user_manager']}")
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--proc-mounts", type=Path, default=Path("/proc/mounts"))
    args = parser.parse_args(argv)
    fields = collect(
        proc_mounts=args.proc_mounts,
        runtime_dir=os.environ.get("XDG_RUNTIME_DIR"),
    )
    print("\n".join(render(fields)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
