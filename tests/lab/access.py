"""Check the installed plugin with Kubernetes' own RoleBindings in demo."""

import os
from pathlib import Path
import subprocess
import sys

from controllers import BASE, MAP, PVC, SPEC, api, create, ref, wait


def check(role, args, status, *expected):
    path = str(Path("try-" + role).resolve()) + ":" + os.environ["PATH"]
    command = ["./kubectl", "claimloss", "-n", "demo", *args.split()]
    preview = subprocess.run(command, capture_output=True, text=True, env=dict(os.environ, PATH=path), timeout=45)
    assert preview.stdout.startswith("Context lab  Server https://127.0.0.1:26443"), preview
    assert preview.returncode == status, preview
    for word in expected:
        assert word in preview.stdout + preview.stderr, preview
    assert ("No claim, snapshot" in preview.stdout) == (status == 0), preview
    print(role, args, preview.returncode)


def bind(role):
    name = "try-" + role
    if role == "cluster-admin":
        kind = ["clusterrolebinding"]
    else:
        kind = ["rolebinding", "-n", "demo"]
    subprocess.run(["./kubectl", "create", *kind, name, "--clusterrole=" + role, "--user=" + name], check=True)
    folder = Path(name)
    folder.mkdir()
    wrapper = folder / "kubectl"
    wrapper.write_text('#!/bin/sh\nexec ./kubectl --as=' + name + ' "$@"\n')
    wrapper.chmod(0o700)


def run(snapshots, existing):
    roles = ["view", "edit", "admin", "cluster-admin"]
    for role in roles:
        if not existing:
            bind(role)
        limited = role != "cluster-admin"
        check(role, "cm/b", 3 if limited and snapshots else 0,
              "Cannot list snapshot" if limited and snapshots else "No claim, snapshot")
        check(role, "configmap/a", 3 if limited else 2, "Claim demo/solo", "1Mi",
              "Disk outcome unknown" if limited else "patch pv")
        check(role, "cm/misspelled", 3, "not found")

    maps = BASE + "/demo/configmaps"
    parent = create(maps, MAP, "start")
    secret = create(BASE + "/demo/secrets", "Secret", "middle", ownerReferences=[ref(parent)])
    claims = BASE + "/demo/persistentvolumeclaims"
    create(claims, PVC, "through", SPEC, ownerReferences=[ref(secret)])
    wait(claims, "through", lambda obj: obj.get("status", {}).get("phase") == "Pending")
    for role in roles:
        if role == "view":
            check(role, "cm/start", 3, "owner that is missing", "demo/through")
        else:
            check(role, "cm/start", 3 if snapshots and role != "cluster-admin" else 1, "Claim demo/through")


if __name__ == "__main__":
    run("--snapshots" in sys.argv, "--existing" in sys.argv)
