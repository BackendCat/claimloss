"""Run in the disposable lab directory with its generated certificate pair."""

import concurrent.futures
import http.client
import json
from pathlib import Path
import random
import ssl
import subprocess
import sys
import threading
import time

BASE = "/api/v1/namespaces"
PVC = "PersistentVolumeClaim"
MAP = "ConfigMap"
NS = "Namespace"
paths = {NS: "namespaces", MAP: "configmaps", PVC: "persistentvolumeclaims"}
client = threading.local()


def api(method, path, obj=None):
    if not hasattr(client, "connection"):
        context = ssl.create_default_context(cafile="local.crt")
        context.load_cert_chain("local.crt", "local.key")
        client.connection = http.client.HTTPSConnection("127.0.0.1", 26443, context=context, timeout=15)
    encoding = "application/merge-patch+json" if method == "PATCH" else "application/json"
    body = None if obj is None else json.dumps(obj)
    client.connection.request(method, path, body, {"Content-Type": encoding})
    reply = client.connection.getresponse()
    value = json.loads(reply.read())
    # An earlier root can already have collected this one.
    if reply.status == 404 and method == "DELETE":
        return None
    if reply.status >= 300:
        raise RuntimeError(method, path, reply.status, value.get("message"))
    return value


def ref(obj):
    meta = obj["metadata"]
    return dict(apiVersion=obj["apiVersion"], kind=obj["kind"], uid=meta["uid"], name=meta["name"])


def path_of(obj):
    meta = obj["metadata"]
    parent = BASE + "/" + meta["namespace"] if "namespace" in meta else "/api/v1"
    return parent + "/" + paths[obj["kind"]] + "/" + meta["name"]


def scenario(index, stage=False):
    rng = random.Random(2612000 + index)
    name = f"trial-{index}"
    folder = Path(name)
    if (folder / "roots").exists():
        saved = json.loads((folder / "input.json").read_text())
        roots = json.loads((folder / "roots").read_text())
        if stage:
            return
        delete_roots([obj for obj in saved["items"] if obj["metadata"]["uid"] in roots])
        return
    folder.mkdir()
    ns = api("POST", BASE, dict(apiVersion="v1", kind=NS, metadata=dict(name=name)))
    objects = [ns]
    for i in range(rng.randint(3, 8)):
        meta = dict(name=f"m{i}", namespace=name)
        owners = rng.sample(objects[1:], rng.randint(0, min(i, 2)))
        meta["ownerReferences"] = list(map(ref, owners))
        objects.append(api("POST", f"{BASE}/{name}/configmaps", dict(apiVersion="v1", kind=MAP, metadata=meta)))
    if index % 4 == 0:
        objects[1] = api("PATCH", path_of(objects[1]), {"metadata": {"ownerReferences": [ref(objects[2])]}})
        objects[2] = api("PATCH", path_of(objects[2]), {"metadata": {"ownerReferences": [ref(objects[1])]}})

    maps = objects[1:]
    for i in range(3):
        parents = rng.sample(maps, rng.randint(0 if i == 2 else 1, 3))
        meta = dict(name=f"p{i}", namespace=name, ownerReferences=list(map(ref, parents)))
        spec = dict(storageClassName="", accessModes=["ReadWriteOnce"], resources=dict(requests=dict(storage="1Mi")))
        obj = dict(apiVersion="v1", kind=PVC, metadata=meta, spec=spec)
        objects.append(api("POST", f"{BASE}/{name}/persistentvolumeclaims", obj))

    roots = [ns] if index % 7 == 0 else rng.sample(objects[1:], rng.randint(1, 3))
    inventory = dict(kind="List", apiVersion="v1", metadata={}, items=objects)
    (folder / "input.json").write_text(json.dumps(inventory))
    (folder / "roots").write_text(json.dumps([obj["metadata"]["uid"] for obj in roots]))
    if not stage:
        delete_roots(roots)


def delete_roots(roots):
    for root in roots:
        api("DELETE", path_of(root), dict(apiVersion="v1", kind="DeleteOptions", propagationPolicy="Background",
                                             preconditions=dict(uid=root["metadata"]["uid"])))


def sample():
    items = api("GET", "/api/v1/persistentvolumeclaims")["items"]
    return {(o["metadata"]["namespace"], o["metadata"]["name"]) for o in items}


def generate(count, start=0, stage=False):
    trials = range(start, start + count)
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as workers:
        for i, _ in enumerate(workers.map(lambda i: scenario(i, stage), trials)):
            if i % 25 == 24:
                print(i + 1, flush=True)
    if stage:
        return
    time.sleep(25)
    seen = sample()
    for _ in range(8):
        time.sleep(10)
        again = sample()
        if seen == again:
            break
        seen = again
    else:
        raise RuntimeError("PVC membership still changing")
    for i in trials:
        name = f"trial-{i}"
        gone = [f"{name}/p{j}" for j in range(3) if (name, f"p{j}") not in seen]
        (Path(name) / "gone").write_text(json.dumps(gone))
    print("remaining trial claims", sum((f"trial-{i}", f"p{j}") in seen for i in trials for j in range(3)))


def compare(count, program, start=0, inventory=None):
    trials = range(start, start + count)
    clear = 0
    wrong = total = 0
    for i in trials:
        folder = Path(f"trial-{i}")
        roots = ["uid/" + uid for uid in json.loads((folder / "roots").read_text())]
        command = [program, "--inventory", inventory or str(folder / "input.json"), *roots]
        run = subprocess.run(command, text=True, capture_output=True, timeout=10)
        expected = sorted(json.loads((folder / "gone").read_text()))
        actual = sorted(line.split()[1] for line in run.stdout.splitlines() if line.startswith("Claim "))
        total += len(expected)
        status = int(bool(expected)) if inventory else 3
        clear += run.returncode == 0
        if actual != expected or run.returncode != status:
            wrong += 1
            if wrong <= 5:
                print(i, expected, actual, run.returncode, run.stderr[:300])
    print(count, "graphs,", total, "claims removed,", wrong, "mismatches,", clear, "clear")
    if wrong:
        raise SystemExit(1)


if __name__ == "__main__":
    match sys.argv[1:]:
        case ["generate", count]:
            generate(int(count))
        case ["compare", count, program]:
            compare(int(count), program)
        case ["stage", start, count]:
            generate(int(count), int(start), stage=True)
        case ["delete", start, count]:
            generate(int(count), int(start))
        case ["full", start, count, inventory, program]:
            compare(int(count), program, int(start), inventory)
        case _:
            raise SystemExit("See tests/lab/README.md")
