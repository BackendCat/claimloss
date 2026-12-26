# claimloss

`kubectl delete namespace monitoring` doesn't say that a disk goes with it. Ask first: `kubectl claimloss namespace monitoring` names the volumes and snapshots that would go, and deletes nothing.

[![proved build](https://github.com/BackendCat/claimloss/actions/workflows/proved.yml/badge.svg)](https://github.com/BackendCat/claimloss/actions/workflows/proved.yml)
[![Rattle at commit 3237c14](https://img.shields.io/badge/Rattle-3237c14-5cc8b8)](https://github.com/anthropics/rattle/tree/3237c1496bb7566637d2bacf51c67d8c984d4e56)
[![platform: x86-64 Linux](https://img.shields.io/badge/platform-x86--64%20Linux-e9a93c)](#install)
[![license: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

This is not a Kubernetes project, and the Kubernetes project does not endorse it.

## Example

The archive holds a made-up cluster, so this needs no real one:

<!-- output of the next script -->
```text
$ ./claimloss --inventory monitoring.json namespace monitoring
Inventory of 2026-12-01T09:30:00Z. Context example  Server https://192.0.2.1:6443
LOSS. Claims that go: 1. Disks set to Delete: 1. Disks unknown: 0. Snapshots that go: 0.
Claim monitoring/metrics (8Gi) goes with Namespace/monitoring. The disk goes too: PV metrics-data has reclaim policy Delete.
  Referenced by Pod/monitoring/collector.
  To keep the disk, run this first. It fails if the PV or its claim changed.
  kubectl --context=example patch pv metrics-data --type=json -p='[...
```

The last line, cut here, sets the policy of that one volume to `Retain`. claimloss prints it and never runs it.

## Install

You need Linux on x86-64, Python 3.10 or later, and kubectl for a real cluster. The last line is the example above:

<!-- script -->
```sh
curl -fLO "https://github.com/BackendCat/claimloss/releases/download/v0.1.0/claimloss-0.1.0-linux-x86_64.tar.gz{,.sha256}" &&
  sha256sum -c claimloss-0.1.0-linux-x86_64.tar.gz.sha256 &&
  tar -xf claimloss-0.1.0-linux-x86_64.tar.gz &&
  cd claimloss-0.1.0-linux-x86_64 &&
  ./claimloss --inventory monitoring.json namespace monitoring
```
<!-- status 2 -->

Then put the folder on your PATH: `export PATH="$PWD:$PATH"`. kubectl finds the plugin there. Keep its files together.

## Use

Write what you would give to `kubectl delete`. kubectl itself looks up the names, so they mean the same.

```sh
kubectl claimloss namespace shop shop-test
kubectl claimloss -n shop statefulset/db pvc/uploads
kubectl claimloss -n shop deployments -l app=web
kubectl claimloss --context staging -f folder/
helm get manifest web -n shop | kubectl claimloss -n shop -f -
```

All targets count as deleted together. The first line names the context and the server: check it.

| Exit | Meaning |
|---|---|
| 0 | No claim, snapshot or `emptyDir` volume goes |
| 1 | A claim or snapshot goes, but no disk that is set to `Delete` |
| 2 | A claim goes, and its disk is set to `Delete` |
| 3 | Unknown. Something could not be read, or an operator may delete more. Losses found so far are shown |
| 4 | Only files in `emptyDir` volumes go |
| 64 | The command line is wrong |

So `kubectl claimloss namespace shop && kubectl delete namespace shop` goes on only after a 0.

To ask without access, save the cluster with `KUBECONFIG=FILE inventory > cluster.json` and use `--inventory cluster.json`. The file names all objects, but holds no Secret values. [`--prune old new`](docs/prune.md) compares two rendered folders for Flux, Argo CD or CI.

## What it knows

- **Owners.** A claim goes when all its owners go, through any number of steps. That covers StatefulSets with `whenDeleted: Delete` and ephemeral volumes.
- **Reclaim policy.** It reads the volume and checks that volume and claim name each other.
- **Snapshots.** It names those that go, and the `deletionPolicy` of their content.
- **Rights.** If you can't list something that matters, the answer is 3.
- **Operators.** If a custom resource goes and a claim beside it stays, the answer is 3. Operators can delete claims without any mark on them.

## Limits

These can still take data after a 0:

- A container's own files outside its volumes, and inline CSI volumes. They go with every Pod.
- Changes after the answer. Ask right before you delete.
- Data that an operator, a finalizer or a Helm hook deletes outside the cluster, such as a cloud database.
- Secrets. An encryption key can go while the encrypted disk stays.
- Another volume that uses the same disk. It is named only for CSI volumes.

It can also say too much: it names a claim that Helm keeps by `helm.sh/resource-policy: keep`, and `Delete` on a volume without a provisioner may delete nothing. It assumes background deletion, the default of kubectl. OpenShift is not tested.

It keeps the lists of the cluster in memory. With 5,000 objects an answer took 0.3 seconds on a quiet test server and 1.7 on a busy one.

## What is proved

The rule that decides what goes is written in Rattle, a language whose compiler checks proofs about the code. Proved: in the graph that it gets, the rule finds exactly the objects that go, and exit 0 needs finished lists and no claim among them. Reading the cluster, joining owners and printing are tested, not proved. We compared the answers with what Kubernetes 1.38 deleted in 300 random cases, and none differed. [Each promise and what holds it](docs/guarantees.md). Nobody has audited it, and Rattle is a research preview.

## Other tools

- [topo-impact](https://github.com/spro1/kubectl-topo-impact) shows what breaks when something goes: Services, Ingresses, Pods, with the field behind each link and a dashboard. It also reads reclaim policies.
- [can-i-lose-data](https://github.com/mochiwright/can-i-lose-data) shows which accounts could destroy data for good.
- [kubectl-tree](https://github.com/ahmetb/kubectl-tree) draws the owners of one object.
- [Velero](https://velero.io) makes backups and restores them. No preview replaces that.
- `kubectl delete --dry-run=server` checks rights and admission on the real server. It names only the objects that you named.

## More

[Guarantees](docs/guarantees.md), [checks before a prune](docs/prune.md), [building and testing](CONTRIBUTING.md), [tests on a throwaway cluster](tests/lab/README.md).

MIT, see [LICENSE](LICENSE). Code of others: [SOURCES.md](SOURCES.md).
