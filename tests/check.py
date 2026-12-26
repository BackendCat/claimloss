"""Check the installed binary and the projection with constructed API objects."""

from pathlib import Path
import copy
import json
import runpy
import subprocess
import sys
import tempfile
import unittest


PROGRAM = sys.argv.pop(1)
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
             resources(PV, *volumes), resources(SHOTS, shot), resources(CONTENTS, content)]
    return dict(kind="ClaimInventory", apiVersion="claimloss/v1", errors=[], lists=lists,
                expected=[entry["apiVersion"] + "/" + entry["resource"] for entry in lists])


def page(raw, name):
    return next(entry for entry in raw[LIST] if entry["resource"] == name)


def item(raw, name):
    return page(raw, name)["items"][-1]


class Preview(unittest.TestCase):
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
        self.preview(raw, 2, "crd/books.demo.dev", "pvc/lab/solo")
        book["metadata"]["finalizers"] = ["demo.dev/hold"]
        self.assertIn("lab/solo", self.preview(raw, 3, "crd/books.demo.dev"))

    def test_owner_scope(self):
        raw = inventory()
        spaces = page(raw, "namespaces")
        spaces["items"].append(obj("Namespace", "elsewhere", ""))
        spaces["count"] = "2"
        page(raw, MAP)["items"][0]["metadata"]["namespace"] = "elsewhere"
        out = self.preview(raw, 3, "cm/lab/b")
        self.assertIn("invalid owner scope", out)
        self.assertNotIn("direct deletion", out)
        item(raw, PVC)["metadata"]["ownerReferences"][0]["name"] = "replacement"
        self.preview(raw, 3, "cm/lab/b")

    def test_cycle(self):
        raw = inventory()
        a, b = page(raw, MAP)["items"]
        a["metadata"]["ownerReferences"] = [ref(b)]
        b["metadata"]["ownerReferences"] = [ref(a)]
        self.assertIn("lab/shared", self.preview(raw, 2, "cm/lab/a"))
        self.assertNotIn("lab/solo", self.preview(raw, 1, "pvc/lab/shared"))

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

    def preview(self, raw, status, *targets):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "input.json"
            path.write_text(raw if isinstance(raw, str) else json.dumps(raw))
            run = subprocess.run([PROGRAM, "--inventory", str(path), *targets], capture_output=True, text=True, timeout=15)
        self.assertEqual(run.returncode, status, (run.stdout, run.stderr))
        self.assertEqual("Nothing is lost" in run.stdout, status == 0)
        return run.stdout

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
        pod = obj("Pod", "writer", spec=dict(claims=["solo"]))
        raw[LIST].append(resources("pods", pod))
        raw["expected"].append("v1/pods")
        out = self.preview(raw, 2, "ns/lab")
        self.assertIn("Claim lab/solo (4Gi)", out)
        self.assertIn("Pod/lab/writer", out)
        self.assertIn("kubectl patch pv solo --type=json", out)
        self.assertIn("/spec/claimRef/uid", out)
        self.assertIn("volumeName", out)
        self.assertEqual(out.count("Snapshot lab/copy"), 1)
        self.assertLess(out.index("Claim lab/shared"), out.index("Snapshot lab/copy"))
        volume["metadata"]["uid"] = "evil'uid"
        self.assertNotIn("kubectl patch", self.preview(raw, 3, "cm/lab/a"))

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
            lambda r: item(r, PVC)["metadata"]["ownerReferences"][0].update(uid="lost"),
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
        raw.update(apiVersion="claimloss/v2", namespace="lab", unavailable=["v1/persistentvolumes"])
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
            raw.update(apiVersion="claimloss/v2", namespace="lab",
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
        raw.update(apiVersion="claimloss/v2", namespace="lab", unavailable=[])
        for name in (MAP, "namespaces"):
            item(raw, name)["metadata"]["deletionTimestamp"] = "now"
            self.preview(raw, 3, "cm/b")
            del item(raw, name)["metadata"]["deletionTimestamp"]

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
                    raise ValueError("HTTP 403")
                if path == "/api/v1":
                    return dict(resources=[dict(name="configmaps", kind="ConfigMap",
                                                verbs=["list"], namespaced=True)])
                return dict(kind="PartialObjectMetadataList", metadata={"resourceVersion": "42"}, items=[])

        raw = EXPORT["export"](Api())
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

    def test_get_only(self):
        from unittest.mock import Mock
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
                           dict(name="tmp", ephemeral={})]))
        projected = EXPORT["project"](pod, ("v1", "pods", "Pod", True))
        self.assertEqual(projected["spec"], {"claims": ["solo", "reader-tmp"]})
        self.assertNotIn("CANARY", json.dumps(projected))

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
    unittest.main()
