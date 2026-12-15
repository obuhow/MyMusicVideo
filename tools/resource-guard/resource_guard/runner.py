"""Main execution orchestration for Resource Guard."""

from __future__ import annotations

import os
import subprocess
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional

from .cgroup import (
    build_systemd_properties,
    cgroup_path_for_unit,
    controller_available,
    make_unit_name,
    run_with_systemd,
    stop_unit,
    systemd_available,
)
from .config import Config
from .exitcodes import (
    BLOCKED_RESOURCE,
    CGROUP_UNAVAILABLE,
    GUARD_ERROR,
    OK,
    STOPPED_CRITICAL,
    TIMEOUT,
)
from .lock import ResourceLock
from .metrics import read_host_metrics
from .monitor import CriticalDecision, is_critical, sample
from .preflight import run_preflight
from .resource_log import make_entry, write_log_entry


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def run_guarded(
    config: Config,
    project: str,
    task: str,
    category: str,
    command: List[str],
    timeout: Optional[int] = None,
    output_path: str = "/",
) -> int:
    if timeout is None:
        timeout = config.timeout_for(category)

    run_id = str(uuid.uuid4())
    started_at = _now_iso()
    t0 = time.time()

    # Lock
    lock = ResourceLock(config.lock_file())
    try:
        lock.acquire(blocking=False)
    except Exception:
        print(f"BLOCKED_RESOURCE: lock busy ({config.lock_file()})")
        ended_at = _now_iso()
        _write_log(
            config,
            run_id,
            project,
            task,
            category,
            Path(command[0]).name if command else "",
            len(command),
            started_at,
            ended_at,
            time.time() - t0,
            80,
            "lock_busy",
            {},
            [],
        )
        return 80

    degraded: List[str] = []
    peaks = {
        "mem_available_min_bytes": None,
        "swap_max_percent": 0.0,
        "disk_min_bytes": None,
        "memory_psi_some_max": 0.0,
        "memory_psi_full_max": 0.0,
        "cgroup_memory_peak_bytes": None,
    }

    exit_code = GUARD_ERROR
    stop_reason = "unknown"

    try:
        # Controller availability
        if not systemd_available():
            print("BLOCKED_RESOURCE: systemd-run unavailable")
            exit_code = CGROUP_UNAVAILABLE
            stop_reason = "systemd_unavailable"
            return exit_code

        missing_required = [c for c in config.required_controllers if not controller_available(c)]
        if missing_required:
            print(f"BLOCKED_RESOURCE: missing required controllers {missing_required}")
            exit_code = CGROUP_UNAVAILABLE
            stop_reason = f"missing_controllers:{missing_required}"
            return exit_code

        # Optional controllers degraded
        for c in config.optional_controllers:
            if not controller_available(c):
                degraded.append(c)

        # Preflight
        pf = run_preflight(config, output_path, [c for c in config.required_controllers if controller_available(c)])
        failed = [r for r in pf if not r.ok]
        if failed:
            for r in failed:
                print(f"BLOCKED_RESOURCE: preflight failed: {r.name}: {r.message}")
            exit_code = 2  # BLOCKED_RESOURCE
            stop_reason = "preflight_failed:" + ",".join(r.name for r in failed)
            return exit_code

        cpu_available = "cpu" in (config.required_controllers + config.optional_controllers) and controller_available("cpu")

        unit = make_unit_name()
        properties = build_systemd_properties(config, cpu_available)
        # job env
        env = {
            "CMAKE_BUILD_PARALLEL_LEVEL": str(config.limits.get("max_jobs", 2)),
            "MAKEFLAGS": f"-j{config.limits.get('max_jobs', 2)}",
            "CTEST_PARALLEL_LEVEL": "1",
            "OMP_NUM_THREADS": "1",
            "OPENBLAS_NUM_THREADS": "1",
            "MKL_NUM_THREADS": "1",
        }
        max_jobs = config.limits.get("max_jobs", 2)

        proc = run_with_systemd(unit, command, properties, cwd=os.getcwd(), env=env)
        # fix env job count already in env param? run_with_systemd ignores max_jobs but uses env; ensure makeflags
        _ = max_jobs

        cgroup_path = None
        # try find cgroup path shortly
        time.sleep(0.5)
        cgroup_path = cgroup_path_for_unit(unit)

        stop_event = threading.Event()
        critical_holder = {"reason": None}

        def monitor():
            nonlocal peaks
            prev_events = None
            while not stop_event.is_set():
                try:
                    s = sample(config, output_path, cgroup_path)
                except Exception:
                    time.sleep(config.monitor_interval_seconds)
                    continue
                # update peaks
                if peaks["mem_available_min_bytes"] is None or s.host.mem_available_bytes < peaks["mem_available_min_bytes"]:
                    peaks["mem_available_min_bytes"] = s.host.mem_available_bytes
                if s.host.swap_used_percent > peaks["swap_max_percent"]:
                    peaks["swap_max_percent"] = s.host.swap_used_percent
                if peaks["disk_min_bytes"] is None or s.host.disk_free_bytes < peaks["disk_min_bytes"]:
                    peaks["disk_min_bytes"] = s.host.disk_free_bytes
                if s.host.memory_psi_some_avg10 > peaks["memory_psi_some_max"]:
                    peaks["memory_psi_some_max"] = s.host.memory_psi_some_avg10
                if s.host.memory_psi_full_avg10 > peaks["memory_psi_full_max"]:
                    peaks["memory_psi_full_max"] = s.host.memory_psi_full_avg10
                if s.cgroup_current is not None:
                    if peaks["cgroup_memory_peak_bytes"] is None or s.cgroup_current > peaks["cgroup_memory_peak_bytes"]:
                        peaks["cgroup_memory_peak_bytes"] = s.cgroup_current

                dec = is_critical(config, s, prev_events)
                prev_events = s.cgroup_events
                if dec.critical:
                    # confirm
                    confirmed = True
                    for _ in range(config.confirm_critical_samples - 1):
                        time.sleep(config.confirm_critical_delay_seconds)
                        s2 = sample(config, output_path, cgroup_path)
                        dec2 = is_critical(config, s2, prev_events)
                        if not dec2.critical:
                            confirmed = False
                            break
                        prev_events = s2.cgroup_events
                    if confirmed:
                        critical_holder["reason"] = dec.reason
                        stop_event.set()
                        try:
                            stop_unit(unit, config.grace_period_seconds)
                        except Exception:
                            pass
                        return
                time.sleep(config.monitor_interval_seconds)

        mon_thread = threading.Thread(target=monitor, daemon=True)
        mon_thread.start()

        # Wait for process with timeout
        try:
            rc = proc.wait(timeout=timeout)
            exit_code = rc
            stop_reason = "completed"
        except subprocess.TimeoutExpired:
            stop_reason = "timeout"
            exit_code = TIMEOUT
            try:
                stop_unit(unit, config.grace_period_seconds)
            except Exception:
                pass
            try:
                proc.wait(timeout=config.grace_period_seconds + 5)
            except subprocess.TimeoutExpired:
                try:
                    proc.kill()
                except Exception:
                    pass

        stop_event.set()
        mon_thread.join(timeout=5)

        # If critical triggered, set exit code
        if critical_holder["reason"]:
            stop_reason = f"critical:{critical_holder['reason']}"
            exit_code = STOPPED_CRITICAL

        # Ensure process gone
        try:
            if proc.poll() is None:
                stop_unit(unit, config.grace_period_seconds)
        except Exception:
            pass

    except SystemExit:
        raise
    except Exception as exc:
        print(f"GUARD_ERROR: {exc}")
        exit_code = GUARD_ERROR
        stop_reason = f"exception:{exc}"
    finally:
        lock.release()
        ended_at = _now_iso()
        duration = time.time() - t0
        # sanitize command name
        cmd_name = Path(command[0]).name if command else ""
        try:
            _write_log(
                config,
                run_id,
                project,
                task,
                category,
                cmd_name,
                len(command),
                started_at,
                ended_at,
                duration,
                exit_code,
                stop_reason,
                peaks,
                degraded,
            )
        except Exception:
            pass

    return exit_code


def _write_log(config, run_id, project, task, category, command_name, argc, started_at, ended_at, duration, exit_code, stop_reason, peaks, degraded):
    from .resource_log import write_log_entry, make_entry

    entry = make_entry(
        version=config.version,
        policy_version=config.policy_version,
        run_id=run_id,
        project=project,
        task=task,
        category=category,
        command_name=command_name,
        argc=argc,
        cwd=os.getcwd(),
        started_at=started_at,
        ended_at=ended_at,
        duration_seconds=duration,
        exit_code=exit_code,
        stop_reason=stop_reason,
        peaks=peaks,
        degraded=degraded,
    )
    write_log_entry(config.log_file(), entry)
