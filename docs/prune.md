# Check a rendered change

Use a trusted job with the extracted release on PATH. Render the deployed
revision into `rendered/before` and the proposed revision into
`rendered/after`. Include the same overlays, substitutions, namespaces and
chart values as the controller. Use a fresh private inventory of that
cluster. Set INVENTORY to its absolute path. Keep cluster credentials,
inventories and output away from untrusted pull request code and public logs.

## GitHub Actions

Add this step after rendering in a protected job.

```yaml
- name: Check storage before pruning
  shell: bash
  run: claimloss --inventory "$INVENTORY" --prune rendered/before rendered/after
```

## GitLab CI

In a protected job with the same inputs, append this entry to `script`.

```yaml
script:
  - claimloss --inventory "$INVENTORY" --prune rendered/before rendered/after
```

## Read both streams

The command subtracts identities by API group, kind, namespace and name.
It resolves each removed identity to a live UID, prints candidates on
stderr and previews them together. Any nonzero exit stops the job.
An empty after directory proposes removing everything in before.
An empty before directory, missing live target, duplicate identity,
symlink or unsupported file gives 3. Use explicit namespaces, one object
per JSON file or YAML documents separated by `---`. Use .json, .yaml or
.yml. The YAML reader rejects anchors, aliases and tags.

[Flux](https://fluxcd.io/flux/components/kustomize/kustomizations/#prune)
tracks its inventory and can skip an object labelled or annotated
`kustomize.toolkit.fluxcd.io/prune: disabled`.
[Argo CD](https://argo-cd.readthedocs.io/en/stable/user-guide/sync-options/)
can skip a resource with `argocd.argoproj.io/sync-options: Prune=false`
or await approval for `Prune=confirm`. Check application settings too.
Argo CD defaults to foreground pruning. This preview uses background
deletion and ignores those protections. It warns on stderr.
Compare its roots with the controller's actual plan. Protection against
direct pruning cannot keep a claim alive inside a deleted namespace.

[render.sh](../tests/lab/render.sh) runs both shell calls with folders
from kubectl kustomize. Removing protected ConfigMap a still reports
demo/solo. Keeping ConfigMap b spares demo/shared. Identical folders
give zero. These tests cover the commands. Hosted runners and GitOps
reconciliation need their own checks.
