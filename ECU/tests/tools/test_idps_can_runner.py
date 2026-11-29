"""Exercise real child termination used by the CAN fault-injection runner."""
import importlib.util
import os
from pathlib import Path
import signal
import subprocess
import sys
import unittest


ROOT = Path(__file__).resolve().parents[3]
SPEC = importlib.util.spec_from_file_location(
    "idps_can_runner", ROOT / "ECU/tests/integration/idps_can.py"
)
RUNNER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(RUNNER)


class IdpsCanRunnerTest(unittest.TestCase):
    def test_crash_injection_does_not_wait_for_graceful_shutdown(self):
        # The old runuser/TERM wait outlasted the Gateway's two-second run.
        # A real child with a delayed TERM handler reproduces that boundary.
        child = subprocess.Popen(
            [sys.executable, "-c", """
import signal, time
def terminate(_signum, _frame):
    time.sleep(2)
    raise SystemExit(0)
signal.signal(signal.SIGTERM, terminate)
print('ready', flush=True)
signal.pause()
"""],
            stdout=subprocess.PIPE, text=True, start_new_session=True,
        )
        try:
            self.assertEqual(child.stdout.readline().strip(), "ready")
            RUNNER.stop(child, abrupt=True)
            self.assertEqual(child.returncode, -signal.SIGKILL)
        finally:
            if child.poll() is None:
                os.killpg(child.pid, signal.SIGKILL)
                child.wait(timeout=5)
            child.stdout.close()

    def test_cleanup_still_allows_graceful_child_exit(self):
        child = subprocess.Popen(
            [sys.executable, "-c", """
import signal
def terminate(_signum, _frame):
    raise SystemExit(0)
signal.signal(signal.SIGTERM, terminate)
print('ready', flush=True)
signal.pause()
"""],
            stdout=subprocess.PIPE, text=True, start_new_session=True,
        )
        try:
            self.assertEqual(child.stdout.readline().strip(), "ready")
            RUNNER.stop(child)
            self.assertEqual(child.returncode, 0)
        finally:
            if child.poll() is None:
                os.killpg(child.pid, signal.SIGKILL)
                child.wait(timeout=5)
            child.stdout.close()


if __name__ == "__main__":
    unittest.main()
