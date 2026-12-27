"""Run the installed launcher against a made-up kubectl and API, from arguments to exit status."""

import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
import unittest

from check import MAP, PV, PVC, inventory, item, obj, page

# Plays kubectl config view, kubectl get and kubectl proxy from the files beside it.
KUBECTL = '''#!/usr/bin/env python3
import http.server, json, os, socketserver, sys
folder = os.path.dirname(os.path.abspath(__file__))
state = json.load(open(folder + "/state.json"))
words = sys.argv[1:]
if "config" in words:
    print("lab", "https://127.0.0.1:1", "", sep="\\n", end="")
elif "get" in words:
    json.dump(words, open(folder + "/get.json", "w"))
    print(state["found"])
    sys.exit(state["status"])
elif "proxy" in words:
    class Handler(http.server.BaseHTTPRequestHandler):
        def address_string(self):
            return "socket"
        def log_message(self, *rest):
            pass
        def do_GET(self):
            body = state["api"].get(self.path.split("?")[0])
            data = json.dumps(body).encode()
            self.send_response(200 if body else state["denied"])
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
    path = next(word for word in words if word.startswith("--unix-socket=")).partition("=")[2]
    socketserver.UnixStreamServer(path, Handler).serve_forever()
'''


def served(raw):
    """The answers of an API server that holds the objects of an inventory."""
    api, groups = {}, {}
    for entry in raw["lists"]:
        version, name = entry["apiVersion"], entry["resource"]
        base = "/api/v1" if version == "v1" else "/apis/" + version
        api.setdefault(base, dict(resources=[]))["resources"].append(
            dict(name=name, kind=entry["kind"], namespaced=entry["namespaced"], verbs=["list"]))
        if version != "v1":
            groups[version.partition("/")[0]] = version
        full = name in (PVC, PV, "pods", "volumesnapshots", "volumesnapshotcontents")
        items = []
        for source in entry["items"]:
            sample = json.loads(json.dumps(source))
            if name == "pods":
                sample["spec"] = dict(volumes=[dict(name=volume, emptyDir={}) for volume in source["spec"]["temporary"]])
            items.append(sample)
        kind = entry["kind"] + "List" if full else "PartialObjectMetadataList"
        for path, chosen in [("", items)] + [("/namespaces/lab", items)] * entry["namespaced"]:
            api[base + path + "/" + name] = dict(kind=kind, metadata=dict(resourceVersion="7"), items=chosen)
        if name == "namespaces":
            api["/api/v1/namespaces/lab"] = dict(items[0], metadata=dict(items[0]["metadata"], resourceVersion="7"))
    api["/apis"] = dict(groups=[dict(name=group, versions=[dict(groupVersion=version)],
                                     preferredVersion=dict(groupVersion=version)) for group, version in groups.items()])
    return api


class Live(unittest.TestCase):
    def run_live(self, raw, words, *found, status=0, without=()):
        api = served(raw)
        for path in without:
            del api[path]
        rows = "\n".join(" ".join([x["kind"], x["metadata"].get("namespace", "<none>"), x["metadata"]["uid"],
                                   x["metadata"]["name"]]) for x in found)
        with tempfile.TemporaryDirectory() as folder:
            tool = Path(folder) / "kubectl"
            tool.write_text(KUBECTL)
            tool.chmod(0o700)
            (Path(folder) / "state.json").write_text(json.dumps(dict(found=rows, status=status, api=api, denied=403)))
            run = subprocess.run([PROGRAM, *words], capture_output=True, text=True, timeout=30,
                                 env=dict(os.environ, PATH=folder + ":" + os.environ["PATH"]))
            asked = Path(folder) / "get.json"
            self.asked = json.loads(asked.read_text()) if asked.exists() else []
        self.assertTrue(run.stdout.startswith("Context lab  Server https://127.0.0.1:1  Default namespace "), run)
        return run

    def test_prune_namespace(self):
        with tempfile.TemporaryDirectory() as folder:
            before, after = Path(folder, "before"), Path(folder, "after")
            before.mkdir()
            after.mkdir()
            (before / "claim.json").write_text(json.dumps(obj("PersistentVolumeClaim", "solo", "")))
            run = self.run_live(inventory(), ["-n", "lab", "--prune", str(before), str(after)])
            self.assertEqual(run.returncode, 2, run)
            self.assertIn("lab/solo", run.stdout)

    def test_statuses(self):
        raw = inventory()
        a, b = page(raw, MAP)["items"]
        self.assertEqual(self.run_live(raw, ["cm", "b", "-n", "lab"], b).returncode, 0)
        self.assertIn("--namespace=lab", self.asked)
        self.assertEqual(self.asked[-2:], ["cm", "b"])
        run = self.run_live(raw, ["cm/a"], a)
        self.assertEqual(run.returncode, 2, run)
        self.assertIn("kubectl --context=lab patch pv solo", run.stdout)
        self.assertFalse(any(word.startswith("--namespace") for word in self.asked))
        self.assertEqual(self.run_live(raw, ["pvc/shared"], page(raw, PVC)["items"][0]).returncode, 1)
        page(raw, "pods")["items"][0]["spec"]["temporary"] = ["data"]
        self.assertEqual(self.run_live(raw, ["pod/writer"], item(raw, "pods")).returncode, 4)

    def test_every_target_counts(self):
        raw = inventory()
        a, b = page(raw, MAP)["items"]
        space = item(raw, "namespaces")
        self.assertIn("lab/shared", self.run_live(raw, ["cm", "a", "b"], a, b).stdout)
        # Only the whole cluster shows what goes with a namespace.
        self.assertIn("lab/shared", self.run_live(raw, ["cm/b", "ns/lab"], b, space).stdout)
        self.assertEqual(self.run_live(raw, ["cm/b", "cm/typo"], b, status=1).returncode, 3)
        self.assertEqual(self.run_live(raw, ["cm", "-l", "app=x"]).returncode, 3)

    def test_denied(self):
        raw = inventory()
        b = page(raw, MAP)["items"][1]
        for name in (PVC, "pods"):
            run = self.run_live(raw, ["cm/b"], b, without=["/api/v1/namespaces/lab/" + name])
            self.assertEqual(run.returncode, 3, run)
        run = self.run_live(raw, ["cm/b"], b, without=["/api/v1/persistentvolumes"])
        self.assertEqual(run.returncode, 0, run)
        run = self.run_live(raw, ["ns/lab"], item(raw, "namespaces"), without=["/api/v1/" + PVC])
        self.assertEqual(run.returncode, 3, run)
        self.assertIn("Claim lab/solo", run.stdout)

    def test_interrupt_ends_the_script(self):
        with tempfile.TemporaryDirectory() as folder:
            tool = Path(folder) / "kubectl"
            tool.write_text("#!/bin/sh\necho >> \"$0.asked\"\nexec sleep 9\n")
            tool.chmod(0o700)
            asked = Path(folder) / "kubectl.asked"
            script = '"$0" namespace lab; echo the next line, perhaps a delete'
            with subprocess.Popen(["env", "--default-signal=INT", "bash", "-c", script, PROGRAM], start_new_session=True,
                                  env=dict(os.environ, PATH=folder + ":" + os.environ["PATH"]),
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True) as shell:
                while not asked.exists():
                    self.assertIsNone(shell.poll())
                    time.sleep(0.05)
                os.killpg(shell.pid, signal.SIGINT)
                out, _ = shell.communicate(timeout=15)
            self.assertEqual((shell.returncode, out), (-signal.SIGINT, ""))


if __name__ == "__main__":
    PROGRAM = sys.argv.pop(1)
    unittest.main()
