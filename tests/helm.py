"""Exercise the Helm reader and the installed offline command on made-up objects."""

import json
from pathlib import Path
import re
import runpy
import subprocess
import sys
import tempfile
import unittest

from check import PVC, PV, inventory, item, obj, page, ref, resources

HELM = runpy.run_path(str(Path(__file__).resolve().parents[1] / "helm_preview.py"))
POLICY = HELM["POLICY"]
OLD = """---
# Source: db/templates/claim.yaml
apiVersion: v1
kind: PersistentVolumeClaim
metadata:
  name: solo
  annotations:
    helm.sh/resource-policy: " KEEP "
---
apiVersion: v1
kind: ConfigMap
metadata: {name: b}
data:
  script: |
    echo '---'
"""
HOOK = """apiVersion: batch/v1
kind: Job
metadata:
  name: cleanup
  annotations:
    helm.sh/hook: pre-install, post-delete
    helm.sh/hook-delete-policy: hook-succeeded
"""


class Files(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.old = self.write("old.yaml", OLD)
        self.new = self.write("new.yaml", json.dumps(obj("ConfigMap", "b")))
        self.hooks = self.write("hooks.yaml", "")
        self.raw = inventory()
        for entry in self.raw["lists"]:
            for live in entry["items"]:
                live["metadata"]["annotations"] = {}

    def write(self, name, text):
        file = self.folder / name
        file.write_text(text)
        return file


class Selection(Files):
    def plan(self, *args, **kwargs):
        plan = HELM["Plan"](self.raw, "lab")
        plan.select(self.old, *args, **kwargs)
        return plan

    def test_sources(self):
        plan = self.plan(hooks=self.hooks)
        self.assertEqual(plan.roots, {("", "ConfigMap", "lab", "b")})
        self.assertEqual(plan.gaps, [])
        plan = self.plan(self.new, no_hooks=True)
        self.assertEqual(plan.roots, {("", "PersistentVolumeClaim", "lab", "solo")})
        meta = item(self.raw, PVC)["metadata"]
        meta["annotations"][POLICY] = "keep"
        self.assertFalse(self.plan(self.new, no_hooks=True).roots)
        del meta["annotations"]
        self.assertIn("Live keep unknown", self.plan(self.new, no_hooks=True).gaps[0])

    def test_hook_source(self):
        self.assertIn("Hook list missing", self.plan().gaps[0])
        self.hooks.write_text(HOOK)
        self.assertIn("post-delete", self.plan(hooks=self.hooks).gaps[0])
        self.assertFalse(self.plan(self.new, hooks=self.hooks).gaps)
        self.old.write_text(OLD + "---\n" + HOOK)
        self.assertFalse(self.plan(no_hooks=True).gaps)
        self.assertEqual(len(self.plan(hooks=self.write("empty", "")).roots), 1)
        self.new.write_text(self.new.read_text() + "\n---\n" + HOOK.replace("post-delete", "pre-upgrade"))
        self.assertIn("pre-upgrade", self.plan(self.new, hooks=self.hooks).gaps[0])

    def test_label_alias_in_helm_output(self):
        self.old.write_text(OLD.replace("  name: solo", "  name: solo\n  labels: &id001 {app: db}\n  extra: *id001"))
        self.assertFalse(self.plan(no_hooks=True).gaps)

    def test_bad_file(self):
        for text in (OLD + OLD, OLD.replace("name: solo", "name: solo\n  name: bad"),
                     OLD.replace("name: solo", "name: [CANARY"), OLD.replace("name: solo", "name: *unknown")):
            self.old.write_text(text)
            with self.assertRaises(ValueError) as error:
                self.plan(no_hooks=True)
            self.assertNotIn("CANARY", str(error.exception))

    def test_namespace_and_identity(self):
        self.new.write_text(json.dumps(obj("PersistentVolumeClaim", "solo", "other")))
        plan = self.plan(self.new, no_hooks=True)
        self.assertEqual(len(plan.roots), 2)
        self.old.write_text(json.dumps(obj("Namespace", "lab", "")))
        self.assertEqual(self.plan(no_hooks=True).roots, {("", "Namespace", "", "lab")})


class Command(Files):
    def preview(self, code, *words, data=None, **kwargs):
        file = self.write("inventory.json", json.dumps(self.raw) if data is None else data)
        run = subprocess.run([PROGRAM, "--inventory", file, "-n", "lab", *words], text=True,
                             stderr=subprocess.PIPE, timeout=20, **kwargs)
        self.assertEqual(run.returncode, code, (run.stdout, run.stderr))
        self.assertNotIn("Traceback", run.stderr)
        return (run.stdout or "") + run.stderr

    def uninstall(self, code, *args, **kwargs):
        kwargs.setdefault("stdout", subprocess.PIPE)
        return self.preview(code, "--helm-uninstall", self.old, *(args or ["--no-hooks"]), **kwargs)

    def upgrade(self, code, *args):
        return self.preview(code, "--helm-upgrade", self.old, self.new, *(args or ["--no-hooks"]),
                            stdout=subprocess.PIPE)

    def test_example(self):
        root = Path(__file__).resolve().parents[1]
        page = (root / "docs/helm.md").read_text()
        script, expected = re.search(r"```sh\n(.+?)\n```\s+```text\n(.+?)```", page, re.S).groups()
        executable, *flags = script.split()
        self.assertEqual(executable, "./claimloss")
        run = subprocess.run([PROGRAM, *flags], cwd=root, capture_output=True, text=True, timeout=20)
        self.assertEqual(run.returncode, 2, run)
        self.assertEqual(run.stdout, expected)
        self.assertEqual(run.stderr, "")

    def test_direct_and_keep(self):
        out = self.uninstall(0, "--hooks", self.hooks)
        self.assertIn("PVC lab/solo stays (stored keep", out)
        self.assertIn("PV solo stays bound", out)
        self.assertEqual(out.count("\nPVC "), 2)
        self.assertEqual(out.count("\nPV "), 2)
        item(self.raw, PVC)["metadata"]["annotations"][POLICY] = "keep"
        self.old.write_text(json.dumps(obj("PersistentVolumeClaim", "solo")))
        out = self.uninstall(2)
        self.assertIn("PVC lab/solo goes (uninstall target)", out)
        self.assertIn("PV solo goes, disk deletion requested", out)
        self.old.write_text(json.dumps(obj("PersistentVolumeClaim", "shared")))
        out = self.uninstall(1)
        self.assertIn("PV shared stays released, disk stays", out)

    def test_blank_annotations(self):
        self.old.write_text(json.dumps(obj("PersistentVolumeClaim", "solo")))
        blank = "apiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: b\n  annotations:\n"
        self.old.write_text(self.old.read_text() + "\n---\n" + blank)
        self.new.write_text(blank)

        for out in (self.uninstall(2), self.upgrade(2)):
            self.assertRegex(out, r"PVC lab/solo goes \((uninstall target|dropped on upgrade)\)")

    def test_keep_is_not_gc_protection(self):
        # The kept PVC has one owner. The other PVC has two.
        self.old.write_text(OLD.replace("name: b", "name: a"))
        out = self.uninstall(2)
        self.assertIn("PVC lab/solo goes with its only owner ConfigMap/lab/a", out)
        self.assertIn("PVC lab/shared stays", out)
        self.assertIn("stored keep", out)
        self.old.write_text(OLD + "---\n" + json.dumps(obj("Namespace", "lab", "")))
        out = self.uninstall(2)
        self.assertIn("PVC lab/solo goes with Namespace/lab", out)

    def test_upgrade_reads_live_policy_and_zero_targets(self):
        self.assertIn("PVC lab/solo goes (dropped on upgrade)", self.upgrade(2))
        meta = item(self.raw, PVC)["metadata"]
        meta["annotations"][POLICY] = "keep"
        self.assertIn("PVC lab/solo stays (live keep", self.upgrade(0))
        del meta["annotations"]
        self.assertIn("Live keep unknown", self.upgrade(3))
        self.new.write_text(OLD)
        self.assertIn("still in the upgrade", self.upgrade(0))
        self.raw["lists"][0]["metadata"]["continue"] = "cut"
        self.assertIn("Unfinished list", self.upgrade(3))

    def test_hooks(self):
        self.assertIn("Hook list missing", self.uninstall(3, "--max-age", "1"))
        self.hooks.write_text(HOOK)
        out = self.uninstall(3, "--hooks", self.hooks)
        self.assertIn("post-delete", out)
        self.assertIn("PVC lab/solo unknown", out)
        self.assertIn("PVC lab/solo goes", self.upgrade(2, "--hooks", self.hooks))
        self.hooks.write_text(HOOK.replace("post-delete", "pre-upgrade"))
        self.assertIn("pre-upgrade", self.upgrade(3, "--hooks", self.hooks))
        self.old.write_text(OLD + "---\n" + HOOK.replace("Job", "PersistentVolumeClaim"))
        self.uninstall(0)

    def test_empty_yaml_documents_between_objects(self):
        manifest = OLD.replace("name: b", "name: a")
        self.old.write_text(manifest.replace("---", "---\n---", 2) + "---\n# no more resources\n---\nnull\n")

        out = self.uninstall(2)

        self.assertIn("PVC lab/solo goes with its only owner ConfigMap/lab/a", out)

    def test_no_ordinary_manifest(self):
        self.old.write_text("")
        self.hooks.write_text(HOOK)
        out = self.uninstall(3, "--hooks", self.hooks)
        self.assertIn("No ordinary objects", out)
        self.assertIn("post-delete", out)
        self.assertIn("PVC lab/solo unknown", out)
        self.assertIn("PV shared unknown", out)
        self.assertIn("No ordinary objects", self.uninstall(3))

    def test_hooks_in_complete_render(self):
        self.new.write_text(self.new.read_text() + "\n---\n" + HOOK)
        self.assertIn("PVC lab/solo goes", self.upgrade(2, "--hooks", self.new))
        self.new.write_text(self.new.read_text().replace("post-delete", "post-upgrade"))
        out = self.upgrade(3, "--hooks", self.new)
        self.assertEqual(out.count("post-upgrade"), 1)
        self.assertIn("hook-succeeded", out)
        self.assertIn("PVC lab/shared unknown", out)
        self.hooks.write_text(HOOK.replace("Job", "PersistentVolumeClaim").replace(
            "batch/v1", "v1").replace("cleanup", "shared").replace("post-delete", "post-install"))
        out = self.uninstall(0, "--hooks", self.hooks)
        self.assertIn("PersistentVolumeClaim/lab/shared is a hook", out)
        self.assertIn("PVC lab/shared stays", out)
        self.assertIn("Expected only hook", self.uninstall(3, "--hooks", self.old))

    def test_upgrade_also_changes_reclaim(self):
        before = page(self.raw, PV)["items"][0]
        claim = obj("PersistentVolumeClaim", "shared")
        self.old.write_text(json.dumps(claim) + "\n---\n" + json.dumps(before))
        self.new.write_text(json.dumps(before).replace("Retain", "Delete"))
        out = self.upgrade(3)
        self.assertIn("PVC lab/shared goes", out)
        self.assertIn("PV shared unknown", out)
        self.assertIn("reclaim policy may change", out)
        self.new.write_text(json.dumps(before))
        self.assertIn("PV shared stays released", self.upgrade(1))
        del before["spec"]["persistentVolumeReclaimPolicy"]
        self.new.write_text(json.dumps(before))
        before["spec"]["persistentVolumeReclaimPolicy"] = "Retain"
        self.assertIn("reclaim policy may change", self.upgrade(3))

    def test_unresolved_volume_owner(self):
        pv = item(self.raw, PV)
        pv["metadata"]["ownerReferences"] = [ref(obj("Namespace", "missing", ""))]
        self.assertIn("PV solo unknown", self.uninstall(3))
        pv["metadata"]["ownerReferences"] = [ref(item(self.raw, "namespaces"))]
        self.old.write_text(json.dumps(obj("Namespace", "lab", "")))
        self.assertIn("PV solo goes under the deletion rule, disk unknown", self.uninstall(3))

    def stateful(self, policy):
        sts = obj("StatefulSet", "db", version="apps/v1",
                  spec=dict(replicas=2, volumeClaimTemplates=[{"metadata": {"name": "data"}}],
                            persistentVolumeClaimRetentionPolicy=dict(whenDeleted=policy, whenScaled="Delete")))
        sts["metadata"]["annotations"] = {}
        self.raw["lists"].append(resources("statefulsets", sts))
        self.raw["expected"].append("apps/v1/statefulsets")
        claim = item(self.raw, PVC)
        claim["metadata"].update(name="data-db-0", ownerReferences=[])
        item(self.raw, PV)["spec"]["claimRef"] = ref(claim)
        self.old.write_text(json.dumps(sts))
        return sts, claim

    def test_templates(self):
        sts, claim = self.stateful("Retain")
        out = self.uninstall(0)
        self.assertIn("PVC lab/data-db-0 stays", out)
        self.assertIn("whenDeleted Retain, whenScaled Delete", out)
        sts["spec"]["persistentVolumeClaimRetentionPolicy"]["whenDeleted"] = "Delete"
        self.assertIn("no matching owner UID", self.uninstall(3))
        claim["metadata"]["ownerReferences"] = [ref(sts)]
        out = self.uninstall(2)
        self.assertIn("whenDeleted Delete", out)
        self.assertIn("owner UID matches", out)
        self.assertIn("goes with its only owner StatefulSet/lab/db", out)
        self.assertIn("PVC lab/data-db-0 goes", self.upgrade(2))
        self.new.write_text(json.dumps(sts).replace('"replicas": 2', '"replicas": 1'))
        self.assertIn("whenScaled Delete", self.upgrade(3))
        claim["metadata"]["ownerReferences"][0]["uid"] = "stale"
        self.assertIn("PVC lab/data-db-0 unknown", self.uninstall(3))

    def test_scale_up_and_defaults(self):
        sts, claim = self.stateful("Retain")
        self.new.write_text(json.dumps(sts).replace('"replicas": 2', '"replicas": 3'))
        self.assertIn("PVC lab/data-db-0 stays", self.upgrade(0))
        del sts["spec"]["persistentVolumeClaimRetentionPolicy"]
        self.assertIn("whenDeleted Retain, whenScaled Retain", self.uninstall(0))
        pod = item(self.raw, "pods")
        pod["metadata"]["ownerReferences"] = [ref(sts)]
        claim["metadata"]["ownerReferences"] = [ref(pod)]
        self.assertIn("goes with its only owner Pod/lab/writer", self.uninstall(2))

    def test_uncertain_storage(self):
        self.old.write_text(json.dumps(obj("PersistentVolume", "solo", "")))
        self.assertIn("PV solo goes under the deletion rule, disk unknown", self.uninstall(3))
        self.old.write_text(json.dumps(obj("PersistentVolumeClaim", "solo")))
        item(self.raw, PV)["spec"]["claimRef"]["uid"] = "old"
        self.assertIn("PV solo unknown", self.uninstall(3))
        item(self.raw, PV)["spec"]["claimRef"] = ref(item(self.raw, PVC))
        for volume in page(self.raw, PV)["items"]:
            volume["spec"]["csi"] = dict(driver="example", volumeHandle="same")
        out = self.uninstall(3)
        self.assertEqual(out.count("shared CSI disk"), 2)
        self.assertNotIn("disk stays", out)

    def test_files(self):
        self.uninstall(3, data='{"lists":[], "lists":[]}')
        self.old.write_text("kind: [CANARY")
        self.assertNotIn("CANARY", self.uninstall(3))
        self.old.write_text(json.dumps(obj("PersistentVolumeClaim", "absent")))
        self.assertIn("Missing live", self.uninstall(3))
        self.old.write_text(json.dumps(obj("PersistentVolumeClaim", "solo")))
        out = self.uninstall(3, "--no-hooks", "--max-age", "10")
        self.assertIn("PVC lab/solo goes", out)
        self.assertIn("Missing or invalid taken", out)
        if Path("/dev/full").exists():
            with open("/dev/full", "w") as full:
                self.uninstall(3, stdout=full)

    def test_missing_policy_and_empty_upgrade(self):
        self.new.write_text("")
        self.assertIn("empty render", self.upgrade(3))
        self.old.write_text(json.dumps(obj("PersistentVolumeClaim", "solo")))
        pv = item(self.raw, PV)
        del pv["spec"]["persistentVolumeReclaimPolicy"]
        self.assertIn("PV solo unknown", self.uninstall(3))
        pv["spec"]["persistentVolumeReclaimPolicy"] = "Recycle"
        self.assertIn("scrubbed", self.uninstall(3))

    def test_truncated_engine_output(self):
        for code, output in [(0, ""), (1, "LOSS. Claims that go: 1.\n"), (2, "LOSS. Claims that go: 0.\n")]:
            with self.assertRaises(ValueError):
                HELM["losses"](subprocess.CompletedProcess([], code, stdout=output))

    def test_usage_cannot_start_live_mode(self):
        helm = ["--helm-uninstall", self.old]
        for words in [helm, [*helm, "-n", "lab"], ["--hooks", self.hooks, "ns/lab"],
                      ["--inventory", self.old, "-n", "lab", *helm, "--helm-upgrade", self.old, self.new],
                      ["--inventory", self.old, "-n", "lab", *helm, "ns/lab"],
                      ["--inventory", self.old, "-n", "lab", *helm, "--hooks", self.hooks, "--no-hooks"]]:
            run = subprocess.run([PROGRAM, *words], capture_output=True, timeout=10)
            self.assertEqual(run.returncode, 64, run)


if __name__ == "__main__":
    PROGRAM = sys.argv.pop(1)
    unittest.main()
