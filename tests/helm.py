"""Exercise the Helm reader and the installed offline command on made-up objects."""

import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest

from check import MAP, PVC, PV, inventory, item, obj, page, ref, resources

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
        for text in ("", OLD + OLD, OLD.replace("name: solo", "name: solo\n  name: bad"),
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


if __name__ == "__main__":
    PROGRAM = sys.argv.pop(1)
    unittest.main()
