#!/bin/bash
# Run in the demo lab. Only the rendered manifests go into the two folders.
set -eu
umask 077
mkdir -p rendered/{before,after} base
for name in a b; do
  cat > "base/$name.yaml" <<YAML
apiVersion: v1
kind: ConfigMap
metadata:
  name: $name
  namespace: demo
  annotations:
    kustomize.toolkit.fluxcd.io/prune: disabled
    argocd.argoproj.io/sync-options: Prune=false
YAML
done
printf 'resources:\n- a.yaml\n- b.yaml\n' > base/kustomization.yaml
kubectl kustomize base > rendered/before/app.yaml
printf 'resources:\n- b.yaml\n' > base/kustomization.yaml
kubectl kustomize base > rendered/after/app.yaml
./inventory -n demo > demo.json
export INVENTORY=$PWD/demo.json
for shell in bash sh; do
  status=0
  # The runner shell expands INVENTORY.
  # shellcheck disable=SC2016
  "$shell" -ec 'claimloss --inventory "$INVENTORY" --prune rendered/before rendered/after' > preview 2> warning || status=$?
  test "$status" = 2
  grep '^Claim demo/solo ' preview
  ! grep '^Claim demo/shared ' preview || exit 1
  grep 'ignores Flux.*Argo CD' warning
  grep 'Prune candidate ConfigMap/demo/a' warning
done
status=0
kubectl claimloss -n demo -f rendered/before/app.yaml > preview || status=$?
test "$status" = 2
grep '^Claim demo/shared ' preview
claimloss --inventory "$INVENTORY" --prune rendered/before rendered/before
