"""Pad a quiet disposable lab to 5000 objects and time five live previews."""

from concurrent.futures import ThreadPoolExecutor
import json
import subprocess
import time

from controllers import BASE, MAP, create


def count():
    run = subprocess.run(["./inventory"], check=True, capture_output=True, timeout=60)
    saved = json.loads(run.stdout)
    return sum(len(page["items"]) for page in saved["lists"])


def add(i):
    create(BASE + "/bulk/configmaps", MAP, "entry-" + str(i))


if __name__ == "__main__":
    create(BASE, "Namespace", "bulk")
    time.sleep(5)
    before = count()
    assert 0 < before < 5000
    with ThreadPoolExecutor(max_workers=5) as workers:
        list(workers.map(add, range(5000 - before)))
    print("Before padding", before, "start", count())
    for _ in range(5):
        start = time.monotonic()
        run = subprocess.run(["kubectl", "claimloss", "ns/bulk"], check=True,
                             capture_output=True, text=True, timeout=60)
        print(round(time.monotonic() - start, 3))
        assert "No claim, snapshot" in run.stdout
    print("end", count())
