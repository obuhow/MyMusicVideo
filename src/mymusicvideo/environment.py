"""Minimal, read-only environment diagnostics for MyMusicVideo.

The module reports versions of the interpreter, mandatory libraries, external
media tools, available RAM and free disk space. It never reads environment
variables, host/user identifiers or media files, and therefore cannot leak
secrets or personal data.

Run as::

    uv run python -m mymusicvideo.environment
"""

from __future__ import annotations

import json
import platform
import re
import shutil
import subprocess
import sys
from collections.abc import Sequence
from importlib import metadata
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1
REQUIRED_LIBRARIES: tuple[str, ...] = ("numpy", "scipy", "soundfile", "av", "psutil")
PROBE_TIMEOUT_SECONDS = 5.0

_VERSION_PATTERN = re.compile(r"version\s+(\S+)", re.IGNORECASE)


def library_info(distribution: str) -> dict[str, Any]:
    """Return installation status and version for a Python distribution.

    Uses package metadata instead of importing the library, so a broken import
    cannot crash the diagnostics and heavy modules are not loaded.
    """

    try:
        version = metadata.version(distribution)
    except metadata.PackageNotFoundError:
        return {"installed": False, "version": None}
    return {"installed": True, "version": version}


def probe_tool(name: str, timeout: float = PROBE_TIMEOUT_SECONDS) -> dict[str, Any]:
    """Check that an external command is available and report its version.

    Missing executables, timeouts and non-zero exit codes are reported as data,
    never raised as unhandled exceptions.
    """

    try:
        completed = subprocess.run(
            [name, "-version"],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError:
        return {"available": False, "status": "missing", "version": None, "error": "not found"}
    except subprocess.TimeoutExpired:
        return {
            "available": False,
            "status": "timeout",
            "version": None,
            "error": f"no response within {timeout:g}s",
        }
    except OSError as exc:
        return {
            "available": False,
            "status": "error",
            "version": None,
            "error": f"could not execute: {exc.strerror or 'OS error'}",
        }

    if completed.returncode != 0:
        return {
            "available": False,
            "status": "error",
            "version": None,
            "returncode": completed.returncode,
            "error": "non-zero exit code",
        }

    first_line = (completed.stdout or completed.stderr or "").splitlines()
    version = None
    if first_line:
        match = _VERSION_PATTERN.search(first_line[0])
        if match:
            version = match.group(1)
    return {"available": True, "status": "ok", "version": version}


def _memory_info() -> dict[str, int]:
    import psutil

    memory = psutil.virtual_memory()
    return {"total_bytes": int(memory.total), "available_bytes": int(memory.available)}


def _disk_info(workspace: Path) -> dict[str, int]:
    usage = shutil.disk_usage(workspace)
    return {
        "total_bytes": int(usage.total),
        "used_bytes": int(usage.used),
        "free_bytes": int(usage.free),
    }


def collect_environment(workspace: Path | str | None = None) -> dict[str, Any]:
    """Build a JSON-serialisable environment report for ``workspace``."""

    base = Path(workspace) if workspace is not None else Path.cwd()
    return {
        "schema_version": SCHEMA_VERSION,
        "python": {
            "version": platform.python_version(),
            "implementation": platform.python_implementation(),
            "major": sys.version_info.major,
            "minor": sys.version_info.minor,
            "micro": sys.version_info.micro,
        },
        "platform": {
            "system": platform.system(),
            "release": platform.release(),
            "machine": platform.machine(),
        },
        "libraries": {name: library_info(name) for name in REQUIRED_LIBRARIES},
        "tools": {
            "ffmpeg": probe_tool("ffmpeg"),
            "ffprobe": probe_tool("ffprobe"),
        },
        "memory": _memory_info(),
        "disk": _disk_info(base),
    }


def render_report(report: dict[str, Any] | None = None) -> str:
    """Return the report as pretty-printed JSON."""

    payload = report if report is not None else collect_environment()
    return json.dumps(payload, indent=2, ensure_ascii=False)


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point for ``python -m mymusicvideo.environment``."""

    del argv  # no commands or arguments are supported by design
    print(render_report())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
