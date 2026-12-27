"""Check the installed binary and the projection with constructed API objects."""

from pathlib import Path
import copy
import json
import runpy
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch


EXPORT = runpy.run_path(str(Path(__file__).resolve().parents[1] / "inventory"))
LIST = "lists"
PVC = "persistentvolumeclaims"
PV = "persistentvolumes"
MAP = "configmaps"
SHOTS = "volumesnapshots"
CONTENTS = "volumesnapshotcontents"
SNAP = "snapshot.storage.k8s.io/v1"


def obj(kind, name, space="lab", version="v1", **fields):
    meta = dict(name=name, uid=kind + "-" + name, ownerReferences=[])
    if space:
        meta["namespace"] = space
    return dict(apiVersion=version, kind=kind, metadata=meta, **fields)


def ref(item):
    return dict(kind=item["kind"], apiVersion=item["apiVersion"], **item["metadata"])


def resources(name, *items):
    item = items[0]
    return dict(resource=name, kind=item["kind"], apiVersion=item["apiVersion"],
                namespaced="namespace" in item["metadata"], count=str(len(items)),
                metadata={"resourceVersion": "123", "continue": ""}, items=list(items))


def inventory():
    ns = obj("Namespace", "lab", "")
    a, b = obj("ConfigMap", "a"), obj("ConfigMap", "b")
    claims = []
    volumes = []
    for name, policy, parents in [("shared", "Retain", [a, b]), ("solo", "Delete", [a])]:
        claim = obj("PersistentVolumeClaim", name, status=dict(phase="Bound"), spec=dict(volumeName=name))
        spec = dict(persistentVolumeReclaimPolicy=policy, claimRef=ref(claim))
        claim["metadata"]["ownerReferences"] = [ref(x) for x in parents]
        volumes.append(obj("PersistentVolume", name, "", spec=spec, status=dict(phase="Bound")))
        claims.append(claim)

    shot = obj("VolumeSnapshot", "copy", version=SNAP, spec=dict(source=dict(persistentVolumeClaimName="solo")),
               status=dict(boundVolumeSnapshotContentName="content", readyToUse=True))
    content = obj("VolumeSnapshotContent", "content", "", SNAP,
                  spec=dict(volumeSnapshotRef=ref(shot), deletionPolicy="Retain"))
    lists = [resources("namespaces", ns), resources(MAP, a, b), resources(PVC, *claims),
             resources(PV, *volumes), resources(SHOTS, shot), resources(CONTENTS, content),
             resources("pods", obj("Pod", "writer", spec=dict(claims=["solo"], temporary=[])))]
    return dict(kind="ClaimInventory", apiVersion="claimloss/v2", namespace="", unavailable=[], errors=[], lists=lists,
                expected=[entry["apiVersion"] + "/" + entry["resource"] for entry in lists])


def page(raw, name):
    return next(entry for entry in raw[LIST] if entry["resource"] == name)


def item(raw, name):
    return page(raw, name)["items"][-1]


class Preview(unittest.TestCase):
    def test_retention_matches_each_set_once(self):
        raw = inventory()
        def deleting(name):
            return obj("StatefulSet", name, version="apps/v1",
                       spec=dict(persistentVolumeClaimRetentionPolicy=dict(whenDeleted="Delete")))
        short, long = deleting("db"), deleting("db-east")
        raw[LIST].append(resources("statefulsets", long, short))
        raw["expected"].append("apps/v1/statefulsets")
        claim = item(raw, PVC)
        claim["metadata"]["name"] = "data-db-east-db-0"
        item(raw, PV)["spec"]["claimRef"] = ref(claim)
        for owners in ([], [ref(long)]):
            claim["metadata"]["ownerReferences"] = owners
            self.preview(raw, 3, "ns/lab")
            warnings = [line.split("under ")[-1].split()[0] for line in self.err.splitlines()
                        if "may still acquire an owner" in line]
            self.assertEqual(warnings, ([] if owners else ["StatefulSet/lab/db-east"]) +
                             ["StatefulSet/lab/db"])

    def test_definition(self):
        raw = inventory()
        definition = obj("CustomResourceDefinition", "books.demo.dev", "", "apiextensions.k8s.io/v1",
                         spec=dict(group="demo.dev", names=dict(kind="Book")))
        book = obj("Book", "b", "lab", "demo.dev/v1")
        raw[LIST].extend([resources("customresourcedefinitions", definition), resources("books", book)])
        raw["expected"].extend(["apiextensions.k8s.io/v1/customresourcedefinitions", "demo.dev/v1/books"])
        item(raw, PVC)["metadata"]["ownerReferences"] = [ref(book)]
        self.assertIn("Book/lab/b", self.preview(raw, 3, "crd/books.demo.dev"))
        self.preview(raw, 2, "crd/books.demo.dev", "ns/lab")
        self.preview(raw, 3, "crd/books.demo.dev", "pvc/lab/solo")
        book["metadata"]["finalizers"] = ["demo.dev/hold"]
        self.assertIn("lab/solo", self.preview(raw, 3, "crd/books.demo.dev"))

    def test_several_names_and_one_uid(self):
        raw = inventory()
        uid = item(raw, PVC)["metadata"]["uid"]
        out = self.preview(raw, 2, "pvc/lab/shared", "uid/" + uid, "cm/lab/b")
        self.assertIn("lab/shared", out)
        self.assertIn("lab/solo", out)
        self.preview(raw, 3, "pvc/lab/shared", "pvc/lab/missing")

    def test_owner_scope(self):
        raw = inventory()
        spaces = page(raw, "namespaces")
        spaces["items"].append(obj("Namespace", "elsewhere", ""))
        spaces["count"] = "2"
        page(raw, MAP)["items"][0]["metadata"]["namespace"] = "elsewhere"
        out = self.preview(raw, 3, "cm/lab/b")
        self.assertIn("owner reference is invalid", out)
        self.assertNotIn("you named it", out)
        item(raw, PVC)["metadata"]["ownerReferences"][0]["name"] = "replacement"
        self.preview(raw, 3, "cm/lab/b")

    def test_cycle(self):
        raw = inventory()
        a, b = page(raw, MAP)["items"]
        a["metadata"]["ownerReferences"] = [ref(b)]
        b["metadata"]["ownerReferences"] = [ref(a)]
        self.assertIn("lab/shared", self.preview(raw, 2, "cm/lab/a"))
        self.assertNotIn("lab/solo", self.preview(raw, 1, "pvc/lab/shared"))

    def test_prune_namespace(self):
        raw = inventory()
        raw["defaultNamespace"] = "lab"
        with tempfile.TemporaryDirectory() as folder:
            before, after = Path(folder, "before"), Path(folder, "after")
            before.mkdir()
            after.mkdir()
            claim = before / "claim.yaml"
            claim.write_text("apiVersion: v1\nkind: PersistentVolumeClaim\nmetadata:\n  name: solo\n")
            args = ["--prune", str(before), str(after)]
            self.assertIn("lab/solo", self.preview(raw, 2, "-n", "lab", *args))
            self.preview(raw, 3, *args)
            self.assertIn("-n", self.err)
            saved = after / "claim.json"
            saved.write_text(json.dumps(obj("PersistentVolumeClaim", "solo")))
            self.preview(raw, 0, "--namespace", "lab", *args)
            claim.write_text(claim.read_text() + "  namespace: lab\n")
            saved.write_text(json.dumps(obj("PersistentVolumeClaim", "solo", "")))
            self.preview(raw, 0, "-n", "lab", *args)
            self.preview(raw, 3, "-n", "other", *args)
            self.assertIn("disagrees", self.err)
            self.preview(raw, 3, *args)
            saved.write_text(json.dumps(obj("Namespace", "lab", "")))
            claim.write_text("apiVersion: v1\nkind: Namespace\nmetadata:\n  name: lab\n")
            self.preview(raw, 0, "-n", "lab", *args)

    def test_prune(self):
        with tempfile.TemporaryDirectory() as folder:
            old = Path(folder) / "before"
            new = Path(folder) / "after"
            old.mkdir()
            new.mkdir()
            nested = old / "app"
            nested.mkdir()
            a = nested / "app.yaml"
            a.write_text("apiVersion: v1\nkind: ConfigMap\nmetadata:\n  namespace: lab\n  name: a\n")
            b = old / "b.json"
            b.write_text(json.dumps(obj("ConfigMap", "b")))
            args = ["--prune", str(old), str(new)]
            out = self.preview(inventory(), 2, *args)
            self.assertIn("lab/shared", out)
            (new / "b.json").write_text(b.read_text())
            self.assertNotIn("lab/shared", self.preview(inventory(), 2, *args))
            (new / "a.json").write_text(json.dumps(obj("ConfigMap", "a")))
            self.preview(inventory(), 0, *args)
            (new / "a.json").write_text(json.dumps(obj("ConfigMap", "a", "other")))
            self.preview(inventory(), 2, *args)
            (new / "a.json").write_text(json.dumps(obj("ConfigMap", "a", "")))
            self.preview(inventory(), 3, *args)
            (new / "a.json").unlink()
            original = a.read_text()
            a.write_text(original + "---\n" + original)
            self.preview(inventory(), 3, *args)
            a.write_text(original + "  name: b\n")
            self.preview(inventory(), 3, *args)
            a.write_text(original)
            (new / "x.yml").symlink_to(a)
            self.preview(inventory(), 3, *args)

    def preview(self, raw, status, *targets, fixed=False):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "input.json"
            path.write_text(raw if isinstance(raw, str) else json.dumps(raw))
            command = [PROGRAM, "--inventory", str(path), *targets]
            if fixed:
                # 2024-03-01 00:00:00.999999999 UTC. Only the test process can set this clock.
                freeze = ("import runpy, sys, time; sys.argv.pop(0); "
                          "time.time_ns = lambda: 1709251200999999999; "
                          "runpy.run_path(sys.argv[0], run_name='__main__')")
                command = [sys.executable, "-I", "-c", freeze, *command]
            run = subprocess.run(command, capture_output=True, text=True, timeout=15)
        self.assertEqual(run.returncode, status, (run.stdout, run.stderr))
        self.assertEqual("No claim, snapshot" in run.stdout, status == 0)
        self.err = run.stderr
        return run.stdout

    def test_old_inventory(self):
        raw = inventory()
        raw["taken"] = "2001-01-01T00:00:00Z"
        self.preview(raw, 0, "pod/lab/writer")
        self.preview(raw, 3, "--max-age", "300", "pod/lab/writer")
        self.assertIn("too old", self.err)

    def test_age_boundary(self):
        raw = inventory()
        for second, status in [(59, 0), (58, 0), (57, 3)]:
            raw["taken"] = f"2024-02-29T23:59:{second}Z"
            self.preview(raw, status, "--max-age", "2", "cm/lab/b", fixed=True)
        raw["taken"] = "2024-03-01T00:00:01Z"
        self.preview(raw, 3, "--max-age", "2", "cm/lab/b", fixed=True)
        self.assertIn("future", self.err)
        raw["taken"] = "2024-03-01T00:00:00Z"
        self.preview(raw, 0, "--max-age=0", "cm/lab/b", fixed=True)
        page(raw, PVC)["metadata"]["continue"] = "next"
        self.preview(raw, 3, "--max-age=0", "cm/lab/b", fixed=True)
        self.assertIn("Unfinished list", self.err)

    def test_age_requires_export_time(self):
        raw = inventory()
        args = ["--max-age", "9999999999", "cm/lab/b"]
        self.preview(raw, 3, *args, fixed=True)
        for value in [None, 1, "", "2024-02-29", "2024-02-29T23:59:59", "2024-02-29T23:59:59+00:00",
                      "2024-02-29T23:59:59.0Z", "2024-02-29T23:59:59Z ", "2024-2-29T23:59:59Z",
                      "2024-02-29T23:59:5\uff19Z", "2024-02-29T24:00:00Z", "2024-02-29T23:60:00Z",
                      "2024-02-29T23:59:60Z", "2023-02-29T00:00:00Z", "1900-02-29T00:00:00Z",
                      "2024-00-00T00:00:00Z", "2023-04-31T00:00:00Z", "0000-01-01T00:00:00Z"]:
            with self.subTest(taken=value):
                raw["taken"] = value
                self.preview(raw, 3, *args, fixed=True)
                self.assertIn("taken", self.err)
        raw["taken"] = "2000-02-29T00:00:00Z"
        self.preview(raw, 0, *args, fixed=True)
        self.preview(raw, 0, "--max-age", "18446744073709551615", "cm/lab/b", fixed=True)
        for name in ["taken", r"ta\u006ben"]:
            duplicate = '{"' + name + '":"2024-03-01T00:00:00Z",' + json.dumps(raw)[1:]
            self.preview(duplicate, 3, *args, fixed=True)
            self.assertIn("duplicate JSON", self.err)

    def test_age_and_losses(self):
        raw = inventory()
        raw["taken"] = "2024-02-29T23:59:59Z"
        item(raw, "pods")["spec"]["temporary"] = ["scratch"]
        with tempfile.TemporaryDirectory() as folder:
            before, after = Path(folder) / "before", Path(folder) / "after"
            before.mkdir()
            after.mkdir()
            (before / "ns.json").write_text(json.dumps(obj("Namespace", "lab", "")))
            for targets, status, loss in [(["namespace", "lab"], 2, "lab/solo"),
                                          (["--prune", str(before), str(after)], 2, "lab/solo"),
                                          (["--prune", str(before), str(before)], 0, ""),
                                          (["pvc/lab/shared"], 1, "lab/shared"),
                                          (["pod/lab/writer"], 4, "scratch")]:
                with self.subTest(targets=targets):
                    fresh = self.preview(raw, status, "--max-age", "1", *targets, fixed=True)
                    stale = self.preview(raw, 3, "--max-age", "0", *targets, fixed=True)
                    self.assertIn("too old", self.err)
                    if loss:
                        self.assertIn(loss, fresh)
                        self.assertIn(loss, stale)

    def test_age_reads_once(self):
        # A second open for the verdict would see an exhausted pipe.
        raw = inventory()
        raw["taken"] = "2001-01-01T00:00:00Z"
        run = subprocess.run([PROGRAM, "--max-age", "9999999999", "--inventory", "/dev/stdin", "ns/lab"],
                             input=json.dumps(raw), text=True, capture_output=True, timeout=15)
        self.assertEqual(run.returncode, 2, run)
        self.assertIn("lab/solo", run.stdout)

    def test_age_usage(self):
        for value in ["", "-1", "+1", "1.0", "1e3", " 1", "1_0", "\u0661", "18446744073709551616"]:
            self.preview(inventory(), 64, "--max-age=" + value, "cm/lab/b")
        self.preview(inventory(), 64, "--max-age", "0", "--max-age", "300", "cm/lab/b")

    def test_many_names_in_an_object(self):
        """Anybody who may write a ConfigMap fills it with names. A search from the first one each time takes half a minute."""
        raw = inventory()
        names = {f"{i:x}": "" for i in range(200000)}
        item(raw, MAP)["data"] = names
        self.preview(raw, 2, "pvc/lab/solo")
        text = json.dumps(raw)
        for repeated in "0", "8000", "30d3f":
            self.preview(text.replace('"30d3f": ""', f'"30d3f": "", "{repeated}": ""'), 3, "pvc/lab/solo")
            self.assertIn("duplicate JSON", self.err)

    def test_terminating_volume(self):
        raw = inventory()
        meta = item(raw, PV)["metadata"]
        meta.update(finalizers=["kubernetes.io/pv-protection"])
        self.preview(raw, 2, "pvc/lab/solo")
        self.assertNotIn("Protection", self.err)
        meta["deletionTimestamp"] = "now"
        for root, code in [("pv/solo", 3), ("pvc/lab/solo", 2)]:
            out = self.preview(raw, code, root)
            self.assertNotIn("Protection", out)
            self.assertIn("Protection", self.err)
            self.assertIn("pv-protection", self.err)
            self.assertIn("claimRef lab/solo", self.err)
            self.assertIn("the disk can go: reclaim policy Delete", self.err)
        self.preview(raw, 0, "cm/lab/b")
        self.assertNotIn("Protection", self.err)
        item(raw, PV)["spec"]["persistentVolumeReclaimPolicy"] = "Retain"
        self.preview(raw, 3, "pv/solo")
        self.assertIn("the disk stays: reclaim policy Retain", self.err)
        self.assertNotIn("Ask about the claim", self.err)

    def test_pod_can_release_terminating_claim(self):
        raw = inventory()
        item(raw, PVC)["metadata"].update(deletionTimestamp="now", finalizers=["kubernetes.io/pvc-protection"])
        self.preview(raw, 3, "pod/lab/writer")
        self.assertIn("already terminating", self.err)
        self.assertIn("pvc-protection", self.err)
        self.preview(raw, 0, "cm/lab/b")

    def test_terminating_claim(self):
        raw = inventory()
        meta = item(raw, PVC)["metadata"]
        meta.update(finalizers=["kubernetes.io/pvc-protection"])
        self.preview(raw, 2, "ns/lab")
        self.assertNotIn("Protection", self.err)
        meta["deletionTimestamp"] = "now"
        out = self.preview(raw, 3, "ns/lab")
        self.assertIn("Pod/lab/writer", out)
        self.assertIn("even a finished one", self.err)
        self.assertIn("pvc-protection", self.err)
        self.preview(raw, 0, "cm/lab/b")
        self.assertNotIn("Protection", self.err)

    def test_terminating_namespace(self):
        raw = inventory()
        item(raw, "namespaces")["metadata"]["deletionTimestamp"] = "now"
        hold = "snapshot.storage.kubernetes.io/pvc-as-source-protection"
        item(raw, PVC)["metadata"].update(deletionTimestamp="now", finalizers=[hold, "bad\nname"])
        self.preview(raw, 3, "ns/lab")
        self.assertIn("status.conditions", self.err)
        self.assertIn(hold, self.err)
        self.assertNotIn("bad\nname", self.err)
        self.assertNotIn("a finished one", self.err)
        self.assertNotIn("status.conditions", self.preview(raw, 3, "pvc/lab/solo"))
        self.assertNotIn("status.conditions", self.err)

    def test_unwritable_report(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "input.json"
            path.write_text(json.dumps(inventory()))
            command = [PROGRAM, "--inventory", str(path), "ns/lab"]
            with open("/dev/full", "wb") as full:
                run = subprocess.run(command, stdout=full, stderr=subprocess.PIPE, timeout=15)
            self.assertEqual(run.returncode, 3)
            self.assertIn(b"cannot write the report", run.stderr)
            import os
            reader, writer = os.pipe()
            os.close(reader)
            with os.fdopen(writer, "wb") as closed:
                run = subprocess.run(command, stdout=closed, stderr=subprocess.PIPE, timeout=15)
            self.assertEqual((run.returncode, run.stderr), (3, b""))

    def test_roots(self):
        for roots, status, claims in [
            (["cm/lab/a"], 2, ["lab/solo"]),
            (["cm/lab/b"], 0, []),
            (["cm/lab/a", "cm/lab/b"], 2, ["lab/solo", "lab/shared"]),
            (["namespace/lab"], 2, ["lab/solo", "lab/shared"]),
            (["pvc/lab/shared"], 1, ["lab/shared"]),
        ]:
            with self.subTest(roots=roots):
                out = self.preview(inventory(), status, *roots)
                self.assertEqual([s.split()[1] for s in out.splitlines() if s.startswith("Claim ")], claims)
                if not claims:
                    self.assertEqual(len(out.splitlines()), 1)

    def test_advice(self):
        raw = inventory()
        volume = item(raw, PV)
        volume["spec"]["size"] = "4Gi"
        raw["context"] = "aws:eks/prod"
        out = self.preview(raw, 2, "ns/lab")
        self.assertTrue(out.startswith("LOSS. Claims that go: 2. Disks set to Delete: 1. Disks unknown: 0. Snapshots that go: 1."))
        self.assertIn("Claim lab/solo (4Gi)", out)
        self.assertIn("Pod/lab/writer", out)
        item(raw, "pods")["spec"]["claims"].append("solo")
        self.assertEqual(self.preview(raw, 2, "ns/lab"), out)
        self.assertIn("kubectl --context=aws:eks/prod patch pv solo --type=json", out)
        self.assertIn("/spec/claimRef/uid", out)
        self.assertIn("checks the PV UID and its recorded claim UID", out)
        self.assertIn("volumeName", out)
        self.assertEqual(out.count("Snapshot lab/copy"), 1)
        self.assertLess(out.index("Claim lab/shared"), out.index("Snapshot lab/copy"))
        raw["context"] = "prod; reboot"
        self.assertIn("  kubectl patch pv solo", self.preview(raw, 2, "ns/lab"))
        volume["metadata"]["uid"] = "evil'uid"
        self.assertNotIn("--type=json", self.preview(raw, 3, "cm/lab/a"))

    def test_storage(self):
        raw = inventory()
        for volume in page(raw, PV)["items"]:
            volume["spec"]["csi"] = dict(driver="fake", volumeHandle="same")
        out = self.preview(raw, 2, "namespace/lab")
        self.assertIn("content retained", out)
        self.assertIn("Same CSI disk", out)
        content = item(raw, CONTENTS)["spec"]
        content.update(driver="fake", source=dict(volumeHandle="other"))
        self.assertIn("CSI source differs", self.preview(raw, 2, "cm/lab/a"))
        content["source"]["volumeHandle"] = "same"
        shared = page(raw, PVC)["items"][0]
        shared["spec"]["dataSource"] = dict(kind="VolumeSnapshot", name="copy", apiGroup=SNAP.split("/")[0])
        out = self.preview(raw, 2, "cm/lab/a")
        self.assertIn("Restore by source name lab/shared outside", out)
        self.assertIn("same CSI source", out)
        shared["spec"]["dataSourceRef"] = dict(kind="PersistentVolumeClaim", name="solo")
        self.assertIn("Clone by source name lab/shared", self.preview(raw, 2, "cm/lab/a"))
        item(raw, CONTENTS)["spec"]["deletionPolicy"] = "Delete"
        self.assertIn("snapshot deletion requested", self.preview(raw, 2, "namespace/lab"))
        item(raw, PV)["spec"]["claimRef"]["uid"] = "replacement"
        self.preview(raw, 3, "namespace/lab")

    def test_incomplete(self):
        for fault in [
            lambda r: r[LIST].remove(page(r, PVC)),
            lambda r: page(r, PVC)["metadata"].update({"continue": "more"}),
            lambda r: page(r, MAP)["items"].pop(),
            lambda r: item(r, PVC)["metadata"].pop("uid"),
            lambda r: item(r, PVC)["metadata"].pop("ownerReferences"),
            lambda r: item(r, PVC)["metadata"]["ownerReferences"][0].pop("uid"),
            lambda r: r["errors"].append("forbidden example.io"),
            lambda r: page(r, PVC)["metadata"].pop("resourceVersion"),
            lambda r: page(r, MAP)["metadata"].pop("continue"),
            lambda r: item(r, PVC)["metadata"].update(uid=item(r, PV)["metadata"]["uid"]),
        ]:
            raw = inventory()
            fault(raw)
            self.preview(raw, 3, "cm/lab/b")
        self.preview(json.dumps(inventory())[:-8], 3, "cm/lab/b")
        self.preview(json.dumps(inventory()).replace('"errors":', '"errors": [], "errors":'), 3, "cm/lab/b")
        self.preview(inventory(), 3, "cm/lab/typo")

    def test_scoped(self):
        raw = inventory()
        raw.update(namespace="lab", unavailable=["v1/persistentvolumes"])
        raw[LIST].remove(page(raw, PV))
        self.preview(raw, 0, "cm/b")
        self.assertIn("lab/solo", self.preview(raw, 3, "cm/a"))
        self.preview(raw, 3, "ns/lab")

        # Even a missing owner cannot remove a claim with a surviving co-owner.
        hidden = obj("Secret", "hidden")
        raw["unavailable"].append("v1/secrets")
        raw["expected"].append("v1/secrets")
        shared = page(raw, PVC)["items"][0]
        shared["metadata"]["ownerReferences"].append(ref(hidden))
        self.preview(raw, 0, "cm/b")
        shared["metadata"]["ownerReferences"].pop(0)
        self.preview(raw, 3, "cm/b")
        shared["metadata"]["ownerReferences"] = [ref(page(raw, MAP)["items"][0])]
        page(raw, MAP)["items"][0]["metadata"]["ownerReferences"] = [ref(hidden)]
        self.preview(raw, 3, "cm/b")

    def test_scoped_storage_lists(self):
        for plural in (PVC, SHOTS):
            raw = inventory()
            missing = page(raw, plural)
            raw[LIST].remove(missing)
            raw.update(namespace="lab",
                       unavailable=[missing["apiVersion"] + "/" + plural])
            self.preview(raw, 3, "cm/b")

    def test_manifest(self):
        with tempfile.TemporaryDirectory() as folder:
            manifest = Path(folder) / "remove.yaml"
            header = "apiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: "
            manifest.write_text(header + "a\n---\n" + header + "b\n")
            args = ["-n", "lab", "-f", str(manifest)]
            out = self.preview(inventory(), 2, *args)
            self.assertIn("lab/shared", out)
            manifest.write_text(header + "typo\n")
            self.preview(inventory(), 3, *args)

    def test_namespace(self):
        self.preview(inventory(), 3, "-n", "wrong", "cm/lab/b")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "x.yaml"
            path.write_text("apiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: b\n  namespace: lab\n")
            self.preview(inventory(), 3, "-n", "wrong", "-f", str(path))
            self.preview(inventory(), 0, "-n", "lab", "-f", str(path))
        raw = inventory()
        raw.update(namespace="lab", unavailable=[])
        for name in (MAP, "namespaces"):
            item(raw, name)["metadata"]["deletionTimestamp"] = "now"
            self.preview(raw, 3, "cm/b")
            del item(raw, name)["metadata"]["deletionTimestamp"]

    def test_memory_empty_dir(self):
        raw = inventory()
        pod = item(raw, "pods")
        pod["spec"] = dict(volumes=[dict(name="ram", emptyDir=dict(medium="Memory"))])
        pod.update(EXPORT["project"](pod, ("v1", "pods", "Pod", True)))
        self.assertIn("emptyDir ram", self.preview(raw, 4, "pod/lab/writer"))

    def test_scratch(self):
        raw = inventory()
        pods = page(raw, "pods")
        pods["items"] = [obj("Pod", f"cache-{i}", spec=dict(claims=[], temporary=["data"])) for i in range(12)]
        pods["count"] = "12"
        out = self.preview(raw, 4, "pod/lab/cache-0")
        self.assertEqual(out, "Files in emptyDir data go with Pod/lab/cache-0.\n")
        self.assertIn("2 more Pods", self.preview(raw, 2, "ns/lab"))
        self.preview(raw, 0, "cm/lab/b")
        pods["items"][0]["metadata"]["ownerReferences"] = [ref(page(raw, MAP)["items"][1])]
        self.preview(raw, 4, "cm/lab/b")
        raw[LIST].remove(pods)
        raw.update(namespace="lab", unavailable=["v1/pods"])
        self.preview(raw, 3, "cm/b")

    def test_operator(self):
        raw = inventory()
        database = obj("Database", "main", version="sql.example/v1")
        raw[LIST].append(resources("databases", database))
        raw["expected"].append("sql.example/v1/databases")
        self.preview(raw, 3, "database/lab/main")
        # The namespace takes each claim beside it, and all of them are named.
        self.preview(raw, 2, "ns/lab")
        self.preview(raw, 0, "cm/lab/b")

    def test_node(self):
        raw = inventory()
        raw[LIST].append(resources("nodes", obj("Node", "one", "")))
        raw["expected"].append("v1/nodes")
        self.preview(raw, 3, "node/one")

    def test_unrelated(self):
        """Trouble elsewhere in the cluster is no reason to answer unknown."""
        raw = inventory()
        spaces = page(raw, "namespaces")
        spaces["items"].append(obj("Namespace", "busy", ""))
        spaces["count"] = "2"
        pods = page(raw, "pods")
        pods["items"].append(obj("Pod", "leaving", "busy", spec=dict(claims=[], temporary=["data"])))
        pods["count"] = "2"
        pods["items"][1]["metadata"].update(deletionTimestamp="now")
        self.preview(raw, 0, "cm/lab/b")
        pods["items"][1]["metadata"]["ownerReferences"] = [dict(ref(page(raw, MAP)["items"][0]), uid="vanished")]
        self.preview(raw, 0, "cm/lab/b")
        for name, target in [("namespaces", "ns/busy"), (PVC, "pvc/lab/solo"), (SHOTS, "volumesnapshot/lab/copy")]:
            item(raw, name)["metadata"]["deletionTimestamp"] = "now"
            self.preview(raw, 3, target)
            del item(raw, name)["metadata"]["deletionTimestamp"]
        # The surviving owner is on its way out too.
        page(raw, MAP)["items"][0]["metadata"]["deletionTimestamp"] = "now"
        self.preview(raw, 3, "cm/lab/b")

    def test_vanished_owner(self):
        raw = inventory()
        owners = item(raw, PVC)["metadata"]["ownerReferences"]
        owners[0].update(uid="lost")
        self.preview(raw, 0, "cm/lab/b")
        owners.append(ref(page(raw, MAP)["items"][1]))
        self.preview(raw, 3, "cm/lab/b")
        owners.pop()
        # Without the lists of the whole cluster the owner may be hidden instead.
        raw["namespace"] = "lab"
        self.preview(raw, 3, "cm/b")
        raw["namespace"] = ""
        raw["errors"].append("v1/secrets HTTP 403")
        self.preview(raw, 3, "cm/lab/b")

    def test_saved(self):
        raw = inventory()
        raw.update(taken="2026-12-01T10:00:00Z", context="prod", server="https://10.0.0.1:6443")
        out = self.preview(raw, 0, "cm/lab/b")
        self.assertTrue(out.startswith("Inventory of 2026-12-01T10:00:00Z. Context prod  Server https://10.0.0.1:6443\n"))
        out = self.preview(raw, 2, "-n", "lab", "cm", "a", "b")
        self.assertIn("lab/shared", out)

    def test_usage(self):
        for words in [[], ["--max-age", "1", "ns/lab"], ["pvc"], ["pvc", "--all", "-l", "a=b"], ["pvc/a", "--all"], ["pvc/a", "b"], ["pvc", ""],
                      ["pvc", "-l", ""], ["-f", "x", "pvc/a"], ["-f", ""], ["-R", "pvc/a"], ["-n", "", "pvc/a"],
                      ["--inventory", "x", "pvc", "--all"], ["--inventory", "x", "--context", "y", "pvc/a"]]:
            run = subprocess.run([PROGRAM, *words], capture_output=True, env=dict(PATH="/usr/bin:/bin", KUBECONFIG="/dev/null"))
            self.assertEqual(run.returncode, 64, (words, run))

    def test_deep(self):
        raw = inventory()
        entries = page(raw, MAP)
        parent = entries["items"][0]
        for i in range(350):
            child = obj("ConfigMap", f"link-{i}")
            child["metadata"]["ownerReferences"] = [EXPORT["pick"](ref(parent), "kind apiVersion name uid")]
            entries["items"].append(child)
            parent = child
        entries["count"] = str(len(entries["items"]))
        item(raw, PVC)["metadata"]["ownerReferences"] = [EXPORT["pick"](ref(parent), "kind apiVersion name uid")]
        self.assertIn("lab/solo", self.preview(raw, 2, "cm/lab/a"))


class Projection(unittest.TestCase):
    def test_denied_discovery(self):
        class Api:
            def read(self, path, accept=None):
                if path == "/apis":
                    if not self.groups:
                        raise ValueError("HTTP 403")
                    return dict(groups=[dict(name="metrics.k8s.io", versions=[dict(groupVersion="metrics.k8s.io/v1beta1")],
                                             preferredVersion=dict(groupVersion="metrics.k8s.io/v1beta1"))])
                if path == "/api/v1":
                    return dict(resources=[dict(name="configmaps", kind="ConfigMap",
                                                verbs=["list"], namespaced=True)])
                return dict(kind="PartialObjectMetadataList", metadata={"resourceVersion": "42"}, items=[])

        api = Api()
        api.groups = True
        self.assertEqual(EXPORT["export"](api)["errors"], [])
        api.groups = False
        raw = EXPORT["export"](api)
        self.assertIn("discovery /apis", raw["errors"])
        self.assertEqual(raw["expected"], ["v1/configmaps"])
        self.assertEqual(len(raw["lists"]), 1)

    def test_pagination(self):
        class Api:
            def read(self, path, accept):
                self.calls += 1
                if self.calls == 1:
                    return dict(kind="PartialObjectMetadataList", metadata={"resourceVersion": "1", "continue": "go"}, items=[])
                return dict(kind="PartialObjectMetadataList", metadata=self.last, items=self.entries)

        for meta, entries in [
            ({"resourceVersion": "1", "continue": "go"}, []),
            ({"resourceVersion": "2"}, []),
            ({"resourceVersion": "1", "remainingItemCount": 2}, []),
            ({"resourceVersion": "1"}, [dict(metadata=dict(namespace="lab", name="no-uid"))]),
        ]:
            api = Api()
            api.calls, api.last, api.entries = 0, meta, entries
            with self.assertRaises(ValueError):
                EXPORT["collect"](api, ("v1", "configmaps", "ConfigMap", True), 1)

    def test_resolve(self):
        """kubectl finds the targets, so a name means what it means to kubectl delete."""
        with tempfile.TemporaryDirectory() as folder:
            fake = Path(folder) / "kubectl"
            fake.write_text('#!/bin/sh\nprintf "%s\\n" "$@" > "$0.args"\ncat "$0.out"\nexit "$(cat "$0.status")"\n')
            fake.chmod(0o700)
            request = Mock(namespace="lab", selector=None, filename=["a", "-"], recursive=False, targets=[])

            def resolve(output, status=0):
                Path(str(fake) + ".out").write_text(output)
                Path(str(fake) + ".status").write_text(str(status))
                with patch.dict("os.environ", PATH=folder + ":/usr/bin:/bin"):
                    return EXPORT["resolve"]("prod", "https://x", request)

            self.assertEqual(resolve("Namespace   <none>   1-2   lab\nPod  lab  3-4  a b \n"),
                             [("Namespace", "", "lab", "1-2"), ("Pod", "lab", "a b", "3-4")])
            words = Path(str(fake) + ".args").read_text().split("\n")
            for word in ["--context=prod", "--server=https://x", "--namespace=lab", "get", "--filename=-"]:
                self.assertIn(word, words)
            for output, status in [("Pod lab 1 a\n", 1), ("", 0), ("Pod lab <none> a\n", 0), ("Pod lab\n", 0)]:
                with self.assertRaises(ValueError):
                    resolve(output, status)

    def test_get_only(self):
        proxy = EXPORT["Proxy"]("/unused")
        proxy.request = Mock()
        response = Mock(status=200)
        response.read.return_value = b"{}"
        proxy.getresponse = Mock(return_value=response)
        proxy.read("/api/v1/namespaces")
        self.assertEqual(proxy.request.call_args.args, ("GET", "/api/v1/namespaces"))

    def test_pods(self):
        pod = obj("Pod", "reader", spec=dict(containers=[dict(env=["CANARY"])],
                  volumes=[dict(persistentVolumeClaim=dict(claimName="solo")),
                           dict(name="files", emptyDir={}), dict(name="ram", emptyDir=dict(medium="Memory")),
                           dict(name="tmp", ephemeral={})]))
        projected = EXPORT["project"](pod, ("v1", "pods", "Pod", True))
        self.assertEqual(projected["spec"], {"claims": ["solo", "reader-tmp"], "temporary": ["files", "ram"]})
        self.assertNotIn("CANARY", json.dumps(projected))

    def test_helm_projection(self):
        policy = "helm.sh/resource-policy"
        template = obj("PersistentVolumeClaim", "data", spec=dict(private="CANARY"))
        sts = obj("StatefulSet", "db", version="apps/v1",
                  spec=dict(volumeClaimTemplates=[template], replicas=3, ordinals={"start": 4},
                            persistentVolumeClaimRetentionPolicy=dict(whenScaled="Delete")))
        resource = ("apps/v1", "statefulsets", "StatefulSet", True)
        self.assertEqual(EXPORT["project"](sts, resource)["metadata"]["annotations"], {})
        sts["metadata"]["annotations"] = {policy: "keep", "private": "CANARY"}
        live = EXPORT["project"](sts, resource)
        self.assertEqual(live["metadata"]["annotations"], {policy: "keep"})
        self.assertEqual(live["spec"], dict(volumeClaimTemplates=[dict(metadata=dict(name="data"))],
                                           replicas=3, ordinals={"start": 4},
                                           persistentVolumeClaimRetentionPolicy=dict(whenScaled="Delete")))
        self.assertNotIn("CANARY", json.dumps(live))
        secret = obj("Secret", "s")
        secret["metadata"]["annotations"] = {policy: "CANARY"}
        self.assertEqual(EXPORT["project"](secret, ("v1", "secrets", "Secret", True))["metadata"]["annotations"], {})

    def test_metadata(self):
        secret = obj("Secret", "example", data=dict(sample="CANARY"))
        secret["metadata"].update(annotations=dict(example="CANARY"), managedFields=[dict(value="CANARY")])
        pages = [
            dict(kind="PartialObjectMetadataList", metadata={"resourceVersion": "10", "continue": "a/b"}, items=[secret]),
            dict(kind="PartialObjectMetadataList", metadata={"resourceVersion": "10"}, items=None),
        ]
        calls = []

        class Api:
            def read(self, path, accept):
                calls.append((path, accept))
                return copy.deepcopy(pages[len(calls) - 1])

        collected = EXPORT["collect"](Api(), ("v1", "secrets", "Secret", True), 1)
        self.assertEqual(collected["count"], "1")
        self.assertNotIn("CANARY", json.dumps(collected))
        self.assertEqual(len(calls), 2)
        self.assertIn("continue=a%2Fb", calls[1][0])
        self.assertTrue(all("PartialObjectMetadataList" in accept for _, accept in calls))


if __name__ == "__main__":
    PROGRAM = sys.argv.pop(1)
    unittest.main()
