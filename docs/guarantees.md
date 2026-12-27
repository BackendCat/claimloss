# What an answer means

## The rule

A claim is a PersistentVolumeClaim (PVC), a volume is a PersistentVolume (PV). All targets go together. Then these go too, until nothing changes: objects in a namespace that goes, instances of a custom resource definition that goes, and objects whose owners all go. This is background deletion on a graph that stands still. Files in `hostPath` volumes stay on their node and are not mentioned.

| Promise | Held by | Where |
|---|---|---|
| The rule finds the least set that is closed under these steps, also with owners in a circle | proof | [exact](../proofs/Exact.antt), [closure](../src/lib.rt) |
| Of the claims it is given, it names exactly those in that set | proof | `claims_exact`, `affected` |
| Exit 0 needs at least one check, no failed check, no claim that goes and no severity | proof | `accepted`, `clear_evidence`, `no_loss` |
| Each required list needs a revision, closed pages, matching count and nonempty UIDs | proof | `discovery_size`, `every_kind`, `each_uid` |
| An object that stays even if all hidden owners go also stays in the full graph. The proof takes the match between the two graphs for granted | proof | [scoped_clear](../proofs/Scope.antt) |
| The exporter records whether the live Helm policy equals `keep` and selects only names from claim templates | tests | test_helm_projection in [check.py](../tests/check.py) |
| Helm previews require saved files. Stored keep governs uninstall and live keep governs upgrade drops. Hooks and incomplete evidence can force exit 3 | tests | [selection and installed command](../tests/helm.py) |
| Good inventories get both kinds of answer. A wrong name or a cut list never gives 0 | tests | [test_roots, test_incomplete, test_pagination](../tests/check.py) |
| With `--max-age`, only a valid UTC collection start within the requested interval can give 0 | tests | [test_age_boundary, test_age_requires_export_time, test_age_and_losses](../tests/check.py) |
| In both `--prune` folders, only an explicit `-n` supplies a missing namespace for a namespaced kind. Cluster objects stay unqualified | tests | test_prune_namespace in [offline](../tests/check.py) and [live](../tests/live.py) checks |
| kubectl resolves live targets. `--prune` compares folders locally | tests | [live](../tests/live.py) |
| It only reads: HTTP GET, seen in the audit log of the server | tests | test_get_only, [methods](../tests/lab/methods.py) |
| Names `emptyDir` losses for ten Pods and counts the rest. Alone these give 4 | tests | test_scratch, test_pods, test_memory_empty_dir |
| An unknown group beside a kept claim can give 3 | tests | test_operator |
| The patch checks the PV UID and its recorded claim UID. Policies can change | tests | test_advice, [recover](../tests/lab/recover.py) |
| A role that can't list claims, Pods, snapshots or an owner that matters gets 3 | tests | test_scoped, test_scoped_storage_lists, [access](../tests/lab/access.py) |
| Truncation gives 3. Valid edits can pass | tests | [history](../tests/history.py), [damage](../tests/lab/damage.py) |
| A terminating claim or volume gets a note on what holds it and what the policy does next | tests, and one trial on Kubernetes 1.35 | test_terminating_claim, test_terminating_volume, [what we saw](terminating.md) |
| Shell traps can continue after Ctrl-C. Chain deletion with `&&` | tests | test_interrupt_ends_the_script |
| Live Linux inventories stay in memory. kubectl can cache files | tests | [interrupt](../tests/lab/interrupt.py) |

No proof covers the way from the cluster to the rule or from the rule to the screen. A wrong join of UIDs there would mislead, and only tests look for it.

In [cluster trials](../tests/lab/README.md), all 300 random cases matched Kubernetes 1.38 deletions. These trials concern the deletion rule.

## Helm files

The [Helm preview](helm.md) passes selected live UIDs to the same engine.
An empty selection still runs the inventory checks. The report checks the
claim count and status before matching losses to names. An unknown result
can still list losses. The two readers see the same inventory bytes.

[Tests](../tests/helm.py) cover the YAML reader, release comparison,
selection of UIDs, hook warnings, template names, two-way bindings and
printed outcomes. A wrong selection can give the graph the wrong roots.
No proof establishes that the manifest matches the deployed revision,
the inventory is current or a disk still holds readable bytes.

## Saved inventories

A disk added after export can go with a namespace that was empty in the file.
For example, to stop if collection began more than five minutes ago, run

```sh
./claimloss --inventory cluster.json --max-age 300 namespace monitoring
```

Older files give 3. A failed stderr write can interrupt this warning.

```text
Unknown. Inventory too old. Export again to a new file.
```

Stop even if you see no losses. Choose a new filename in a private directory.
Replace FILE with the intended kubeconfig path. This leaves cluster.json alone
and refuses to overwrite an existing regular file.

```sh
(umask 077 && set -o noclobber && KUBECONFIG=FILE ./inventory > cluster-new.json) &&
  ./claimloss --inventory cluster-new.json --max-age 300 namespace monitoring
```

The exporter sets `taken` before collecting the lists. The launcher reads its UTC
clock once before opening the inventory, dropping fractions of a second.
The core requires `now - SECONDS <= taken <= now` with both ends included.
Zero requires the same second. Use the exporter's exact UTC form
`YYYY-MM-DDTHH:MM:SSZ` with a real calendar date and seconds 00 to 59.
Missing, invalid, future or stale times give 3. Known losses still appear,
even when they would otherwise give 1, 2 or 4. Duplicate JSON fields prevent
a preview altogether and give 3.

Use one limit of 1 to 20 ASCII digits from 0 through 18446744073709551615.
An invalid or repeated limit or a limit without `--inventory` gives 64.
The same check applies to `--prune` and `-f`. Omit it for historical replay.

Check the file's origin, cluster identity, context, server and both clocks.
The date can be wrong or edited. Collection time counts against the limit.
Objects can change during collection, during the preview and before deletion.
A recent date cannot establish that the lists are complete or still match the cluster.

## When it says 3

- **A list is missing.** With targets in one namespace, only lists that matter there count. A namespace as target needs the lists of the whole cluster, because a namespace can own objects elsewhere. Losses in the namespace are still shown.
- **An owner is missing or going.** The rule runs twice, once with all such owners kept and once with all of them gone. If a claim, a snapshot or a Pod with files differs, the answer is 3. If all lists are there and the owners of a claim are gone already, it goes with or without you. Then you get a note and no 3.
- **A resource in an unrecognised dotted group goes** beside a kept claim. The snapshot group has separate rules.
- **Claim or snapshot loss depends on removing a custom resource definition.** Cleanup can take minutes.
- **A volume, a node, or an object with a finalizer that isn't standard goes,** or a target is already terminating.
- **An API group doesn't answer.** `kubectl get apiservice` shows which. The metrics groups are left out: their objects have no UID, so nothing can own them.

## What we rely on

- The Rattle compiler, the AnTT checker and the operating system. Only a build that checks the proofs carries them.
- kubectl, its configuration and the API server. A kind that discovery leaves out can hide a loss.
- Check the export time. The server or context can be blank. Keep names, UIDs and storage handles private.
- Enough memory for the lists.

## What we don't promise

- One moment for all lists. A claim can bind and an owner can change while they are read.
- Foreground deletion, orphaning and scaling. These differ from the rule.
- That a disk is really deleted or kept. A policy is an intent. Another volume can share the disk, and with some drivers a snapshot goes with its source. Try a restore before you delete.

## To use a kept disk again

After the claim is gone, the volume is `Released`. Create a claim of the same size and class with `volumeName` set to the volume. Then an administrator sets `claimRef` of the volume to the name, namespace and UID of the new claim. Both become `Bound`. [recover.py](../tests/lab/recover.py) does this on a test cluster. It checks the binding, not the content.
