# claimloss

`kubectl delete namespace monitoring` doesn't say that a disk goes with it. Ask first: `kubectl claimloss namespace monitoring` previews storage losses and deletes nothing.

**Exit 0 covers only the losses listed below.** The preview assumes background deletion. A stale inventory, changes during the check or lost encryption keys can hide data loss. [Check the limits](#limits) first.

[![proved build](https://github.com/BackendCat/claimloss/actions/workflows/proved.yml/badge.svg)](https://github.com/BackendCat/claimloss/actions/workflows/proved.yml)
[![Rattle at commit 3237c14](https://img.shields.io/badge/Rattle-3237c14-5cc8b8)](https://github.com/anthropics/rattle/tree/3237c1496bb7566637d2bacf51c67d8c984d4e56)
[![Linux and macOS](https://img.shields.io/badge/platform-Linux%20%7C%20macOS-e9a93c)](#install)
[![license: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

Independent project. No Kubernetes affiliation or endorsement.

## Example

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

The suggested command checks the IDs (UIDs) of the volume and its bound claim and sets the volume policy to `Retain`. claimloss never runs it.

## Install

The proved build is for x86-64 Linux with AVX2.
[Mac, ARM Linux and older PCs](docs/portable.md) have optional `-unproved` downloads.
Unproved means this build lacks Rattle's compiler proof.
[Set `file`](docs/portable.md#download-and-check) for these downloads and run
`gh attestation verify "$file" --repo BackendCat/claimloss --source-ref refs/tags/v0.3.1 --signer-workflow BackendCat/claimloss/.github/workflows/unproved.yml`.

### Proved build

Python 3.10+. Live checks need kubectl. Expect status 2 for this example.

<!-- script -->
```sh
curl -fLO "https://github.com/BackendCat/claimloss/releases/download/v0.3.1/claimloss-0.3.1-linux-x86_64.tar.gz{,.sha256}" &&
  sha256sum -c claimloss-0.3.1-linux-x86_64.tar.gz.sha256 &&
  tar -xf claimloss-0.3.1-linux-x86_64.tar.gz &&
  cd claimloss-0.3.1-linux-x86_64 &&
  ./claimloss --inventory monitoring.json namespace monitoring
```
<!-- status 2 -->

For kubectl, keep the files together and run `export PATH="$PWD:$PATH"`.

## Use

Use `kubectl delete` targets.

```sh
kubectl claimloss namespace shop shop-test
kubectl claimloss -n shop statefulset/db pvc/uploads
kubectl claimloss -n shop deployments -l app=web
kubectl claimloss --context staging -f folder/
helm get manifest web -n shop | kubectl claimloss -n shop -f -
```

Check the context and server. One call previews all its targets together. The last line shows what `helm uninstall web` could lose, and it also counts claims marked `helm.sh/resource-policy: keep`, which Helm leaves in place.

Stuck in `Terminating`? Before forcing deletion, ask about the claim for the command that can still [save the disk](docs/terminating.md). Standard error names blockers.

| Exit | Meaning |
|---|---|
| 0 | No claim, snapshot or `emptyDir` volume goes |
| 1 | A claim or snapshot goes without a `Delete` disk |
| 2 | A claim goes with a `Delete` disk |
| 3 | Incomplete input, possible operator losses or write failure. Known losses appear when possible |
| 4 | Only `emptyDir` loss detected |
| 64 | Invalid arguments |

Stop on any nonzero exit. Recheck just before deleting.

Offline, substitute your kubeconfig for FILE. Run `(t=$(mktemp ./.inv.XXXXXXXX) && trap 'rm -f "$t"' EXIT && KUBECONFIG=FILE ./inventory >"$t" && test ! -d cluster.json && ln "$t" cluster.json)`. On success use `--inventory cluster.json`. [Limit its age](docs/guarantees.md#saved-inventories) with `--max-age SECONDS`. Keep it private. It omits Secret values but includes names and handles. [`--prune old new`](docs/prune.md) compares rendered folders for Flux, Argo CD or CI. Use `-n NAME` for omitted namespaces.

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

Helm may keep a flagged claim (`helm.sh/resource-policy: keep`). Without a provisioner, `Delete` may do nothing. Some drivers delete snapshots too. OpenShift is untested.

On Linux, 0.2.0 read 5,000 claims, volumes and Pods each in 0.25 seconds and 44 MiB. All lists stay in memory.

## What is proved

Rattle checks that the rule finds exactly the deletions in the supplied graph. Exit 0 requires complete lists and no deleted claim. Tests cover reading the cluster, matching owners and printing. All 300 random cases matched Kubernetes 1.38 deletions. [Each promise and what holds it](docs/guarantees.md). Nobody has audited it, and Rattle is a research preview.

## Other tools

- [topo-impact](https://github.com/spro1/kubectl-topo-impact) maps dependencies and reclaim policies on a dashboard.
- [can-i-lose-data](https://github.com/mochiwright/can-i-lose-data) shows which accounts could destroy data for good.
- [kubectl-tree](https://github.com/ahmetb/kubectl-tree) draws the owners of one object.
- [Velero](https://velero.io) makes backups and restores them. No preview replaces that.
- `kubectl delete --dry-run=server` checks rights and admission on the real server. It names only the objects that you named.

## More

[Guarantees](docs/guarantees.md), [checks before a prune](docs/prune.md), [building and testing](CONTRIBUTING.md), [tests on a throwaway cluster](tests/lab/README.md).

MIT, see [LICENSE](LICENSE). Code of others: [SOURCES.md](SOURCES.md).

AI agents (Claude and Codex) wrote the code, the proofs and the texts. [docs/guarantees.md](docs/guarantees.md) says what is proved, what is tested and what is trusted.
