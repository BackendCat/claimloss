# Contributing

For a change to a promise, describe the previous behavior, the new
behavior and a case that distinguishes them. Keep the [guarantees](docs/guarantees.md),
tests and changelog together. Use synthetic objects. Do not attach live
inventories, configurations or credentials to a report.

## Build and check

Use x86_64 Linux, Python 3.10+ with PyYAML 6, Bash, GNU tools and Bazelisk as bazel.
Install [Rattle](https://github.com/BackendCat/rattle-prebuilt#on-your-computer)
at 3237c1496bb7566637d2bacf51c67d8c984d4e56 in .cache/upstream with
its compiler at rattle/build/rattle. The readers are included here.
Use a clean checkout for packaging.

```sh
bazel build //...
bazel test //:laws //third_party/coilson:coilson_test
tools/release.sh 0.3.2 bazel-bin/cli/claimloss
python3 tests/package.py
tar -xf .scratch/release/claimloss-0.3.2-linux-x86_64.tar.gz -C .scratch
program=$PWD/.scratch/claimloss-0.3.2-linux-x86_64/claimloss
python3 tests/check.py "$program" -v
python3 tests/helm.py "$program" -v
python3 tests/live.py "$program" -v
python3 tests/history.py "$program" 265
```

The target //cli:claimloss supplies claimloss-core. Keep it beside the
launcher, helm_preview.py and inventory. Its internal arguments can change. See the
[disposable lab](tests/lab/README.md) for live checks. Never run those
scripts against an existing cluster.

## Planted faults

For each number 1 through 35 unpack a fresh `git archive HEAD` into an
empty directory. Run `python3 tests/plant.py DIRECTORY NUMBER` from the
checkout. Link the same .cache/upstream into each directory. In that copy
build //:claims for faults 1 through 6 and 13. Require a failed proof in step,
lost, affected, recorded or verdict. A tool error proves nothing.

Faults 31 through 35 change the Helm reader. Place the unchanged proved
`claimloss-core` beside the mutated launcher and reader. Run
`python3 tests/helm.py "$PWD/claimloss"` inside that copy. Require a test
failure for each change to the keep rules, hooks, binding or status.

For the others build //cli:claimloss and copy its binary to
claimloss-core beside the mutated launcher. Run
`python3 tests/check.py "$PWD/claimloss"` and tests/live.py in the same
way inside the copy. Require a failing test of the changed behavior. Use the mock API only for
mutations. Discard the copy.

## Release

The proved workflow tests the packaged program. The release workflow
attests archives and creates a draft only for a matching version tag.
The manual archive has the plugin link. Krew rejects tar symlinks, so
the generated claimloss.yaml names the separate -krew.tar.gz built
without it. In an empty KREW_ROOT test the manifest with
`kubectl krew install --no-update-index --manifest=claimloss.yaml --archive=claimloss-0.3.2-linux-x86_64-krew.tar.gz`.
Review the URL and checksum before any index submission.
