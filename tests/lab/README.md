# Disposable controller checks

Use a private disposable Linux machine. These scripts create and delete
objects. Use an empty directory with no existing configuration or data and
free loopback ports 26379, 26380, 26443 and 26444. The test manager uses
host paths. The lab uses a throwaway certificate with full control, no
etcd authentication, no worker nodes and no real storage. Destroy the
machine after the checks.

Copy the scripts here and the inventory script into that directory. Put
the following files beside them. Verify release checksums before running.

* etcd from etcd-io/etcd v3.6.6, linux-amd64
* kubectl, kube-apiserver, kube-controller-manager from
  https://dl.k8s.io/release/v1.35.0/bin/linux/amd64/
* snapshot-controller from registry.k8s.io/sig-storage/snapshot-controller:v8.4.0
* volumesnapshotclasses.yaml, volumesnapshots.yaml, volumesnapshotcontents.yaml
  from [external-snapshotter v8.4.0](https://github.com/kubernetes-csi/external-snapshotter/tree/v8.4.0/client/config/crd)
  with the snapshot.storage.k8s.io_ prefix removed

Set PROGRAM to the absolute path of the built binary. Run in Bash.

```sh
bash start.sh
export HOME=$PWD/home KUBECONFIG=$PWD/lab.conf PATH=$PWD:$PATH
python3 demo.py
./inventory > bound.json
"$PROGRAM" -f bound.json cm/demo/a
"$PROGRAM" -f bound.json namespace/demo
"$PROGRAM" -f bound.json cm/demo/b
"$PROGRAM" -f bound.json pvc/demo/shared
```

Expect 2, 2, 0 and 1. Preview exits above zero are intentional.
To reproduce discovery denials, give a synthetic user a list role and
use kubectl impersonation in the lab.

```sh
kubectl create clusterrole lab-reader --verb=list --resource=pv,pvc,namespaces,configmaps
kubectl create clusterrolebinding lab-reader --clusterrole=lab-reader --user=lab-reader
mkdir limited
printf '%s\n' '#!/bin/sh' 'exec ./kubectl --as=lab-reader "$@"' > limited/kubectl
chmod +x limited/kubectl
PATH=$PWD/limited:$PATH ./inventory > partial.json
"$PROGRAM" -f partial.json cm/demo/a
```

Both exit 3. The remaining tests use the generated lab credentials.
The two judge batches use distinct namespaces and seeds 2612000 + index.
Each graph has 3 to 8 ConfigMaps, three pending claims and either 1 to 3
direct targets or the namespace. Every fourth graph has a two-node cycle.
The judge submits background deletes with UID preconditions. After 25 s
it compares membership at 10 s intervals until two samples agree. This
checks observed membership at rest and does not prove convergence.

```sh
python3 judge.py generate 500
python3 judge.py compare 500 "$PROGRAM"
python3 judge.py stage 500 500
sleep 6
./inventory > full.json
python3 judge.py delete 500 500
python3 judge.py full 500 500 full.json "$PROGRAM"
python3 -u controllers.py
```

The generate batch saves raw object lists with no discovery record.
The staged batch uses the same complete file for all previews. Wait for
controllers to settle before collecting it. A terminating object in any
namespace blocks a clear result. The snapshot test creates a fake CSI
content object with a simulated ready status. In the absence of a driver
its finalizer can keep the object terminating. Run this test at the end.
