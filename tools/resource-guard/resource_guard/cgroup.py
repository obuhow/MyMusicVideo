"""cgroup v2 / systemd integration helpers."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import Dict, List, Optional, Tuple


def user_slice_controllers() -> List[str]:
    uid = os.getuid()
    path = Path(f"/sys/fs/cgroup/user.slice/user-{uid}.slice")
    controllers_file = path / "cgroup.controllers"
    try:
        return controllers_file.read_text(encoding="utf-8").split()
    except OSError:
        # Fall back to root controllers.
        try:
            return Path("/sys/fs/cgroup/cgroup.controllers").read_text(encoding="utf-8").split()
        except OSError:
            return []


def controller_available(controller: str) -> bool:
    return controller in user_slice_controllers()


def available_controllers() -> List[str]:
    return user_slice_controllers()


def build_systemd_properties(config, cpu_available: bool) -> List[str]:
    props: List[str] = []
    L = config.limits
    T = config.thresholds
    props.append(f"MemoryHigh={L['memory_high_bytes']}")
    props.append(f"MemoryMax={L['memory_max_bytes']}")
    props.append(f"MemorySwapMax={L['memory_swap_max_bytes']}")
    props.append(f"TasksMax={L['tasks_max']}")
    if cpu_available:
        props.append(f"CPUQuota={L['cpu_quota_percent']}%")
    return props


def systemd_available() -> bool:
    return shutil.which("systemd-run") is not None and shutil.which("systemctl") is not None


def make_unit_name(prefix: str = "rg") -> str:
    import time
    import random
    return f"{prefix}-{int(time.time()*1000)}-{random.randrange(1000, 9999)}"


def run_with_systemd(
    unit: str,
    command: List[str],
    properties: List[str],
    cwd: Optional[str] = None,
    env: Optional[Dict[str, str]] = None,
) -> subprocess.Popen:
    cmd = ["systemd-run", "--user", "--scope", "--quiet", f"--unit={unit}"]
    for p in properties:
        cmd.append(f"--property={p}")
    cmd.append("--")
    cmd.extend(command)
    full_env = dict(os.environ)
    if env:
        full_env.update(env)
    # Cooperative parallelism hints.
    full_env.setdefault("CMAKE_BUILD_PARALLEL_LEVEL", str(2))
    full_env.setdefault("MAKEFLAGS", "-j2")
    full_env.setdefault("CTEST_PARALLEL_LEVEL", "1")
    full_env.setdefault("OMP_NUM_THREADS", "1")
    full_env.setdefault("OPENBLAS_NUM_THREADS", "1")
    full_env.setdefault("MKL_NUM_THREADS", "1")
    return subprocess.Popen(
        cmd,
        cwd=cwd,
        env=full_env,
        stdout=None,
        stderr=None,
    )


def stop_unit(unit: str, grace: int = 10) -> None:
    # Try graceful SIGTERM, then SIGKILL.
    try:
        subprocess.run(
            ["systemctl", "--user", "kill", "--signal=SIGTERM", f"{unit}.scope"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=5,
        )
    except Exception:
        pass
    # wait grace
    import time
    deadline = time.time() + grace
    while time.time() < deadline:
        r = subprocess.run(
            ["systemctl", "--user", "is-active", f"{unit}.scope"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        if r.returncode != 0:
            return
        time.sleep(1)
    # force
    try:
        subprocess.run(
            ["systemctl", "--user", "kill", "--signal=SIGKILL", f"{unit}.scope"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=5,
        )
    except Exception:
        pass
    try:
        subprocess.run(
            ["systemctl", "--user", "stop", f"{unit}.scope"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=5,
        )
    except Exception:
        pass


def cgroup_path_for_unit(unit: str) -> Optional[str]:
    # Best-effort: find cgroup dir by unit name.
    for root, dirs, files in os.walk("/sys/fs/cgroup"):
        if unit in root:
            # ensure memory.current exists
            if (Path(root) / "memory.current").exists():
                return root
    return None
