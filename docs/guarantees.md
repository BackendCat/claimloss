# What a preview means

## Find losses

A claim is a PersistentVolumeClaim (PVC). A volume is a PersistentVolume
(PV). All targets go together. Start with those targets. Mark objects
inside marked namespaces, instances of marked custom resource definitions
and objects with one or more owners that are all marked. Repeat until
nothing changes. This models background deletion on a fixed graph.

| Promise | Held by | Where |
| --- | --- | --- |
| The marked rows form the least set closed under these rules, including in cycles. | proof | [fixed and exact](../proofs/Exact.antt), [closure](../src/lib.rt) |
| Among supplied claim indices the core selects precisely the marked ones. | proof | claims_exact, affected |
| A zero verdict requires zero severity, no selected claim and nonempty successful checks. | proof | accepted, clear_evidence, no_loss |
| Each expected slot has a revision, finished page, matching count and positive item and owner UID lengths. | proof for a zero verdict | discovery_size, every_kind, each_uid |
| Given the row correspondence below, a row clear even with hidden owners forced cannot go in the full graph. | proof | [scoped_clear](../proofs/Scope.antt) |
| Valid inventories return both clear and loss answers. Unknown targets and partial pages stop a clear result. | tests | [test_roots, test_incomplete, test_pagination](../tests/check.py), [compare](../tests/lab/judge.py) |
| Live preview prints context and server and uses GET for discovery and object reads. | tests | access.check, methods.check in [the lab](../tests/lab/README.md), test_get_only |
| The preview reports Delete before Retain, checks claim identity and shows Pod references and snapshot policy. | tests | test_roots, test_storage, test_advice, test_pods |

A proof about the result of a call cannot by itself show that a good
input gets a result. The launcher, collection, normalization, rendering
and process exit are tested separately. No proof covers that whole path.

## Together

| Promise | Held by | Where |
| --- | --- | --- |
| A denied list cannot hide the last owner of a visible claim and yield a clear preview in the tested graphs. | tests | test_scoped, test_scoped_storage_lists, access.run, [history](../tests/history.py) |
| A conflicting explicit namespace, repeated identity or missing removal target stops the preview. | tests | test_namespace, test_manifest, test_prune |
| A Retain patch tests PV and claim UIDs. It fails after rebinding to another claim. | tests | test_advice, [recover](../tests/lab/recover.py) |
| A cut export fails. A later complete copy works. | tests | history, [damage](../tests/lab/damage.py) |
| Interrupting the launcher leaves no live inventory file. Its helper cleans up the socket when the pipe closes. | tests | [interrupt](../tests/lab/interrupt.py) |
| The two archive variants carry identical engines and launchers. The manual one adds the kubectl link. | tests | [contents](../tests/package.py) |

A claim or snapshot that goes only through CRD instance cleanup is
still shown. The program also returns 3. On Kubernetes 1.38.0 a test
claim disappeared promptly in one trial and stayed past two minutes in
another. See test_definition and controllers.definition.

## Which gaps matter

With namespaced roots in one namespace, valid
[owner links](https://kubernetes.io/docs/concepts/overview/working-with-objects/owners-dependents/)
cannot carry their deletion into another namespace or up to cluster
objects. The collector skips Nodes and other namespaces' Secrets.
It needs all local PVCs and any served VolumeSnapshots. A denied PV or
content list matters for a loss that needs that binding checked.
Unseen Pod references cannot establish that a disk is idle.

For other denied lists, a hidden owner could itself be owned by the
target. Compute twice, once keeping unresolved owners and once marking
them all. Any change in claim or snapshot membership means unknown.
A surviving visible co-owner can settle the question in both runs.

The proof maps each full row to a marked row, to one with corresponding
edges and seed, or to a row whose mapped triggers stay false even at
the upper bound. This last case permits objects outside the namespace.
The proof assumes this correspondence. It cannot check Kubernetes scope
or build the mapping. A Namespace itself can own objects elsewhere.
Checking its deletion needs global evidence.

## What we rely on

* The Rattle compiler, AnTT checker, libraries and OS must implement
  the [specification](../specs/Lib.antt). The proof protects the core
  only in a build that checks it.
* Trust kubectl, its configuration, discovery and API responses. A missing
  kind throughout discovery or a forged export can give a false clear.
  A plain Kubernetes List lacks coverage and gives status 3 at best.
* Use fresh private files. The collector emits claimloss/v2 with an
  explicit namespace scope, required lists and recorded denials. Strict
  global claimloss/v1 files remain readable. Future unknown versions fail.
  The collector drops labels, annotations and Secret values. Names, UIDs,
  storage handles, logs and terminal output can still disclose information.
* The process needs enough memory for the inventory and graph. Allow for
  network and credential helper delays. Stop on timeout or process failure.

## What we do not promise

* No atomic snapshot across lists. Recheck live UIDs, policies and
  ownership just before acting. A pending claim may bind meanwhile.
* Foreground deletion, orphaning, scale changes, finalizers, admission
  and operator side effects can differ. Inspect the controller plan and
  [prune settings](prune.md). StatefulSet and ephemeral claims use
  observed owners.
* [Reclaim policy](https://kubernetes.io/docs/concepts/storage/persistent-volumes/#reclaiming)
  expresses intent. Retain leaves manual work. In the lab an admin waited
  for Released, created a compatible PVC naming the PV and changed its
  claimRef to the replacement's namespace, name and UID. Both bound.
  This checks binding only. Another PV can share the disk. A snapshot
  can go with its source. Verify an independent restore before deletion.
