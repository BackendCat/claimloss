"""Exercise storage controllers in a fresh copy of the loopback lab."""

from judge import api, ref, BASE, MAP, PVC
import subprocess
import time

LAB = "checks"
HERE = BASE + "/" + LAB
CLAIMS = HERE + "/persistentvolumeclaims"
MAPS = HERE + "/configmaps"
PODS = HERE + "/pods"
SETS = "/apis/apps/v1/namespaces/checks/statefulsets"
DEFS = "/apis/apiextensions.k8s.io/v1/customresourcedefinitions"
SNAP = "/apis/snapshot.storage.k8s.io/v1"
SHOTS = SNAP + "/namespaces/checks/volumesnapshots"
CONTENTS = SNAP + "/volumesnapshotcontents"
SPEC = dict(accessModes=["ReadWriteOnce"], storageClassName="", resources=dict(requests=dict(storage="1Mi")))
POD = dict(containers=[dict(name="test", image="example.invalid/empty")])


def create(path, kind, name, spec=None, version="v1", **metadata):
    obj = dict(apiVersion=version, kind=kind, metadata=dict(name=name, **metadata))
    if spec is not None:
        obj["spec"] = spec
    return api("POST", path, obj)


def delete(path, propagation="Background"):
    return api("DELETE", path, dict(apiVersion="v1", kind="DeleteOptions", propagationPolicy=propagation))


def find(path, name):
    return next((x for x in api("GET", path)["items"] if x["metadata"]["name"] == name), None)


def wait(path, name, condition=bool):
    for _ in range(80):
        obj = find(path, name)
        if condition(obj):
            return obj
        time.sleep(0.5)
    raise RuntimeError(name, obj)


def absent(path, name):
    wait(path, name, lambda x: x is None)
    print(name, "removed", flush=True)


def owners(obj):
    return [entry["name"] for entry in obj["metadata"].get("ownerReferences", [])]


def propagation():
    for name, mode, block in [("orphan", "Orphan", True), ("block", "Foreground", True),
                              ("pass", "Foreground", False), ("back", "Background", True)]:
        parent = create(MAPS, MAP, name)
        edge = dict(ref(parent), blockOwnerDeletion=block)
        create(CLAIMS, PVC, name, SPEC, ownerReferences=[edge], finalizers=["lab.example/hold"])
        time.sleep(1)
        delete(MAPS + "/" + name, mode)
        if name == "block":
            wait(CLAIMS, name, lambda x: x["metadata"].get("deletionTimestamp"))
            assert "foregroundDeletion" in find(MAPS, name)["metadata"]["finalizers"]
        else:
            absent(MAPS, name)
        claim = find(CLAIMS, name)
        if mode == "Orphan":
            assert not owners(claim) and "deletionTimestamp" not in claim["metadata"]
        else:
            wait(CLAIMS, name, lambda x: x["metadata"].get("deletionTimestamp"))
        print(mode, block, "held", name, owners(claim))
        api("PATCH", CLAIMS + "/" + name, {"metadata": {"finalizers": []}})
        if mode != "Orphan":
            absent(CLAIMS, name)
            absent(MAPS, name)

    alien = create(BASE + "/default/configmaps", MAP, "elsewhere")
    create(CLAIMS, PVC, "alien", SPEC, ownerReferences=[ref(alien)])
    absent(CLAIMS, "alien")
    assert find(BASE + "/default/configmaps", "elsewhere")


def preview(target, status, text):
    run = subprocess.run(["kubectl", "claimloss", "-n", LAB, target], timeout=35,
                         capture_output=True, text=True)
    assert run.returncode == status and text in run.stdout, run
    if target.startswith("crd/"):
        assert "depends on CRD cleanup" in run.stderr, run
    print(target, run.returncode, text)


def storage():
    storage = dict(apiVersion="storage.k8s.io/v1", kind="StorageClass",
                   metadata=dict(name="dynamic"), provisioner="kubernetes.io/host-path")
    api("POST", "/apis/storage.k8s.io/v1/storageclasses", storage)
    create(CLAIMS, PVC, "dynamic", dict(SPEC, storageClassName="dynamic"))
    bound = wait(CLAIMS, "dynamic", lambda x: x["status"]["phase"] == "Bound")
    name = bound["spec"]["volumeName"]
    pv = find("/api/v1/persistentvolumes", name)
    assert pv["spec"]["persistentVolumeReclaimPolicy"] == "Delete"
    print("dynamic bound", name, "Delete")
    preview("pvc/dynamic", 2, name + " has reclaim policy Delete")
    delete(CLAIMS + "/dynamic")
    absent("/api/v1/persistentvolumes", name)

    create(PODS, "Pod", "scratch", dict(POD, volumes=[
        dict(name="tmp", ephemeral=dict(volumeClaimTemplate=dict(spec=SPEC)))]))
    assert owners(wait(CLAIMS, "scratch-tmp")) == ["scratch"]
    preview("pod/scratch", 1, "Claim checks/scratch-tmp")
    delete(PODS + "/scratch")
    absent(CLAIMS, "scratch-tmp")
    for name, policy in [("retain", "Retain"), ("remove", "Delete"), ("scale", "Retain")]:
        labels = dict(app=name)
        retention = dict(whenDeleted=policy, whenScaled="Delete" if name == "scale" else "Retain")
        spec = dict(replicas=1, serviceName=name, selector=dict(matchLabels=labels),
                    template=dict(metadata=dict(labels=labels), spec=POD),
                    volumeClaimTemplates=[dict(metadata=dict(name="disk"), spec=SPEC)],
                    persistentVolumeClaimRetentionPolicy=retention)
        create(SETS, "StatefulSet", name, spec, "apps/v1")
        claim = "disk-" + name + "-0"
        wait(PODS, name + "-0")
        print(name, "owners", owners(wait(CLAIMS, claim)))
        if name == "scale":
            api("PATCH", SETS + "/scale", {"spec": {"replicas": 0}})
        else:
            preview("statefulset/" + name, int(name == "remove"),
                    "No claim, snapshot" if name == "retain" else "Claim checks/" + claim)
            delete(SETS + "/" + name)
        absent(PODS, name + "-0")
        if name == "retain":
            assert find(CLAIMS, claim)
        else:
            absent(CLAIMS, claim)


def definition():
    create(BASE, "Namespace", "library")
    claims = BASE + "/library/persistentvolumeclaims"
    kind = "Notebook"
    names = dict(kind=kind, plural="notebooks", singular="notebook")
    schema = dict(openAPIV3Schema=dict(type="object"))
    versions = [dict(name="v1", served=True, storage=True, schema=schema)]
    create(DEFS, "CustomResourceDefinition", "notebooks.lab.example",
           dict(group="lab.example", names=names, scope="Namespaced", versions=versions), "apiextensions.k8s.io/v1")
    time.sleep(12)
    parent = create("/apis/lab.example/v1/namespaces/library/notebooks", kind, "journal", None, "lab.example/v1")
    create(claims, PVC, "journal", SPEC, ownerReferences=[ref(parent)])
    time.sleep(6)
    preview("crd/notebooks.lab.example", 3, "Claim library/journal")
    delete(DEFS + "/notebooks.lab.example")
    absent(DEFS, "notebooks.lab.example")
    for _ in range(40):
        claim = find(claims, "journal")
        if claim is None:
            print("journal removed")
            return
        time.sleep(1)
    assert claim["metadata"]["ownerReferences"][0]["uid"] == parent["metadata"]["uid"]
    print("journal still present at 40s with the vanished owner")


def snapshots():
    for policy in ("Retain", "Delete"):
        name = policy.lower()
        shot = create(SHOTS, "VolumeSnapshot", name, dict(source=dict(volumeSnapshotContentName=name)), SNAP[6:])
        spec = dict(volumeSnapshotRef=dict(ref(shot), namespace=LAB), driver="fake.csi.lab",
                    source=dict(snapshotHandle="fixture-" + name), deletionPolicy=policy)
        create(CONTENTS, "VolumeSnapshotContent", name, spec, SNAP[6:])
        api("PATCH", CONTENTS + "/" + name + "/status", dict(status=dict(readyToUse=True)))
        wait(SHOTS, name, lambda x: x.get("status", {}).get("readyToUse"))
        preview("volumesnapshot/" + name, 1,
                "snapshot deletion requested" if policy == "Delete" else "content retained")
        delete(SHOTS + "/" + name)
        if policy == "Delete":
            content = wait(CONTENTS, name, lambda x: x is None or x["metadata"].get("deletionTimestamp"))
            print("snapshot Delete", "gone" if content is None else "deletion requested")
        else:
            absent(SHOTS, name)
            assert "deletionTimestamp" not in find(CONTENTS, name)["metadata"]
            print("snapshot Retain content remains")


if __name__ == "__main__":
    create(BASE, "Namespace", LAB)
    for check in (propagation, storage, definition, snapshots):
        check()
