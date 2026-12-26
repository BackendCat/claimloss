# claimloss

Preview Kubernetes claim and snapshot loss before deleting objects together.
`kubectl claimloss namespace/monitoring` shows the current context and server first.

[![Rattle 3237c1496](https://img.shields.io/badge/Rattle-3237c1496-blue)](https://github.com/anthropics/rattle/commit/3237c1496bb7566637d2bacf51c67d8c984d4e56)
[![Linux x86_64](https://img.shields.io/badge/Linux-x86__64-blue)](#install)
[![MIT license](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

Try the archive in a minute on Linux x86_64 with Python 3.10+.
The [example](#example) uses made-up data. Live checks also need [kubectl](#install).

## Example

Would removing the monitoring namespace cost the collector its disk?
Run in an empty folder with Bash. The example exits 2. Leave the printed patch alone.

<!-- script -->
```sh
curl -fsSLO https://github.com/BackendCat/claimloss/releases/download/v0.1.0/claimloss-0.1.0-linux-x86_64.tar.gz
curl -fsSLO https://github.com/BackendCat/claimloss/releases/download/v0.1.0/claimloss-0.1.0-linux-x86_64.tar.gz.sha256
sha256sum -c claimloss-0.1.0-linux-x86_64.tar.gz.sha256 &&
tar -xzf claimloss-0.1.0-linux-x86_64.tar.gz
cd claimloss-0.1.0-linux-x86_64
./claimloss --inventory monitoring.json ns/monitoring
```
<!-- output -->
```text
claimloss-0.1.0-linux-x86_64.tar.gz: OK
Claim monitoring/metrics (8Gi) goes with Namespace/monitoring. PV metrics-data requests disk deletion (Delete).
  Referenced by Pod/monitoring/collector.
  To keep this PV after claim deletion, check your context, then run
  kubectl patch pv metrics-data --type=json -p='[{"op":"test","path":"/metadata/uid","value":"volume"},{"op":"test","path":"/spec/claimRef/uid","value":"claim"},{"op":"replace","path":"/spec/persistentVolumeReclaimPolicy","value":"Retain"}]'
```
<!-- status 2 -->

A typo stops the check.

<!-- script -->
```sh
./claimloss --inventory monitoring.json ns/missing
```
<!-- output -->
```text
Unknown. Target "ns/missing" missing.
```
<!-- status 3 -->

## Install

Keep the extracted directory together. Run `export PATH="$PWD:$PATH"`
inside it. The link `kubectl-claimloss` calls the same program.
The archive includes the compiled engine. Rattle is a language with checked
proofs. [Building](CONTRIBUTING.md) uses Rattle at
`3237c1496bb7566637d2bacf51c67d8c984d4e56`.

## Before deleting

Check the first line against the intended cluster. Live mode uses your
current kubectl context. Trust its configuration and credential helpers.
The preview sends GET requests. It prints advice without executing it.
A Retain patch changes the cluster if you run it yourself.

* `kubectl claimloss -n x configmap/a` includes claims losing their last owner.
* `kubectl claimloss -n x cm/a cm/b` removes both in one calculation.
* `kubectl claimloss -n x cm -l app=x` asks the server for matching names.
* `kubectl claimloss -f manifest.yaml` removes the listed objects in the preview.
* `claimloss --inventory private.json --prune old new` checks rendered folders.

For pipelines, set KUBECONFIG explicitly. In a new private folder run
`umask 077`, then `inventory > private.json` and
`claimloss --inventory private.json ns/monitoring`. Check both exits.
Remove the private export afterwards. Names and storage handles are sensitive.
Live mode keeps its inventory in anonymous memory.

| Exit | Preview |
| --- | --- |
| 0 | No claim or snapshot goes under this rule |
| 1 | Loss without a confirmed Delete PV |
| 2 | A bound claim goes and its PV requests disk deletion |
| 3 | Unknown. Read any losses shown |
| 64 | Usage error |

Stop on any nonzero exit. Keep stderr. Help and version exit zero.

## Cluster reads

GET `/apis`, `/api/v1` and `/apis/GROUP/VERSION` twice for discovery.
List each top-level listable resource once per group and resource, in pages
of 500. Skip ComponentStatus and duplicate Events. Request metadata for
Secrets and most kinds. Read full Pods, PVCs, PVs, StatefulSets, CRDs,
VolumeSnapshots and VolumeSnapshotContents. Discard Secret bodies,
annotations and container settings.

For one namespaced target scope, GET its Namespace by name, list locally
and check PVs and snapshot contents globally. A selector adds a filtered
list. Namespace deletion needs global coverage. A denied global list
can trigger a local retry for known losses.

## Guarantees

In a build with proofs the core finds the least set closed under direct
removal, namespace membership, CRD removal and loss of all owners.
An untriggered cycle stays. Read the [rule](specs/Lib.antt).
An incorrect UID join before that calculation can still mislead.

## Limits

Use background deletion. Lists can race. CRD cleanup can delay loss. A policy records intent.
Finalizers, provisioning and operators can change the outcome. A Pod
reference says nothing about actual I/O. Check a restore before acting.
Large inventories can exhaust memory. Unproved builds lack proof checks.

Five loopback runs of `kubectl claimloss ns/bulk` with 5,000 objects
(4,771 added ConfigMaps) on Kubernetes 1.38.0 and AMD EPYC 9575F took
0.268 to 0.299 seconds. See [bench.py](tests/lab/bench.py).
Remote lists add network delay.

## Compared to

[topo-impact](https://github.com/spro1/kubectl-topo-impact) traces broader
outages. [kubectl-tree](https://github.com/ahmetb/kubectl-tree) draws
ownership. [Velero](https://velero.io/docs/main/) backs up and restores.
Use claimloss for the joint deletion question.

## Documentation

* [Guarantees](docs/guarantees.md) covers scope, evidence and failure modes.
* [Pruning](docs/prune.md) covers Flux, Argo CD and CI.
* [Controller checks](tests/lab/README.md) reproduces the lab.

## License

[MIT](LICENSE). See [third-party sources](SOURCES.md).
