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
    """The lines under Install, with the files of this folder, give the answer that Example shows."""
    page = Path("README.md").read_text()
    assert page.isascii() and len(page.split()) <= 900
    answer, = re.findall(r"<!-- output of the next script -->\s*```text\n(.*?)\n```", page, re.S)
    script, status = re.findall(r"<!-- script -->\s*```sh\n(.*?)\n```\s*<!-- status (\d+) -->", page, re.S)[0]
    download, script = script.split(" &&\n", 1)
    source = "https://github.com/BackendCat/claimloss/releases/download/v" + version + "/" + name + ".tar.gz"
    assert download == 'curl -fLO "' + source + '{,.sha256}"'
    with tempfile.TemporaryDirectory() as folder:
        run = subprocess.run(["bash", "-c", 'cp "$0"/*' + name + ".tar.gz* . &&\n" + script, str(assets)],
                             cwd=folder, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=10)
    lines = run.stdout.splitlines()
    assert lines.pop(0) == name + ".tar.gz: OK" and run.returncode == int(status), run
    expected = [line for line in answer.splitlines() if not line.startswith("$ ")]
    assert len(lines) == len(expected), run
    for line, shown in zip(lines, expected):
        assert line == shown or shown.endswith("...") and line.startswith(shown[:-3]), (line, shown)
    print("The README example matched")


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
