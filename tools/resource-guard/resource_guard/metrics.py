"""Read-only host and cgroup metrics."""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Optional


@dataclass
class HostMetrics:
    mem_total_bytes: int
    mem_available_bytes: int
    swap_total_bytes: int
    swap_free_bytes: int
    disk_free_bytes: int
    disk_total_bytes: int
    inode_free: int
    inode_total: int
    memory_psi_some_avg10: float = 0.0
    memory_psi_full_avg10: float = 0.0
    cpu_psi_some_avg10: float = 0.0
    cpu_psi_full_avg10: float = 0.0

    @property
    def swap_used_percent(self) -> float:
        if self.swap_total_bytes <= 0:
            return 0.0
        used = self.swap_total_bytes - self.swap_free_bytes
        return used / self.swap_total_bytes * 100.0

    @property
    def inode_free_percent(self) -> float:
        if self.inode_total <= 0:
            return 100.0
        return self.inode_free / self.inode_total * 100.0


def _read_meminfo() -> Dict[str, int]:
    result: Dict[str, int] = {}
    with open("/proc/meminfo", "r", encoding="utf-8") as f:
        for line in f:
            parts = line.split()
            if len(parts) >= 2:
                key = parts[0].rstrip(":")
                try:
                    result[key] = int(parts[1]) * 1024
                except ValueError:
                    pass
    return result


def _read_psi(resource: str) -> Dict[str, float]:
    # Returns avg10 for some/full if present.
    out = {"some": 0.0, "full": 0.0}
    path = Path(f"/proc/pressure/{resource}")
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return out
    for line in text.splitlines():
        kind = line.split()[0] if line.split() else ""
        if kind not in ("some", "full"):
            continue
        for token in line.split()[1:]:
            if token.startswith("avg10="):
                try:
                    out[kind] = float(token.split("=", 1)[1])
                except ValueError:
                    pass
    return out


def read_host_metrics(path: str = "/") -> HostMetrics:
    mi = _read_meminfo()
    du = shutil.disk_usage(path)
    st = os.statvfs(path)
    inode_total = st.f_files
    inode_free = st.f_ffree
    mem_psi = _read_psi("memory")
    cpu_psi = _read_psi("cpu")
    return HostMetrics(
        mem_total_bytes=mi.get("MemTotal", 0),
        mem_available_bytes=mi.get("MemAvailable", mi.get("MemFree", 0)),
        swap_total_bytes=mi.get("SwapTotal", 0),
        swap_free_bytes=mi.get("SwapFree", 0),
        disk_free_bytes=du.free,
        disk_total_bytes=du.total,
        inode_free=inode_free,
        inode_total=inode_total,
        memory_psi_some_avg10=mem_psi["some"],
        memory_psi_full_avg10=mem_psi["full"],
        cpu_psi_some_avg10=cpu_psi["some"],
        cpu_psi_full_avg10=cpu_psi["full"],
    )


def read_cgroup_memory_events(cgroup_path: Optional[str]) -> Dict[str, int]:
    result: Dict[str, int] = {}
    if not cgroup_path:
        return result
    p = Path(cgroup_path) / "memory.events"
    try:
        for line in p.read_text(encoding="utf-8").splitlines():
            parts = line.split()
            if len(parts) == 2:
                try:
                    result[parts[0]] = int(parts[1])
                except ValueError:
                    pass
    except OSError:
        pass
    return result


def read_cgroup_memory_current(cgroup_path: Optional[str]) -> Optional[int]:
    if not cgroup_path:
        return None
    p = Path(cgroup_path) / "memory.current"
    try:
        return int(p.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return None
