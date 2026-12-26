# Changes

## 0.2.0

- When deletion has started, show storage finalizers on stderr. Check Pod use, the PV claim reference and reclaim policy, or namespace conditions. Works with saved inventories too. No changes to stdout, exit codes or inventory format.
- Compare two independent release builds in parallel with the package checks. Attest both archives and the Krew manifest.

## 0.1.0

First release, for Linux on x86-64.

- `kubectl claimloss` takes the targets of a `kubectl delete` and names the claims, disks, snapshots and `emptyDir` files that would go.
- Exit statuses tell a loss, an unknown and a clear answer apart.
- It prints a command that keeps a disk, bound to the UIDs of the volume and its claim.
- `inventory` saves the cluster for an answer without access. `--prune` compares two rendered folders.
- The rule that decides what goes is proved. The answers were compared with real deletions on test clusters.
