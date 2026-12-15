import json
import tempfile
import unittest
from pathlib import Path

from resource_guard.config import load_config, DEFAULT_CONFIG


class TestConfig(unittest.TestCase):
    def test_defaults(self):
        c = load_config(None)
        self.assertEqual(c.thresholds["min_mem_available_bytes"], 5 * 1024**3)
        self.assertEqual(c.limits["memory_max_bytes"], 4 * 1024**3)

    def test_load_override(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "c.json"
            p.write_text(json.dumps({"limits": {"max_jobs": 1}}))
            c = load_config(str(p))
            self.assertEqual(c.limits["max_jobs"], 1)
            # defaults preserved
            self.assertEqual(c.limits["tasks_max"], 1024)

    def test_timeout_for(self):
        c = load_config(None)
        self.assertEqual(c.timeout_for("build"), 1800)
        self.assertEqual(c.timeout_for("nope"), 300)


if __name__ == "__main__":
    unittest.main()
