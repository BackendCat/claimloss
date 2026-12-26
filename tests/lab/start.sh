#!/bin/bash
# In an empty disposable lab with the binaries and three CRDs in this directory.
set -eu
umask 077
test ! -e local.key && test ! -e lab.conf && test ! -e lab.db || exit 1
mkdir home
export HOME=$PWD/home KUBECONFIG=$PWD/lab.conf
export GOMEMLIMIT=540MiB GOMAXPROCS=2
openssl req -x509 -nodes -newkey rsa:2048 -keyout local.key -out local.crt -days 1 \
  -subj '/CN=lab/O=system:masters' -addext 'subjectAltName=IP:127.0.0.1' 2>init.log
./kubectl config set-cluster lab --server=https://127.0.0.1:26443 --certificate-authority="$PWD/local.crt"
./kubectl config set-credentials lab --client-certificate="$PWD/local.crt" --client-key="$PWD/local.key"
./kubectl config set-context lab --cluster=lab --user=lab
./kubectl config use-context lab

start() {
  local name=$1
  shift
  nohup timeout 30800 "./$name" "$@" </dev/null >"$name.log" 2>&1 &
  echo $! > "$name.pid"
}

start etcd --name lab --data-dir=lab.db --listen-client-urls=http://127.0.0.1:26379 \
  --advertise-client-urls=http://127.0.0.1:26379 --listen-peer-urls=http://127.0.0.1:26380 \
  --initial-advertise-peer-urls=http://127.0.0.1:26380 --initial-cluster=lab=http://127.0.0.1:26380
sleep 1
kill -0 "$(<etcd.pid)"
cat > audit.yaml <<'YAML'
apiVersion: audit.k8s.io/v1
kind: Policy
omitStages: [RequestReceived]
rules:
- level: Metadata
  users: [lab]
YAML
start kube-apiserver --audit-policy-file=audit.yaml --audit-log-path=audit.log \
  --etcd-servers=http://127.0.0.1:26379 --secure-port=26443 \
  --bind-address=127.0.0.1 --advertise-address=127.0.0.1 --endpoint-reconciler-type=none --tls-cert-file=local.crt \
  --tls-private-key-file=local.key --client-ca-file=local.crt --service-account-key-file=local.crt \
  --service-account-signing-key-file=local.key --service-account-issuer=https://kubernetes.default.svc \
  --authorization-mode=RBAC --anonymous-auth=false --service-cluster-ip-range=10.234.0.0/16
for i in {1..16}; do
  if ./kubectl get --raw=/readyz 2>/dev/null; then break; fi
  sleep 1
done
./kubectl get --raw=/readyz
start kube-controller-manager --kubeconfig="$KUBECONFIG" --authentication-kubeconfig="$KUBECONFIG" \
  --authorization-kubeconfig="$KUBECONFIG" --bind-address=127.0.0.1 --secure-port=26444 \
  --leader-elect=false --enable-hostpath-provisioner=true --root-ca-file=local.crt \
  --service-account-private-key-file=local.key --kube-api-qps=200 --kube-api-burst=400 \
  --controllers=clusterrole-aggregation,garbagecollector,namespace,persistentvolume-binder,pvc-protection,pv-protection,statefulset,ephemeral-volume,serviceaccount
if [[ ${1:-} == --no-snapshots ]]; then exit 0; fi
./kubectl create -f volumesnapshotclasses.yaml -f volumesnapshotcontents.yaml -f volumesnapshots.yaml
./kubectl wait --for=condition=Established crd --all
start snapshot-controller --kubeconfig="$KUBECONFIG" --leader-election=false
