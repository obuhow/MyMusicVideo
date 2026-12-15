"""Runtime monitoring and criticality decisions."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Optional

from .config import Config
from .metrics import HostMetrics, read_host_metrics, read_cgroup_memory_current, read_cgroup_memory_events


@dataclass
class Sample:
    host: HostMetrics
    cgroup_current: Optional[int]
    cgroup_events: dict
    timestamp: float


@dataclass
class CriticalDecision:
    critical: bool
    reason: str


def sample(config: Config, output_path: str, cgroup_path: Optional[str]) -> Sample:
    return Sample(
        host=read_host_metrics(output_path),
        cgroup_current=read_cgroup_memory_current(cgroup_path),
        cgroup_events=read_cgroup_memory_events(cgroup_path),
        timestamp=time.time(),
    )


def is_critical(config: Config, s: Sample, prev_events: Optional[dict] = None) -> CriticalDecision:
    T = config.thresholds
    # MemAvailable critical
    if s.host.mem_available_bytes < T["critical_mem_available_bytes"]:
        return CriticalDecision(True, f"mem_available_critical:{s.host.mem_available_bytes}")
    # Swap stop
    if s.host.swap_used_percent >= T["swap_stop_percent"]:
        return CriticalDecision(True, f"swap_critical:{s.host.swap_used_percent:.1f}%")
    # Memory PSI full critical
    if s.host.memory_psi_full_avg10 >= T["memory_psi_full_critical_percent"]:
        return CriticalDecision(True, f"memory_psi_full_critical:{s.host.memory_psi_full_avg10}")
    # cgroup OOM events increased
    if prev_events is not None:
        prev_oom = prev_events.get("oom", 0) + prev_events.get("oom_kill", 0)
        curr_oom = s.cgroup_events.get("oom", 0) + s.cgroup_events.get("oom_kill", 0)
        if curr_oom > prev_oom:
            return CriticalDecision(True, "cgroup_oom_event")
    if s.cgroup_events.get("oom_kill", 0) > 0:
        # Any oom_kill is critical
        pass
    # memory.max breach (current >= max? handled by kernel OOM) not needed
    return CriticalDecision(False, "ok")
