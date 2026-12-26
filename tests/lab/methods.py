"""After access.py, inspect server audit events for the preview identity."""

from pathlib import Path
import json
import os
import subprocess
import time


def check():
    path = Path("audit.log")
    start = path.stat().st_size
    env = dict(os.environ, PATH=str(Path("try-cluster-admin").resolve()) + ":" + os.environ["PATH"])
    selector = ["-n", "demo", "cm", "-l"]
    for args, status in [(["ns/demo"], 2), (selector + ["app=none"], 3), (selector + ["app=sample"], 2)]:
        run = subprocess.run(["./kubectl", "claimloss", *args], env=env,
                             capture_output=True, timeout=35)
        assert run.returncode == status, run
        if status == 2:
            assert b"Pod/demo/collector" in run.stdout, run
    time.sleep(1)
    events = [json.loads(line) for line in path.read_bytes()[start:].splitlines()]
    events = [e for e in events if e.get("impersonatedUser", {}).get("username") == "try-cluster-admin"]
    verbs = {event["verb"] for event in events}
    assert verbs == {"get", "list"}, verbs
    paths = [e["requestURI"] for e in events]
    assert "/apis" in paths and any("labelSelector=" in p for p in paths)
    assert any(p.startswith("/api/v1/persistentvolumeclaims?") for p in paths)
    print("Audit events", len(paths), sorted(verbs))


if __name__ == "__main__":
    check()
