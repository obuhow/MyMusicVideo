import multiprocessing
import os
import tempfile
import time
import unittest

from resource_guard.lock import ResourceLock, LockBusyError


def hold_lock(path, ready, stop):
    from pathlib import Path
    lock = ResourceLock(Path(path))
    lock.acquire(False)
    ready.set()
    stop.wait(10)
    lock.release()


class TestLock(unittest.TestCase):
    def test_concurrent_lock_busy(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "r.lock")
            ready = multiprocessing.Event()
            stop = multiprocessing.Event()
            p = multiprocessing.Process(target=hold_lock, args=(path, ready, stop))
            p.start()
            ready.wait(5)
            lock2 = ResourceLock(Path(path) if False else path)
            # ResourceLock expects Path but works with str? path attr; os.open str ok
            from pathlib import Path
            lock2 = ResourceLock(Path(path))
            with self.assertRaises(LockBusyError):
                lock2.acquire(False)
            stop.set()
            p.join(5)
            self.assertFalse(p.is_alive())

    def test_release_after_failure(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "r.lock")
            from pathlib import Path
            lock = ResourceLock(Path(path))
            lock.acquire(False)
            lock.release()
            # reacquire
            lock2 = ResourceLock(Path(path))
            lock2.acquire(False)
            lock2.release()


if __name__ == "__main__":
    unittest.main()
