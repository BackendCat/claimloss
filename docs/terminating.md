# Deletion has started

If a delete hangs, ask about the same object while it still exists.

```sh
kubectl claimloss pv/data
kubectl claimloss -n shop pvc/uploads
kubectl claimloss namespace shop
```

Read stderr as well as the loss preview. A finalizer can be present
during normal cleanup. Its name alone cannot tell you why cleanup
has taken so long. Removing protection can let deletion finish.

- With `kubernetes.io/pv-protection`, inspect the recorded claimRef
  and the PV reclaim policy. A binding can delay removal. Deleting the
  claim can put a Delete disk at risk. A claimRef may be stale.
- With `kubernetes.io/pvc-protection`, check the Pods listed in the
  preview. A reference alone does not show active use.
- For other storage finalizers check the named controller and its events.
- For a namespace, read `status.conditions` on the namespace. Look for
  failed discovery and remaining resources. The inventory has metadata
  for namespaces. It cannot show the conditions or spec.finalizers.

The notes use metadata.finalizers on terminating claims and volumes in
the preview, including a terminating PV with a verified two-way binding
to an affected claim. A saved inventory describes only the time it was
taken. No new requests or writes. A preview cannot cancel deletion.
Once deletion starts the printed Retain patch may be too late.

[Kubernetes on storage protection](https://kubernetes.io/docs/concepts/storage/persistent-volumes/#storage-object-in-use-protection)
and [finalizers](https://kubernetes.io/docs/concepts/overview/working-with-objects/finalizers/).
[finalizer-doctor](https://github.com/alexremn/finalizer-doctor)
also investigates finalizers outside storage and offers cleanup.
