# Changes

## 0.1.0

First release for Linux x86_64.

* Preview background deletion with kubectl or a saved inventory.
* Accept names, a namespaced selector, a manifest or two rendered folders.
* Report affected claims, disk policies, Pod references and snapshots.
* Distinguish a missing owner that could affect storage from an unrelated
  denied list. Report incomplete evidence separately from a clear result.
* Check the closure and the scoped bound in AnTT. Exercise Kubernetes
  controllers in a disposable lab.
