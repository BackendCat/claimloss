"""Interrupt our own preview after the local proxy opens."""

import os
from pathlib import Path
import signal
import subprocess
import tempfile
import time


def wait(until):
    for _ in range(2000):
        if until():
            return
        time.sleep(0.002)
    raise TimeoutError("proxy socket")


def interrupt(folder, sig):
    env = dict(os.environ, TMPDIR=str(folder.resolve()))
    with subprocess.Popen(["claimloss", "ns/demo"], env=env, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE) as preview:
        wait(lambda: any(folder.glob("*/api")))
        preview.send_signal(sig)
        assert preview.wait(timeout=10) != 0
        wait(lambda: not list(folder.iterdir()))
        print(sig.name, "empty temporary directory")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(dir=".") as tmp:
        for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGKILL):
            interrupt(Path(tmp), sig)
