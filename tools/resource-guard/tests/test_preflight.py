import unittest
from unittest.mock import patch

from resource_guard.config import load_config
from resource_guard.metrics import HostMetrics
from resource_guard.preflight import run_preflight


class TestPreflight(unittest.TestCase):
    def setUp(self):
        self.config = load_config(None)

    def _metrics(self, **kw):
        base = dict(mem_total_bytes=10*1024**3, mem_available_bytes=6*1024**3,
                    swap_total_bytes=2*1024**3, swap_free_bytes=2*1024**3,
                    disk_free_bytes=20*1024**3, disk_total_bytes=100*1024**3,
                    inode_free=1000, inode_total=10000,
                    memory_psi_some_avg10=0.0, memory_psi_full_avg10=0.0)
        base.update(kw)
        return HostMetrics(**base)

    def test_ok(self):
        with patch("resource_guard.preflight.read_host_metrics", return_value=self._metrics()):
            res = run_preflight(self.config, "/", ["memory", "pids"])
            self.assertTrue(all(r.ok for r in res))

    def test_insufficient_ram(self):
        with patch("resource_guard.preflight.read_host_metrics", return_value=self._metrics(mem_available_bytes=1*1024**3)):
            res = run_preflight(self.config, "/", ["memory", "pids"])
            self.assertFalse(all(r.ok for r in res))
            self.assertTrue(any(r.name == "mem_available" and not r.ok for r in res))

    def test_excessive_swap(self):
        with patch("resource_guard.preflight.read_host_metrics", return_value=self._metrics(swap_free_bytes=int(0.1*2*1024**3))):
            res = run_preflight(self.config, "/", ["memory", "pids"])
            self.assertTrue(any(r.name == "swap" and not r.ok for r in res))

    def test_insufficient_disk(self):
        with patch("resource_guard.preflight.read_host_metrics", return_value=self._metrics(disk_free_bytes=1*1024**3)):
            res = run_preflight(self.config, "/", ["memory", "pids"])
            self.assertTrue(any(r.name == "disk" and not r.ok for r in res))

    def test_unavailable_controller(self):
        with patch("resource_guard.preflight.read_host_metrics", return_value=self._metrics()):
            res = run_preflight(self.config, "/", ["memory"])  # pids missing
            self.assertTrue(any(r.name == "controllers" and not r.ok for r in res))


if __name__ == "__main__":
    unittest.main()
