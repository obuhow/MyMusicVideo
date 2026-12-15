"""Configuration loading and validation for Resource Guard."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

DEFAULT_CONFIG: Dict[str, Any] = {
    "version": "1.0.0",
    "policy_version": "RG-002-v1",
    "lock_path": None,
    "log_path": None,
    "required_controllers": ["memory", "pids"],
    "optional_controllers": ["cpu", "io"],
    "thresholds": {
        "min_mem_available_bytes": 5 * 1024**3,
        "critical_mem_available_bytes": 3 * 1024**3,
        "swap_admission_percent": 80,
        "swap_stop_percent": 90,
        "min_disk_bytes": 15 * 1024**3,
        "min_inode_percent_free": 5,
        "memory_psi_some_wait_percent": 10,
        "memory_psi_full_critical_percent": 5,
    },
    "limits": {
        "cpu_quota_percent": 400,
        "memory_high_bytes": 3 * 1024**3,
        "memory_max_bytes": 4 * 1024**3,
        "memory_swap_max_bytes": 512 * 1024**2,
        "tasks_max": 1024,
        "max_jobs": 2,
    },
    "timeouts": {
        "default": 300,
        "build": 1800,
        "test": 600,
        "witness": 3600,
    },
    "monitor_interval_seconds": 3,
    "grace_period_seconds": 10,
    "confirm_critical_samples": 2,
    "confirm_critical_delay_seconds": 1,
}


@dataclass
class Config:
    version: str = "1.0.0"
    policy_version: str = "RG-002-v1"
    lock_path: Optional[str] = None
    log_path: Optional[str] = None
    required_controllers: List[str] = field(default_factory=lambda: ["memory", "pids"])
    optional_controllers: List[str] = field(default_factory=lambda: ["cpu", "io"])
    thresholds: Dict[str, Any] = field(default_factory=dict)
    limits: Dict[str, Any] = field(default_factory=dict)
    timeouts: Dict[str, Any] = field(default_factory=dict)
    monitor_interval_seconds: int = 3
    grace_period_seconds: int = 10
    confirm_critical_samples: int = 2
    confirm_critical_delay_seconds: int = 1

    def __post_init__(self):
        for key in ("thresholds", "limits", "timeouts"):
            base = DEFAULT_CONFIG[key]
            current = getattr(self, key)
            merged = dict(base)
            merged.update(current or {})
            setattr(self, key, merged)

    def timeout_for(self, category: str) -> int:
        return int(self.timeouts.get(category, self.timeouts.get("default", 300)))

    def lock_file(self) -> Path:
        if self.lock_path:
            return Path(self.lock_path).expanduser()
        runtime = os.environ.get("XDG_RUNTIME_DIR")
        base = Path(runtime) if runtime else Path.home() / ".cache" / "sdd-resource-guard"
        return base / "resource.lock"

    def log_file(self) -> Path:
        if self.log_path:
            return Path(self.log_path).expanduser()
        state = os.environ.get("XDG_STATE_HOME")
        base = Path(state) if state else Path.home() / ".local" / "state" / "sdd-resource-guard"
        return base / "resource.log"


def load_config(path: Optional[str]) -> Config:
    if path is None:
        return Config(**{k: v for k, v in DEFAULT_CONFIG.items() if k in Config.__dataclass_fields__})
    p = Path(path).expanduser()
    with p.open("r", encoding="utf-8") as f:
        data = json.load(f)
    # merge with defaults
    merged = dict(DEFAULT_CONFIG)
    for key, value in data.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            m = dict(merged[key])
            m.update(value)
            merged[key] = m
        else:
            merged[key] = value
    # only pass known fields
    known = set(Config.__dataclass_fields__)
    kwargs = {k: v for k, v in merged.items() if k in known}
    return Config(**kwargs)