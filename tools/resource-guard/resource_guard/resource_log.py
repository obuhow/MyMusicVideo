"""Structured resource logging with rotation."""

from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

MAX_BYTES = 10 * 1024 * 1024
MAX_FILES = 5


def _boot_id() -> str:
    try:
        return Path("/proc/sys/kernel/random/boot_id").read_text(encoding="utf-8").strip()
    except OSError:
        return "unknown"


def _rotate(path: Path) -> None:
    if not path.exists():
        return
    if path.stat().st_size < MAX_BYTES:
        return
    # shift
    for i in range(MAX_FILES - 1, 0, -1):
        src = Path(f"{path}.{i}")
        dst = Path(f"{path}.{i+1}")
        if src.exists():
            try:
                src.replace(dst)
            except OSError:
                pass
    try:
        path.replace(Path(f"{path}.1"))
    except OSError:
        pass


def write_log_entry(path: Path, entry: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    _rotate(path)
    # Ensure no sensitive command args: caller should pass sanitized.
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        f.flush()
        os.fsync(f.fileno())


def make_entry(
    version: str,
    policy_version: str,
    run_id: str,
    project: str,
    task: str,
    category: str,
    command_name: str,
    argc: int,
    cwd: str,
    started_at: str,
    ended_at: str,
    duration_seconds: float,
    exit_code: int,
    stop_reason: str,
    peaks: Dict[str, Any],
    degraded: List[str],
) -> Dict[str, Any]:
    return {
        "timestamp": ended_at,
        "started_at": started_at,
        "boot_id": _boot_id(),
        "version": version,
        "policy_version": policy_version,
        "run_id": run_id,
        "project": project,
        "task_id": task,
        "category": category,
        "command": command_name,
        "argc": argc,
        "cwd": cwd,
        "duration_seconds": round(duration_seconds, 3),
        "exit_code": exit_code,
        "stop_reason": stop_reason,
        "peaks": peaks,
        "degraded": degraded,
    }
