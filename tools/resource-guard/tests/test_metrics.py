import unittest
from unittest.mock import patch

from resource_guard.metrics import HostMetrics


class TestMetrics(unittest.TestCase):
    def test_swap_percent_no_swap(self):
        m = HostMetrics(0, 0, 0, 0, 0, 0, 0, 0)
        self.assertEqual(m.swap_used_percent, 0.0)

    def test_swap_percent(self):
        m = HostMetrics(0, 0, 1000, 250, 0, 0, 0, 0)
        self.assertAlmostEqual(m.swap_used_percent, 75.0)

    def test_inode_percent(self):
        m = HostMetrics(0, 0, 0, 0, 0, 0, 10, 100)
        self.assertAlmostEqual(m.inode_free_percent, 10.0)


if __name__ == "__main__":
    unittest.main()
