# claimloss

Draft. Preview a background deletion before removing objects. The executable
reads files offline. A separate Python 3.10+ collector uses kubectl for
discovery and lists. It requires an explicit KUBECONFIG. Use a trusted
configuration for the intended cluster. Protect the export. Resource names,
UIDs, owner links and CSI volume handles reveal infrastructure.

```sh
umask 077
./inventory > inventory.json
claimloss -f inventory.json namespace/demo
claimloss -f inventory.json cm/demo/a cm/demo/b
claimloss -f inventory.json pvc/demo/shared
claimloss -f inventory.json --prune rendered-old rendered-new
```

Put the binary on PATH as claimloss and link kubectl-claimloss to it.
Then `kubectl claimloss -f inventory.json namespace/demo` runs the same
program. Namespaced targets use KIND/NAMESPACE/NAME. Cluster targets use
KIND/NAME. Kinds are case insensitive. Short forms are cm, ns, pvc, pv and
crd. Use uid/UID for ambiguous names. Multiple targets go together.

| Exit | Meaning |
| --- | --- |
| 0 | Complete evidence and no claim or snapshot loss under the rule |
| 1 | Claim or snapshot goes, no verified claim PV requesting Delete |
| 2 | Affected claim on a bound PV with Delete |
| 3 | Unknown, including partial input. Read any known losses too |
| 64 | Usage or help |

Fail a pipeline on any nonzero status, including process errors. Run both
steps even on an incomplete export to see known losses. Keep both exit codes.
Use a new file for each run. Example for a pipeline with KUBECONFIG set

```sh
umask 077
folder=$(mktemp -d) || exit 3
collected=0
./inventory > "$folder/objects.json" || collected=$?
result=0
claimloss -f "$folder/objects.json" namespace/demo || result=$?
[ "$collected" = 0 ] || exit 3
exit "$result"
```

## What goes

Start with the targets. Include the members of removed namespaces, instances
of removed CRDs and objects with at least one owner and every owner removed.
Repeat until stable. A cycle with no trigger survives. Print marked claims
with Delete requests ahead of other claims. Check both binding directions
including the claim UID. Retain requires manual recovery. Delete requests
can fail. Pending claims can race provisioning. Snapshots can disappear
with the namespace. Their content has its own policy. Source names can be
reused. A clone or restore can diverge. Two PVs naming one CSI disk can
lose it together. Check a restore before acting.

This is a fixed inventory model. Use background propagation. In particular,
foreground deletion can stall and orphaning can remove links. StatefulSet
retention and generic ephemeral volumes use observed owner references.
Scale changes, newly written owners, webhooks and operator side effects
are outside the rule. Recheck the graph and target UIDs before acting.
Independent lists do not form an atomic cluster snapshot.

## Inputs

A kubectl JSON object or List gives a partial preview with status 3. For
coverage use the collector. It discovers listable resources and checks
discovery again, follows continuation tokens within each revision and
records failures. It uses PartialObjectMetadataList for Secrets and other
objects except PVs, PVCs, snapshot objects and contents, StatefulSets and
CRDs. It discards annotations, labels and Secret bodies. There is no full
object fallback for denied metadata. Kubernetes list permission on Secrets
can allow reading their values. Do not expand a user's role to obtain a
clear result. Denied lists remain visible. A list that disappears from
discovery altogether cannot be reconstructed from the file.

The claimloss/v1 ClaimInventory holds expected resource IDs, errors and
lists. Each list records apiVersion, resource, kind, namespaced, count
(decimal string), metadata.resourceVersion, metadata.continue and items.
Each projected item includes metadata.uid and explicit ownerReferences.
A failed list leaves an empty slot. Treat the collector and the inventory
as trusted inputs. A fabricated, edited or stale file can mislead.

For --prune, supply two directories of rendered resources. One document
per .yaml, .yml or .json file. Use explicit namespaces. Empty after means
all prior identities go. Empty before, duplicates, symbolic links, unknown
kinds and unsupported files cause status 3. The YAML profile rejects
anchors, aliases and tags. The difference uses group, kind, namespace and
name. Removed identities must resolve in the inventory. Prune candidates
go to stderr. This models removing the difference. It does not implement
Flux or Argo CD tracking, hooks, options or rendering.

## Checks

The Rattle target is //cli:claimloss on x86_64 Linux. Run //:laws and
//third_party/coilson:coilson_test through the Rattle build. Then run
`python3 tests/check.py /path/to/claimloss -v`. See [lab](tests/lab/README.md)
and [sources](SOURCES.md).

The total library proves closure, claim selection and evidence requirements
on normalized indexed rows and list records. See proofs/Exact.antt. The
projection, identity joins, folder difference, rendering and actual
controller or storage behavior lack this functional proof.
