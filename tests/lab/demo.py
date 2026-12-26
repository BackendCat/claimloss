"""Create two bound PVCs in the disposable lab, with one or two owners."""

from controllers import BASE, MAP, PVC, SPEC, api, create, ref, wait


def demo():
    create(BASE, "Namespace", "demo")
    maps = BASE + "/demo/configmaps"
    claims = BASE + "/demo/persistentvolumeclaims"
    a = create(maps, MAP, "a")
    b = create(maps, MAP, "b")
    for policy, name, owners in [("Delete", "solo", [a]), ("Retain", "shared", [a, b])]:
        storage = "demo-" + policy.lower()
        api("POST", "/apis/storage.k8s.io/v1/storageclasses", dict(
            apiVersion="storage.k8s.io/v1", kind="StorageClass", metadata=dict(name=storage),
            provisioner="kubernetes.io/host-path", reclaimPolicy=policy))
        create(claims, PVC, name, dict(SPEC, storageClassName=storage), ownerReferences=list(map(ref, owners)))
        bound = wait(claims, name, lambda obj: obj["status"]["phase"] == "Bound")
        volume = bound["spec"]["volumeName"]
        assert api("GET", "/api/v1/persistentvolumes/" + volume)["spec"]["persistentVolumeReclaimPolicy"] == policy
        print(name, volume, policy)


if __name__ == "__main__":
    demo()
