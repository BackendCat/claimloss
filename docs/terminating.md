# When a delete hangs

A claim or volume in `Terminating` still has its disk. Something holds it, and when that ends, the disk can go within seconds. So look before you remove a finalizer or a last Pod.

```sh
kubectl claimloss -n shop pvc/uploads
kubectl claimloss pv/data
kubectl claimloss namespace shop
```

## To keep the disk

If the policy is `Delete`, the answer about the claim prints a `kubectl patch` that sets the volume to `Retain`. It still helps as long as the claim is there. On Kubernetes 1.35 with the local-path provisioner of kind we deleted first and patched then:

| Deleted, but held | Then | Without the patch | With the patch |
|---|---|---|---|
| a claim that a Pod uses | the Pod goes | claim, volume and files gone | claim gone, volume `Released`, files kept |
| a volume with a bound claim | the claim goes | claim and volume object gone, files left behind | the same |

In the second case the volume object is gone either way. A new one for the same disk is needed. Do not count on the files there: since Kubernetes 1.33 a CSI driver may follow the policy `Delete` in this order too. That is [in the Kubernetes documentation](https://kubernetes.io/docs/concepts/storage/persistent-volumes/#persistentvolume-deletion-protection-finalizer), and we have not tried it with a cloud disk. Check the policy with `kubectl get pv` before the next step. Nothing cancels a deletion that has started.

## What the notes on standard error mean

- **`kubernetes.io/pvc-protection`** holds a claim while a Pod names it and has a node. A `Completed` Pod counts too, and one that still waits for a node does not. In our trial the disk of a finished Job was gone 6 seconds after its Pod was deleted. If the node itself is deleted, Kubernetes removes its Pods after about 40 seconds, and then the claim goes.
- **`kubernetes.io/pv-protection`** holds a volume while a claim is bound to it. The note names the recorded claim and says what the policy will do.
- **Another finalizer** belongs to a storage driver or to the snapshot controller. Look at the events and the log of that controller first. If you remove it by hand, a disk can stay behind that nobody knows of, or a snapshot can break.
- **A namespace**: `kubectl get namespace shop -o yaml` shows under `status.conditions` what is left. Often an API does not answer, or an object has a finalizer of its own.

A finalizer is normal for some seconds. The notes do not say that a controller is stuck. With `--inventory` they describe the time when the file was made. The exit status and standard output are the same as without them.

More: [storage protection](https://kubernetes.io/docs/concepts/storage/persistent-volumes/#storage-object-in-use-protection) and [finalizers](https://kubernetes.io/docs/concepts/overview/working-with-objects/finalizers/) in the Kubernetes documentation. [finalizer-doctor](https://github.com/alexremn/finalizer-doctor) also looks for stuck objects that have nothing to do with storage.
