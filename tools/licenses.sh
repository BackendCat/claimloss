#!/bin/bash
# Rattle includes third party code. Keep its notices together, including
# those for libraries which a particular optimization may leave out.
set -euo pipefail
cd "$(dirname "$0")/.."
upstream=.cache/upstream
echo "claimloss uses the MIT license in LICENSE."
echo "The following licenses and notices cover the readers and Rattle."

declare -A printed
include_notice() {
  local hash
  hash=$(sha256sum < "$2")
  printf '\n%s\n%s\n\n' "$(printf '=%.0s' {1..72})" "$1"
  if [[ -n ${printed[$hash]:-} ]]; then
    echo "The same text as for ${printed[$hash]}."
  else
    printed[$hash]=$1
    cat "$2"
  fi
}
for file in {strict,grammar,document}/LICENSE third_party/coilson/{LICENSE,NOTICE}; do
  include_notice "$file" "$file"
done
for file in LICENSE NOTICE rattle/NOTICE; do
  include_notice "https://github.com/anthropics/rattle $file" "$upstream/$file"
done
find "$upstream/rattle/library" "$upstream/rattle/third_party" -type f ! -name '*.rt' \
  \( -iname '*license' -o -iname 'license*' -o -iname 'copying*' -o -iname 'copyright*' -o -iname 'notice*' \) \
  -print0 | LC_ALL=C sort -z | while IFS= read -r -d '' file; do
    include_notice "${file#"$upstream/"}" "$file"
  done
