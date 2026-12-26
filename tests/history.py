"""Replay seeded graph edits, visibility changes and interrupted exports."""

import copy
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile

from check import EXPORT, PROGRAM, MAP, PVC, item, inventory, obj, page, resources


def owner(node):
    fields = EXPORT["pick"](node["metadata"], "name uid")
    return dict(apiVersion="v1", kind=node["kind"], **fields)


def removed(rows, initial, visible):
    gone = set(initial)
    while True:
        old = len(gone)
        for i in visible:
            if rows[i] and set(rows[i]) <= gone:
                gone.add(i)
        if old == len(gone):
            return {i for i in (2, 3) if i in gone}


def history(rng, path):
    raw = inventory()
    hidden = [obj("Secret", "h" + str(i)) for i in range(4)]
    raw["lists"].append(resources("secrets", *hidden))
    raw["expected"].append("v1/secrets")
    nodes = page(raw, MAP)["items"] + page(raw, PVC)["items"] + hidden
    rows = [[] for _ in nodes]
    for _ in range(14):
        i = rng.randrange(len(nodes))
        rows[i] = rng.sample([j for j in range(len(nodes)) if i != j], rng.randrange(4))
    for i, parents in enumerate(rows):
        nodes[i]["metadata"]["ownerReferences"] = [owner(nodes[j]) for j in parents]
    root = rng.randrange(2)
    target = "cm/lab/" + nodes[root]["metadata"]["name"]

    def check(data, expected):
        path.write_bytes(data)
        run = subprocess.run([PROGRAM, "--inventory", str(path), target], text=True,
                             capture_output=True, timeout=8)
        assert run.returncode == expected, (rows, target, expected, run)
        assert ("Nothing is lost" in run.stdout) == (expected == 0)

    def code(lost):
        return 2 if 3 in lost else int(bool(lost))

    original = json.dumps(raw).encode()
    full = removed(rows, [root], range(8))
    check(original, code(full))
    cut = rng.randrange(len(original))
    check(original[:cut], 3)
    view = copy.deepcopy(raw)
    view.update(apiVersion="claimloss/v2", namespace="lab", unavailable=["v1/secrets"])
    view["lists"].pop()
    minimum = removed(rows, [root], range(4))
    maximum = removed(rows, [root, 4, 5, 6, 7], range(4))
    assert minimum <= full <= maximum
    check(json.dumps(view).encode(), code(full) if minimum == maximum else 3)
    view["apiVersion"] = "claimloss/v99"
    check(json.dumps(view).encode(), 3)
    item(raw, PVC)["metadata"]["uid"] = "recreated"
    # A replaced claim can invalidate either an owner link or a binding.
    if 3 in full:
        check(json.dumps(raw).encode(), 3)
    check(original, code(full))


if __name__ == "__main__":
    rng = random.Random(2612)
    count = int(sys.argv[1]) if len(sys.argv) > 1 else 250
    with tempfile.TemporaryDirectory() as folder:
        for _ in range(count):
            history(rng, Path(folder) / "snapshot")
    print(count, "histories matched")
