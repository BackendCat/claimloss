# Changes

## Unreleased

- Preview Helm 3.19.2 background deletion with `--helm-uninstall` or
  `--helm-upgrade`, a saved inventory, the release namespace and rendered
  files. These options need PyYAML 6. They report kept claims too. Include
  hooks or expect exit 3 unless the operation disables them.

- Saved inventories record the live Helm keep decision and StatefulSet
  template names, replica count and starting ordinal. Other annotations
  and template contents stay out of the file.

## 0.3.2 - 2026-12-27

- Warn when removing a Pod can let a terminating volume claim disappear.

- Include memory-backed `emptyDir` volumes in the preview. Losing only these files used to give exit 0 instead of 4. Collect a fresh inventory to include them.

## 0.3.1 - 2026-12-26

- Apply `-n` to missing namespaces in both folders of `--prune`. A manifest without a namespace used to give exit 3 even with `-n`. Without it, the error now says which field is missing.

## 0.3.0 - 2026-12-26

- `--inventory FILE --max-age SECONDS` gives exit 3 if collection began too
  long ago or the UTC start time is missing, invalid or in the future.
  Known losses remain visible. Omit the limit for historical replay.

## 0.2.2 - 2026-12-26

- Check each JSON field name once for repeats. An object with 100,000 names
  (930 KB) used to take seven seconds.
- Show how to verify the signer of the optional archives in Install.

## 0.2.1 - 2026-12-26

- Add optional unproved archives for Apple silicon, Intel Macs, ARM64 Linux
  and older x86-64 Linux processors. See [installation](docs/portable.md).
- The proved x86-64 Linux archive ships independently.

## 0.2.0

- If a claim, volume or namespace is already terminating, notes on standard error say what holds it and what goes when that ends. This works with saved inventories too. Standard output, exit codes and the inventory format stay the same.
- Large clusters: 5,000 claims take 0.3 seconds instead of 11.
- If the answer cannot be written, for example to a full disk, the exit status is 3. It was a crash before.
- Ctrl-C prints no traceback. As before, it also ends a script around the command.
- The Krew manifest is signed too.

## 0.1.0

First release, for Linux on x86-64.

- `kubectl claimloss` takes the targets of a `kubectl delete` and names the claims, disks, snapshots and `emptyDir` files that would go.
- Exit statuses tell a loss, an unknown and a clear answer apart.
- It prints a command that keeps a disk, bound to the UIDs of the volume and its claim.
- `inventory` saves the cluster for an answer without access. `--prune` compares two rendered folders.
- The rule that decides what goes is proved. The answers were compared with real deletions on test clusters.
