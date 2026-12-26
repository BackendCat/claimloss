"""Compare the two archives. Replay the marked README calls with local assets."""

import hashlib
from pathlib import Path
import re
import subprocess
import tarfile
import tempfile

assets = Path(".scratch/release").resolve()
version = subprocess.check_output(["./claimloss", "--version"], text=True).split()[1]
name = "claimloss-" + version + "-linux-x86_64"


def contents(suffix):
    file = assets / (name + suffix + ".tar.gz")
    digest = hashlib.sha256(file.read_bytes()).hexdigest()
    assert (assets / (file.name + ".sha256")).read_text() == digest + "  " + file.name + "\n"
    if suffix:
        manifest = (assets / "claimloss.yaml").read_text()
        assert digest in manifest and "/v" + version + "/" + file.name in manifest
        assert "bin: " + name + "/claimloss" in manifest and "@" not in manifest
    result = {}
    with tarfile.open(file) as archive:
        for member in archive:
            if member.isdir():
                continue
            relative = Path(member.name).relative_to(name)
            assert len(relative.parts) == 1 and relative.name not in result
            if member.issym():
                assert not suffix and relative.name == "kubectl-claimloss"
                assert member.linkname == "claimloss"
                result[relative.name] = None
            else:
                assert member.isfile()
                result[relative.name] = (member.mode, archive.extractfile(member).read())
    return result


def readme():
    page = Path("README.md").read_text()
    assert page.isascii() and len(page.split()) <= 800
    blocks = re.findall(r"<!-- script -->\s*```sh\n(.*?)\n```\s*<!-- output -->\s*"
                        r"```text\n(.*?)\n```(?:\n<!-- status (\d+) -->)?", page, re.S)
    assert blocks and len(blocks) == page.count("<!-- script -->")
    previous = ""
    previous_dir = ""
    with tempfile.TemporaryDirectory() as folder:
        for source, output, status in blocks:
            commands = []
            for line in source.splitlines():
                if line.startswith("curl -fsSLO "):
                    url = line.split()[2]
                    prefix = "https://github.com/BackendCat/claimloss/releases/download/v" + version + "/"
                    assert url.startswith(prefix) and url[len(prefix):] in (name + ".tar.gz", name + ".tar.gz.sha256")
                    commands.append('cp "$1/' + url[len(prefix):] + '" .')
                else:
                    commands.append(line)
                if line.startswith("cd "):
                    previous_dir = line + "\n"
            run = subprocess.run(["bash", "-ec", previous + "\n".join(commands), "example", str(assets)],
                                 cwd=folder, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=10)
            assert run.returncode == int(status or 0) and run.stdout == output + "\n", run
            previous = previous_dir
    print(len(blocks), "README examples matched")


if __name__ == "__main__":
    manual = contents("")
    assert manual.pop("kubectl-claimloss") is None
    assert manual == contents("-krew")
    for file in ("claimloss", "claimloss-core", "inventory"):
        assert manual[file][0] == 0o755
    for file in ("claimloss", "inventory"):
        assert manual[file][1] == Path(file).read_bytes()
    notices = manual["LICENSES-OF-OTHERS.txt"][1]
    assert b"rattle/third_party/" in notices and b"third_party/coilson/NOTICE" in notices
    assert manual["monitoring.json"][1] == Path("examples/monitoring.json").read_bytes()
    readme()
