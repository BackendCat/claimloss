#!/bin/bash
# Pass the binary from the proved build. The launcher and engine ship together.
set -euo pipefail
cd "$(dirname "$0")/.."
version=$1
program=$2
test -z "$(git status --porcelain)" || { echo "Commit changes first." >&2; exit 1; }
test "$(./claimloss --version)" = "claimloss $version"
grep -Fq "version = \"$version\"" MODULE.bazel
[[ $(file -bL "$program") == *static* ]]
umask 022
name=claimloss-$version-linux-x86_64
out=.scratch/release
mkdir -p "$out"
stage=$(mktemp -d .scratch/package.XXXXXXXX)
mkdir "$stage/$name"
install -m755 "$program" "$stage/$name/claimloss-core"
install -m755 claimloss inventory "$stage/$name/"
install -m644 helm_preview.py "$stage/$name/"
ln -s claimloss "$stage/$name/kubectl-claimloss"
install -m644 LICENSE SOURCES.md CHANGELOG.md examples/monitoring.json "$stage/$name/"
# Point source links outside this binary distribution at the same release.
sed -E "s@\]\(((CONTRIBUTING|docs/[^)]+|specs/[^)]+|tests/[^)]+)[^)]*)\)@](https://github.com/BackendCat/claimloss/blob/v$version/\1)@g" \
  README.md > "$stage/$name/README.md"
tools/licenses.sh > "$stage/$name/LICENSES-OF-OTHERS.txt"
# Krew creates the link at install time and refuses tar symlinks.
committed=$(git log -1 --format=%ct)
package() {
  local file=$1
  shift
  tar --sort=name --owner=0 --group=0 --numeric-owner --mtime="@$committed" \
    "$@" -C "$stage" -c "$name" | gzip -n9 > "$stage/$file"
  (cd "$stage" && sha256sum "$file" > "$file.sha256")
  mv "$stage/$file" "$stage/$file.sha256" "$out/"
}
package "$name.tar.gz"
package "$name-krew.tar.gz" --exclude="$name/kubectl-claimloss"
read -r hash _ < "$out/$name-krew.tar.gz.sha256"
sed -e "s/@VERSION@/$version/g" -e "s/@NAME@/$name/g" -e "s/@SHA256@/$hash/g" \
  krew/claimloss.yaml.in > "$out/claimloss.yaml"
(cd "$out" && sha256sum -c "$name.tar.gz.sha256" "$name-krew.tar.gz.sha256")
