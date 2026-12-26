# Before a prune

Flux, Argo CD and CI jobs delete what is no longer in a folder. `--prune before after` asks what such a step takes along:

```sh
claimloss --inventory cluster.json --prune rendered/before rendered/after
```

`before` holds the manifests that are deployed, `after` those that you propose. Render both with the same overlays, values and namespaces as the controller. An object counts as removed if its group, kind, namespace and name are in `before` and not in `after`. Each one is printed to standard error. An empty `after` removes everything.

## What the folders may hold

Files that end in `.yaml`, `.yml` or `.json`. A JSON file holds one object. The YAML reader is small and strict. It refuses anchors, tags, quoted text over several lines, and a key without a value, which Helm writes often. So send Helm's output through `kubectl kustomize`:

```sh
helm template web ./chart -n shop > all.yaml
printf 'resources: [all.yaml]\n' > kustomization.yaml
kubectl kustomize . > ../rendered/after/all.yaml
```

A chart rendered with `helm template -n shop` can leave out `metadata.namespace`. If both folders use `shop` for such objects, run

```sh
claimloss --inventory cluster.json -n shop --prune rendered/before rendered/after
```

This fills in missing namespaces in both folders for namespaced kinds only. Without `-n`, a missing namespace gives exit 3 even if the inventory has a default. An explicit namespace in `before` must agree with `-n`. An object in another namespace in `after` is a different object. For several namespaces, render each one explicitly and omit `-n`.

To see what `helm uninstall web -n shop` could lose, run `helm get manifest web -n shop | claimloss -n shop -f -`. It also counts claims marked `helm.sh/resource-policy: keep`, which Helm leaves in place.

Of 13 well-known charts, 9 could be read after that and 4 not. What it can't read gives exit 3, never 0. The same reader serves `-f` together with `--inventory`. Without `--inventory`, kubectl reads the files of `-f`, and this limit is gone.

A symbolic link, another kind of file, an object twice, an empty `before` or a removed object that the cluster doesn't have gives 3 too.

## In CI

Run it in a protected job, with a fresh inventory whose path is in INVENTORY. Keep credentials and inventories away from code of pull requests and from public logs. Any exit but 0 stops the job.

```yaml
# GitHub Actions
- name: Which data would this prune delete?
  shell: bash
  run: claimloss --inventory "$INVENTORY" --prune rendered/before rendered/after
```

```yaml
# GitLab CI
script:
  - claimloss --inventory "$INVENTORY" --prune rendered/before rendered/after
```

## Where the controller differs

- Flux skips objects marked `kustomize.toolkit.fluxcd.io/prune: disabled`. See [its rules](https://fluxcd.io/flux/components/kustomize/kustomizations/#prune).
- Argo CD skips `Prune=false` and waits for approval on `Prune=confirm`. See [its options](https://argo-cd.readthedocs.io/en/stable/user-guide/sync-options/). It deletes in the foreground by default, and claimloss assumes background.

claimloss ignores these marks and says so on standard error. Compare its list with the plan of the controller. A mark on a claim doesn't save it when its namespace goes.

[render.sh](../tests/lab/render.sh) runs both commands on a test cluster. We haven't run them inside Flux, Argo CD, GitHub or GitLab.
