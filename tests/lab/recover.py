"""Use only with the generated disposable cluster from start.sh."""

import shlex
import subprocess
from controllers import BASE, PVC, SPEC, api, create, delete, absent, wait

VOLUMES = "/api/v1/persistentvolumes"
CLAIMS = BASE + "/demo/persistentvolumeclaims"


def recover():
    source = create(CLAIMS, PVC, "trial", dict(SPEC, storageClassName="demo-delete"))
    bound = wait(CLAIMS, "trial", lambda obj: obj["status"]["phase"] == "Bound")
    name = bound["spec"]["volumeName"]

    preview = subprocess.run(["./kubectl", "claimloss", "-n", "demo", "pvc/trial"],
                             capture_output=True, text=True, timeout=30)
    assert preview.returncode == 2, preview
    line, = [s for s in preview.stdout.splitlines() if s.startswith("  kubectl ") and " patch " in s]
    command = shlex.split(line)
    assert command[:6] == ["kubectl", "--context=lab", "patch", "pv", name, "--type=json"]
    assert source["metadata"]["uid"] in command[-1]
    subprocess.run(command, check=True, timeout=15)
    volume = api("GET", VOLUMES + "/" + name)
    assert volume["spec"]["persistentVolumeReclaimPolicy"] == "Retain"
    delete(CLAIMS + "/trial")
    absent(CLAIMS, "trial")
    wait(VOLUMES, name, lambda obj: obj["status"]["phase"] == "Released")

    new = create(CLAIMS, PVC, "replacement", dict(SPEC, storageClassName="demo-delete", volumeName=name))
    reference = dict(kind=PVC, apiVersion="v1", name="replacement", namespace="demo",
                     uid=new["metadata"]["uid"])
    api("PATCH", VOLUMES + "/" + name, dict(spec=dict(claimRef=reference)))
    rebound = wait(CLAIMS, "replacement", lambda obj: obj["status"]["phase"] == "Bound")
    assert rebound["spec"]["volumeName"] == name
    assert api("GET", VOLUMES + "/" + name)["spec"]["claimRef"]["uid"] == reference["uid"]
    stale = subprocess.run(command, capture_output=True, timeout=15)
    assert stale.returncode != 0
    print("Retain, Released, rebound to replacement, stale patch refused")


if __name__ == "__main__":
    recover()
