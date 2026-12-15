"""Preflight checks for Resource Guard."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

from .config import Config
from .metrics import read_host_metrics


@dataclass
class CheckResult:
    ok: bool
    name: str
    message: str


def run_preflight(config: Config, output_path: str = "/", required_controllers_available: Optional[List[str]] = None) -> List[CheckResult]:
    m = read_host_metrics(output_path)
    T = config.thresholds
    results: List[CheckResult] = []

    # RAM
    min_ram = T["min_mem_available_bytes"]
    if m.mem_available_bytes >= min_ram:
        results.append(CheckResult(True, "mem_available", f"MemAvailable {m.mem_available_bytes} >= {min_ram}"))
    else:
        results.append(CheckResult(False, "mem_available", f"MemAvailable {m.mem_available_bytes} < {min_ram}"))

    # Swap admission
    swap_pct = m.swap_used_percent
    limit = T["swap_admission_percent"]
    if swap_pct <= limit:
        results.append(CheckResult(True, "swap", f"Swap {swap_pct:.1f}% <= {limit}%"))
    else:
        results.append(CheckResult(False, "swap", f"Swap {swap_pct:.1f}% > {limit}%"))

    # Disk
    min_disk = T["min_disk_bytes"]
    if m.disk_free_bytes >= min_disk:
        results.append(CheckResult(True, "disk", f"Disk free {m.disk_free_bytes} >= {min_disk}"))
    else:
        results.append(CheckResult(False, "disk", f"Disk free {m.disk_free_bytes} < {min_disk}"))

    # Inodes
    min_inode_pct = T["min_inode_percent_free"]
    if m.inode_free_percent >= min_inode_pct:
        results.append(CheckResult(True, "inodes", f"Inode free {m.inode_free_percent:.1f}% >= {min_inode_pct}%"))
    else:
        results.append(CheckResult(False, "inodes", f"Inode free {m.inode_free_percent:.1f}% < {min_inode_pct}%"))

    # PSI (warning-level admission? use some avg10)
    psi_limit = T["memory_psi_some_wait_percent"]
    if m.memory_psi_some_avg10 < psi_limit:
        results.append(CheckResult(True, "memory_psi", f"Memory PSI some {m.memory_psi_some_avg10} < {psi_limit}"))
    else:
        results.append(CheckResult(False, "memory_psi", f"Memory PSI some {m.memory_psi_some_avg10} >= {psi_limit}"))

    # Controllers
    if required_controllers_available is None:
        from .cgroup import controller_available
        avail = [c for c in config.required_controllers if controller_available(c)]
    else:
        avail = required_controllers_available
    missing = [c for c in config.required_controllers if c not in avail]
    if not missing:
        results.append(CheckResult(True, "controllers", f"Required controllers available: {config.required_controllers}"))
    else:
        results.append(CheckResult(False, "controllers", f"Missing required controllers: {missing}"))

    return results
