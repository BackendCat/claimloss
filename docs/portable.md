# Install on macOS, ARM Linux or an older PC

Unproved means this build lacks Rattle's compiler proof.
The release checks sample inputs against the proved program.
A release may have only the proved archive.

| System | File |
| --- | --- |
| Linux x86-64 with AVX2 (proved) | `claimloss-0.3.1-linux-x86_64.tar.gz` |
| Apple silicon | `claimloss-0.3.1-macos-arm64-unproved.tar.gz` |
| Intel Mac | `claimloss-0.3.1-macos-x86_64-unproved.tar.gz` |
| Linux ARM64 | `claimloss-0.3.1-linux-arm64-unproved.tar.gz` |
| Linux x86-64 without AVX2 | `claimloss-0.3.1-linux-x86_64-old-unproved.tar.gz` |

## Download and check

Install Python 3.10 or later and kubectl. Check `python3 --version`.
Keep all the files together. Krew installs only the proved Linux build.

Start in an empty folder. Use [GitHub CLI](https://cli.github.com/) for
the attestation. On a Mac, `uname -m` prints `arm64` on Apple silicon
or `x86_64` on Intel or under Rosetta. On Linux set `platform` to
`linux-arm64` or `linux-x86_64-old` instead and use `sha256sum -c`.

```sh
platform=macos-$(uname -m)
name=claimloss-0.3.1-$platform-unproved
file=$name.tar.gz
url=https://github.com/BackendCat/claimloss/releases/download/v0.3.1
curl -fLO "$url/$file" &&
  curl -fLO "$url/$file.sha256" &&
  shasum -a 256 -c "$file.sha256" &&
  gh attestation verify "$file" --repo BackendCat/claimloss \
    --source-ref refs/tags/v0.3.1 \
    --signer-workflow BackendCat/claimloss/.github/workflows/unproved.yml &&
  tar -xzf "$file" &&
  cd "$name" &&
  ./claimloss --version
```

Look for `OK` and a successful verification. Stop if either check fails.
The version line ends with "Unproved means this build lacks Rattle's compiler proof."

## If macOS blocks the first command

There is no Apple Developer ID signature or notarization. If macOS
cannot verify the developer, check the file and its origin as above.
Only if you trust it, follow [Apple's instructions](https://support.apple.com/en-us/102445)
under System Settings > Privacy & Security > Open Anyway for the named
program. Retry the command. Leave Gatekeeper on. If macOS reports damage
or malware, stop.

## First example

From the extracted folder run

```sh
export PATH="$PWD:$PATH"
kubectl claimloss --inventory monitoring.json namespace monitoring
```

The plugin reads the saved sample without contacting a cluster.
You see `LOSS`, one claim and one disk set to Delete. It names
`monitoring/metrics` and prints a command to keep the disk. It runs
no delete or patch. Exit 2 is the warning.
