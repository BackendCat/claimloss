"""Compare offline verdicts with the lab server and damaged copies of its lists."""

import copy
import json
from pathlib import Path
import subprocess
import tempfile

from judge import api, BASE, MAP, PVC


def page(raw, kind):
    return next(obj for obj in raw["lists"] if obj["kind"] == kind)


def solo(raw):
    return next(obj for obj in page(raw, PVC)["items"] if obj["metadata"]["name"] == "solo")


def remove(raw, kind, forbidden=False):
    obj = page(raw, kind)
    raw["lists"].remove(obj)
    if forbidden:
        raw["unavailable"].append(obj["apiVersion"] + "/" + obj["resource"])


def check(folder, data, target, result):
    path = folder / "test.json"
    path.write_bytes(data)
    run = subprocess.run(["claimloss", "--inventory", str(path), target],
                         text=True, capture_output=True, timeout=10)
    assert run.returncode == result, run
    assert ("No claim, snapshot" in run.stdout) == (result == 0), run
    if result == 2:
        assert "Claim demo/solo " in run.stdout and "Claim demo/shared " not in run.stdout


def damage(folder):
    raw = json.loads(Path("demo.json").read_bytes())
    actual = api("GET", BASE + "/demo/persistentvolumeclaims/solo")
    parent = api("GET", BASE + "/demo/configmaps/a")
    assert solo(raw)["metadata"]["uid"] == actual["metadata"]["uid"]
    assert actual["metadata"]["ownerReferences"][0]["uid"] == parent["metadata"]["uid"]
    volume = api("GET", "/api/v1/persistentvolumes/" + actual["spec"]["volumeName"])
    assert volume["spec"]["persistentVolumeReclaimPolicy"] == "Delete"
    data = json.dumps(raw).encode()
    check(folder, data, "cm/a", 2)
    check(folder, data, "cm/b", 0)
    for end in [0, 1, len(data) // 2, len(data) - 1]:
        check(folder, data[:end], "cm/a", 3)
    for fault in [
        lambda r: remove(r, PVC),
        lambda r: remove(r, PVC, True),
        lambda r: remove(r, "PersistentVolume", True),
        lambda r: page(r, PVC)["items"].remove(solo(r)),
        lambda r: page(r, PVC)["metadata"].update({"continue": "next"}),
        lambda r: page(r, PVC)["metadata"].pop("resourceVersion"),
        lambda r: solo(r)["metadata"].pop("ownerReferences"),
        lambda r: solo(r)["metadata"]["ownerReferences"][0].update(uid="stale"),
        lambda r: solo(r)["metadata"].update(uid="new"),
        lambda r: remove(r, MAP),
    ]:
        damaged = copy.deepcopy(raw)
        fault(damaged)
        check(folder, json.dumps(damaged).encode(), "cm/a", 3)
    check(folder, data, "cm/a", 2)
    print("Two controls, 14 damaged files refused, intact rerun matched")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as scratch:
        damage(Path(scratch))
