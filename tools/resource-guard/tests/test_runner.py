import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from resource_guard.config import load_config
from resource_guard.runner import run_guarded


def write_config(d, extra=None):
    base = {
        "required_controllers": ["memory", "pids"],
        "optional_controllers": ["cpu", "io"],
        "thresholds": {
            "min_mem_available_bytes": 1,
            "critical_mem_available_bytes": 1,
            "swap_admission_percent": 100,
            "swap_stop_percent": 100,
            "min_disk_bytes": 1,
            "min_inode_percent_free": 0,
            "memory_psi_some_wait_percent": 100,
            "memory_psi_full_critical_percent": 100,
        },
        "limits": {
            "cpu_quota_percent": 400,
            "memory_high_bytes": 3 * 1024**3,
            "memory_max_bytes": 4 * 1024**3,
            "memory_swap_max_bytes": 512 * 1024**2,
            "tasks_max": 1024,
            "max_jobs": 1,
        },
        "timeouts": {"default": 30, "build": 30, "test": 30, "witness": 30},
        "monitor_interval_seconds": 1,
        "grace_period_seconds": 3,
        "confirm_critical_samples": 1,
        "confirm_critical_delay_seconds": 0,
    }
    if extra:
        # deep merge shallow
        for k, v in extra.items():
            if isinstance(v, dict) and isinstance(base.get(k), dict):
                base[k].update(v)
            else:
                base[k] = v
    p = Path(d) / "cfg.json"
    p.write_text(json.dumps(base))
    return str(p)


class TestRunner(unittest.TestCase):
    def test_normal_completion(self):
        with tempfile.TemporaryDirectory() as d:
            cfg = write_config(d)
            config = load_config(cfg)
            rc = run_guarded(config, "test", "t1", "default", ["true"], timeout=30, output_path="/")
            self.assertEqual(rc, 0)

    def test_exit_code_propagation(self):
        with tempfile.TemporaryDirectory() as d:
            cfg = write_config(d)
            config = load_config(cfg)
            rc = run_guarded(config, "test", "t2", "default", ["bash", "-c", "exit 7"], timeout=30, output_path="/")
            self.assertEqual(rc, 7)

    def test_timeout(self):
        with tempfile.TemporaryDirectory() as d:
            cfg = write_config(d)
            config = load_config(cfg)
            rc = run_guarded(config, "test", "t3", "default", ["sleep", "10"], timeout=1, output_path="/")
            self.assertEqual(rc, 3)

    def test_unavailable_controller(self):
        with tempfile.TemporaryDirectory() as d:
            cfg = write_config(d, {"required_controllers": ["memory", "pids", "cpu"]})
            config = load_config(cfg)
            # The cpu controller is optional by default and may be delegated on
            # some hosts; force the missing-controller branch deterministically.
            with patch(
                "resource_guard.runner.controller_available",
                side_effect=lambda name: name != "cpu",
            ):
                rc = run_guarded(config, "test", "t4", "default", ["true"], timeout=30, output_path="/")
            self.assertEqual(rc, 4)

    def test_lock_release_after_failure(self):
        with tempfile.TemporaryDirectory() as d:
            cfg = write_config(d, {"required_controllers": ["memory", "pids", "cpu"]})
            config = load_config(cfg)
            with patch(
                "resource_guard.runner.controller_available",
                side_effect=lambda name: name != "cpu",
            ):
                rc1 = run_guarded(config, "test", "t5", "default", ["true"], timeout=30, output_path="/")
            self.assertEqual(rc1, 4)
            # now valid config
            cfg2 = write_config(d)
            config2 = load_config(cfg2)
            rc2 = run_guarded(config2, "test", "t6", "default", ["true"], timeout=30, output_path="/")
            self.assertEqual(rc2, 0)

    def test_resource_limit_enforcement(self):
        with tempfile.TemporaryDirectory() as d:
            cfg = write_config(d, {"limits": {"memory_max_bytes": 16 * 1024 * 1024, "memory_high_bytes": 8 * 1024 * 1024, "memory_swap_max_bytes": 0}})
            config = load_config(cfg)
            # allocate 64MB and touch
            rc = run_guarded(config, "test", "t7", "default",
                             ["python3", "-c", "x=bytearray(64*1024*1024); [x.__setitem__(i,1) for i in range(0,len(x),4096)]; import time; time.sleep(2)"],
                             timeout=30, output_path="/")
            self.assertNotEqual(rc, 0)

    def test_concurrent_execution(self):
        with tempfile.TemporaryDirectory() as d:
            cfg = write_config(d)
            # run two in sequence? concurrent via process
            import multiprocessing

            def worker(q):
                from resource_guard.config import load_config
                from resource_guard.runner import run_guarded
                c = load_config(cfg)
                r = run_guarded(c, "test", "tc", "default", ["sleep", "2"], timeout=30, output_path="/")
                q.put(r)

            q1 = multiprocessing.Queue()
            q2 = multiprocessing.Queue()
            p1 = multiprocessing.Process(target=worker, args=(q1,))
            p2 = multiprocessing.Process(target=worker, args=(q2,))
            p1.start()
            time.sleep(0.5)
            p2.start()
            p1.join(30)
            p2.join(30)
            r1 = q1.get(timeout=5)
            r2 = q2.get(timeout=5)
            self.assertTrue({r1, r2} == {0, 80} or r1 == 0 and r2 == 0)
            # At least lock prevents overlap ideally; accept either but log
            # Prefer one blocked:
            self.assertIn(80, (r1, r2))

    def test_log_written(self):
        with tempfile.TemporaryDirectory() as d:
            cfg = write_config(d)
            config = load_config(cfg)
            # redirect log path
            logp = Path(d) / "resource.log"
            config.log_path = str(logp)
            rc = run_guarded(config, "proj", "task9", "default", ["true"], timeout=30, output_path="/")
            self.assertEqual(rc, 0)
            self.assertTrue(logp.exists())
            import json as _j
            lines = logp.read_text().strip().splitlines()
            self.assertGreaterEqual(len(lines), 1)
            entry = _j.loads(lines[-1])
            self.assertEqual(entry["project"], "proj")
            self.assertEqual(entry["task_id"], "task9")
            self.assertNotIn("args", entry)


if __name__ == "__main__":
    unittest.main()
