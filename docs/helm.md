# Before Helm removes storage

A claim can disappear while its disk stays. A claim that Helm skips can
still go with its owner. Check both lines before acting. This preview uses
**Helm 3.19.2 with background deletion**. It reads files locally. It runs
neither Helm nor kubectl. Other Helm versions can make different choices.

## Try it offline

Use the [source build](../CONTRIBUTING.md#build-and-check) with its proved
Linux engine. The published 0.3.2 launcher predates these options. Put
`claimloss-core` from the build beside `claimloss` in the checkout.
Only the Helm options require PyYAML 6. Check with `python3 -I -c 'import yaml'`.
A virtual environment on PATH works. User-site packages are invisible in
isolated mode.

This example assumes the actual uninstall will disable hooks. Run it from
the checkout. Expect exit 2.

```sh
./claimloss --inventory examples/monitoring.json -n monitoring --helm-uninstall examples/metrics.yaml --no-hooks
```

```text
Helm 3.19.2 background deletion. Disk outcomes assume the driver follows policy.
Inventory of 2026-12-01T09:30:00Z. Context example  Server https://192.0.2.1:6443
PersistentVolumeClaim/monitoring/metrics (uninstall target).
PVC monitoring/metrics goes (uninstall target). Bound to PV metrics-data.
PV metrics-data goes, disk deletion requested. Reclaim policy Delete for monitoring/metrics.
```

## Check an uninstall

Start with a fresh, global [inventory](guarantees.md#saved-inventories)
from the same cluster. Use this version of the exporter. Get the
[installed manifest](https://helm.sh/docs/helm/helm_get_manifest/) and
[hooks](https://helm.sh/docs/helm/helm_get_hooks/) for the **same revision**.
The manifest can contain Secret values. Use a private, empty directory.
For example, on the collection machine with the intended cluster selected,
replace 7 with the deployed revision.

```sh
umask 077
helm get manifest db -n shop --revision 7 > installed.yaml &&
  helm get hooks db -n shop --revision 7 > hooks.yaml
```

Stop if either command failed. A successful hook export can be empty.
A failed command can also leave an empty file. The reader cannot tell
these apart. Run the preview wherever the three saved files are available.

```sh
claimloss --inventory live.json --max-age 300 -n shop --helm-uninstall installed.yaml --hooks hooks.yaml
```

`-n` gives the release namespace for objects with no explicit namespace.
Discovery identifies cluster objects. The files cannot establish which
release, revision or cluster they came from. Check those before the preview
and again before removal. The age limit applies only to the inventory.

## Check an upgrade

Use the installed manifest and the full proposed render with the same
values, capabilities, namespace and post-renderer as the actual upgrade.
For a chart with no server lookups, [helm template](https://helm.sh/docs/helm/helm_template/)
with `--is-upgrade` can help. Verify the render against what Helm will apply.
[helm-diff](https://github.com/databus23/helm-diff) shows changes within
objects. This preview follows objects that drop out.

```sh
claimloss --inventory live.json --max-age 300 -n shop --helm-upgrade installed.yaml proposed.yaml --hooks proposed.yaml
```

Passing the same proposed path twice says that it includes all the new
hooks. For separate exports use `--hooks proposed-hooks.yaml` with only
the proposed hooks. Old hooks do not describe the upgrade. In either mode
use `--no-hooks` only if the real operation disables hooks. Omitting both
options gives exit 3.

## Read the answer

Every live PVC and PV gets a line, including those outside the release.
A template name is evidence of a possible origin. It never creates a
deletion target by itself.

- **Direct deletion.** On [uninstall](https://helm.sh/docs/helm/helm_uninstall/),
  Helm reads [keep](https://helm.sh/docs/howto/charts_tips_and_tricks/#tell-helm-not-to-uninstall-a-resource)
  from the [stored object](https://github.com/helm/helm/blob/v3.19.2/pkg/action/resource_policy.go)
  after trimming and lowercasing. For an [upgrade drop](https://github.com/helm/helm/blob/v3.19.2/pkg/kube/client.go)
  it checks the live annotation for exactly `helm.sh/resource-policy: keep`.
  Older inventories lack this evidence. Re-export them. Helm
  [matches](https://github.com/helm/helm/blob/v3.19.2/pkg/kube/resource.go)
  group, kind, namespace and name across API versions.
- **Owners.** Helm can skip a kept claim and Kubernetes can still collect
  it with its namespace or its last [owner](https://kubernetes.io/docs/concepts/overview/working-with-objects/owners-dependents/).
  The [background deletion](https://kubernetes.io/docs/concepts/architecture/garbage-collection/#background-cascading-deletion)
  check follows live UIDs. A replacement with the same name has a different UID.
- **StatefulSets.** A claim created from `volumeClaimTemplates` usually
  has no separate release entry. The [retention policy](https://kubernetes.io/docs/concepts/workloads/controllers/statefulset/#persistentvolumeclaim-retention)
  defaults to `Retain`. With `whenDeleted: Delete` the controller adds the
  set as owner. `whenScaled` concerns replicas removed on scale-down and
  can add the Pod as owner. A mismatch during deletion or a possible
  scale-down under `Delete` calls for another check after reconciliation.
- **Disks.** Both objects must be Bound and agree on volume name, claim
  name, namespace and claim UID. After a claim goes, the PV's
  [reclaim policy](https://kubernetes.io/docs/concepts/storage/persistent-volumes/#reclaiming)
  governs the disk. `Retain` leaves a Released volume for manual recovery.
  `Delete` requests removal. `Recycle` may scrub data. Direct PV removal,
  a changing policy, an unverified binding or a shared CSI disk can make
  the disk outcome unknown. Protection finalizers can delay removal.
- **Hooks.** [Hook resources](https://helm.sh/docs/topics/charts_hooks/)
  have separate cleanup rules. A pre- or post-delete hook on uninstall,
  or a pre- or post-upgrade hook on upgrade, gives 3. Its deletion policy
  concerns the hook object. Code inside a Job can still delete other data.
  Listed losses describe ordinary deletion assuming hooks do not interfere.

Stop on any nonzero [exit](../README.md#use). Read stderr too. Exit 3 can
include known losses. Missing input, duplicate YAML fields, unsupported
documents or incomplete discovery can prevent a full report. Supply one
object per YAML document. Keep files and output private.

The [proof boundary](guarantees.md) ends at the graph. The preview assumes
a successful ordinary operation. It cannot predict forced replacement,
rollback, general in-place updates, operator actions, race conditions or
a driver's success. Back up data and test a restore first.
