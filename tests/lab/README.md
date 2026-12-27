# Disposable controller checks

These tests create and delete objects. Use a private disposable Linux
machine with an empty working directory, no existing configuration and
free loopback ports 26379, 26380, 26443 and 26444. The lab uses host
paths, a throwaway certificate with full control, no etcd authentication,
no worker nodes and no real storage. Destroy the machine after testing.

Copy this directory's scripts into the lab. Extract the manual release
archive there with `tar -xzf ARCHIVE --strip-components=1`. Put these
verified Linux amd64 programs beside the scripts.

* etcd from etcd-io/etcd v3.6.6
* kubectl, kube-apiserver and kube-controller-manager of the same version.
  For example, append each program name to
  `https://dl.k8s.io/release/v1.38.0/bin/linux/amd64/` to get its download URL.
  Append `.sha256` to that URL to check the file. Repeat in fresh labs for
  1.33.13, 1.34.13, 1.35.12, 1.36.8 and 1.37.4.
* For the snapshot run include snapshot-controller from
  registry.k8s.io/sig-storage/snapshot-controller:v8.4.0 and
  volumesnapshotclasses.yaml, volumesnapshots.yaml, volumesnapshotcontents.yaml
  from [external-snapshotter v8.4.0](https://github.com/kubernetes-csi/external-snapshotter/tree/v8.4.0/client/config/crd)
  with the snapshot.storage.k8s.io_ prefix removed.

## Live checks

Run in Bash. Without the snapshot files use `bash start.sh --no-snapshots`,
omit `--snapshots` from access.py and skip the last snapshot controller test.

```sh
bash start.sh
export HOME=$PWD/home KUBECONFIG=$PWD/lab.conf PATH=$PWD:$PATH
export PROGRAM=$PWD/claimloss
sleep 5
python3 demo.py
python3 access.py --snapshots
python3 methods.py
bash render.sh
python3 damage.py
python3 interrupt.py
python3 recover.py
python3 bench.py
```

The demo has two bound claims. Removing a takes solo. Removing both
a and b also takes shared. The access test creates RoleBindings in demo
for view, edit and admin, and a ClusterRoleBinding for cluster-admin.
With no snapshot API all four can clear cm/b. With the CRDs installed
the three limited roles cannot list snapshots. In both cases they
can report the loss of solo but cannot read its PV. A Secret between
cm/start and a pending PVC tests the difference between view and edit.

The audit test reads the server's metadata log for previews made through
an impersonating kubectl wrapper. The render test runs both pipeline
commands on Kustomize output and supplies the inventory for damage.py.
Interrupt kills only the preview it launched. Recovery executes the
printed patch on a fresh PV and checks binding after replacing its claim.
The benchmark pads a quiet lab with ConfigMaps. Check the printed object
counts before using the five timings.

## Judge batches

The two batches use distinct namespaces and seeds 2612000 + index.
Each graph has 3 to 8 ConfigMaps, three pending claims and either 1 to 3
direct targets or the namespace. Every fourth graph has a two-node cycle.
The judge submits background deletes with UID preconditions. After 25 s
it compares membership at 10 s intervals until two samples agree. This
checks observed membership at rest. Convergence is an assumption.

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

The first batch uses raw lists and expects 3 with the known losses.
The second uses one complete export and expects 0 or 1. Let controllers
settle before collecting. A claim whose owner is terminating gives 3. For a shorter run use the stage, delete and full commands with
start 1100 and count 50. Run controllers.py last. It checks the CRD warning and records whether
the dependent disappeared within 40 seconds. A surviving claim must
still reference the missing owner. Its fake CSI content
uses simulated readiness. Without a driver a finalizer can keep the
Delete content terminating. Stop each lab process by the PID recorded
by start.sh before reusing ports.
