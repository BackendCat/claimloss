"""Write exactly one mutant to a clean scratch copy. See CONTRIBUTING.md."""

from pathlib import Path
import sys

CORE = "src/lib.rt"
FAULTS = [
    (CORE, "row.0 ||", "false ||"),
    (CORE, "|| any_gone(", "|| !any_gone("),
    (CORE, "if !marked(marks, owner)", "if marked(marks, owner)"),
    (CORE, "if marked(marks, claim)", "if !marked(marks, claim)"),
    (CORE, "page.1 == 0", "page.1 != 0"),
    (CORE, "if !covered(expected, pages)", "if covered(expected, pages)"),
    ("inventory", 'self.request("GET"', 'self.request("POST"'),
    ("inventory", 'clean["annotations"] = {policy: "keep"} if annotations.get(policy) == "keep" else {}',
                  'clean["annotations"] = annotations'),
    ("cli/src/main.rt", "rows.push((true,", "rows.push((false,"),
    ("cli/src/report.rt", 'text(reference, "uid") == obj.uid &&', ""),
    ("cli/src/prune.rt", "if after.contains(&id)", "if !after.contains(&id)"),
    ("cli/src/main.rt", "const UNKNOWN: u8 = 3;", "const UNKNOWN: u8 = 0;"),
    (CORE, "if severity != 0", "if severity > 1"),
    ("claimloss", "return code if code >= 0 else 3", "return 0"),
    ("inventory", "if run.returncode:\n        raise ValueError(\"kubectl could not", "if run.returncode > 1:\n        raise ValueError(\"kubectl could not"),
    ("inventory", 'if "emptyDir" in volume:',
                  'if "emptyDir" in volume and (volume["emptyDir"] or {}).get("medium") != "Memory":'),
    ("cli/src/main.rt", 'kept.get(obj.space)', 'kept.get("")'),
    ("cli/src/main.rt", "audit.scope.is_empty() && audit.issues", "audit.issues"),
    ("cli/src/report.rt", "if !obj.terminating() {", "if obj.terminating() {"),
    ("cli/src/report.rt", 'name == "kubernetes.io/pvc-protection"', 'name == "missing"'),
    ("cli/src/report.rt", 'let claim = shown(reference, "name");', 'let claim = shown(reference, "uid");'),
    ("cli/src/report.rt", "protection(&objects[i]);", "protection(&objects[loss.index]);"),
    ("cli/src/report.rt", "status.conditions", "status.phase"),
    ("claimloss", "signal.signal(signal.SIGINT, signal.SIG_DFL)", "signal.signal(signal.SIGINT, lambda *_: sys.exit(130))"),
    ("cli/src/report.rt", 'RETAIN => "When the claim goes, this PV', 'DELETE => "When the claim goes, this PV'),
    ("claimloss", 'engine[1:1] = ["--taken-between", *window(args.max_age)]', "pass"),
    ("cli/src/input.rt", "taken < earliest", "taken <= earliest"),
    ("cli/src/input.rt", "taken > now", "false"),
    ("cli/src/main.rt", 'input::check_time(text(&raw, "taken")', 'input::check_time(now'),
    ("claimloss", "command = [*engine, args.inventory,", "Path(args.inventory).read_bytes()\n        command = [*engine, args.inventory,"),
    ("helm_preview.py", 'annotations.get(POLICY, "").strip().lower()', 'annotations.get(POLICY, "")'),
    ("helm_preview.py", 'keep = annotations.get(POLICY) == "keep"', 'keep = False'),
    ("helm_preview.py", 'if active:', 'if False:'),
    ("helm_preview.py", ' and ref.get("uid") == claim["metadata"]["uid"]', ''),
    ("helm_preview.py", 'return 3 if plan.gaps else result.returncode', 'return result.returncode'),
]

if __name__ == "__main__":
    root = Path(sys.argv[1]).resolve()
    if root == Path(__file__).resolve().parents[1] or (root / ".git").exists():
        sys.exit("Use a separate git archive, never a checkout.")
    path, old, new = FAULTS[int(sys.argv[2]) - 1]
    file = root / path
    body = file.read_text()
    assert body.count(old) == 1
    file.write_text(body.replace(old, new))
    print(path, old, "->", new)
