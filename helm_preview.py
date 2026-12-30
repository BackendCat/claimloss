"""Translate saved Helm release files to deletion roots for claimloss-core."""

from collections import defaultdict
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

POLICY = "helm.sh/resource-policy"
HOOK = "helm.sh/hook"
RECLAIM = "persistentVolumeReclaimPolicy"
CLAIM = ("", "PersistentVolumeClaim")
VOLUME = ("", "PersistentVolume")
SET = ("apps", "StatefulSet")


def unique(pairs):
    result = {}
    for key, value in pairs:
        if not isinstance(key, str) or key in result:
            raise ValueError("Duplicate or non-string field in input.")
        result[key] = value
    return result


def documents(path):
    # Helm output often contains credentials and multiline scripts. Never
    # include YAML error excerpts or arbitrary field contents in diagnostics.
    try:
        import yaml
    except ImportError:
        raise ValueError("Install PyYAML 6 for Helm previews.") from None

    class Loader(yaml.SafeLoader):
        def construct_mapping(self, node, deep=False):
            return unique(self.construct_pairs(node, deep=deep))

    try:
        stream = yaml.load_all(Path(path).read_bytes(), Loader)
        # Helm skips these too. A template can render to nothing, a comment or null.
        return [obj for obj in stream if obj is not None]
    except (yaml.YAMLError, ValueError, TypeError, OverflowError, RecursionError):
        raise ValueError("Invalid, duplicate or unsupported YAML in Helm input.") from None


def word(value):
    if not isinstance(value, str) or not re.fullmatch(r"[!-~]+", value) or "/" in value:
        raise ValueError("Invalid resource identity.")
    return value


def resource(obj):
    version = obj["apiVersion"]
    if version.startswith("/"):
        raise ValueError("Invalid API version.")
    group, _, version = version.rpartition("/")
    word(version)
    return (word(group) if group else "", word(obj["kind"]))


def label(key):
    return "/".join(part for part in key[1:] if part)


class Plan:
    def __init__(self, raw, namespace):
        if raw.get("apiVersion") != "claimloss/v2" or raw.get("namespace") != "":
            raise ValueError("Helm needs a global v2 inventory.")
        self.namespace = word(namespace)
        self.objects = {}
        self.scopes = {}
        self.roots = set()
        self.reasons = {}
        self.templates = {}
        self.gaps = []
        self.hook_notes = []
        self.changing = set()
        for page in raw["lists"]:
            kind = resource(page)
            scope = page["namespaced"]
            if type(scope) is not bool or kind in self.scopes:
                raise ValueError("Ambiguous inventory scope.")
            self.scopes[kind] = scope
            for obj in page["items"]:
                key = self.identity(obj)
                if key in self.objects:
                    raise ValueError("Duplicate live identity.")
                self.objects[key] = obj

    def identity(self, obj):
        kind = resource(obj)
        if kind not in self.scopes:
            raise ValueError("Kind missing from discovery. Check the inventory.")
        meta = obj["metadata"]
        scoped = self.scopes[kind]
        namespace = word(meta["namespace"]) if "namespace" in meta else ""
        if namespace and not scoped:
            raise ValueError("Namespace on a cluster object.")
        return (*kind, namespace or (self.namespace if scoped else ""), word(meta["name"]))

    def manifest(self, path, event, hooks_only=False):
        regular = {}
        for obj in documents(path):
            meta = obj["metadata"]
            # A blank block in a chart renders as null.
            annotations = meta.get("annotations") or {}
            if HOOK in annotations:
                events = {e.strip().lower() for e in annotations[HOOK].split(",")}
                active = {"pre-" + event, "post-" + event} & events if event else set()
                name = f"{word(obj['kind'])}/{word(meta['name'])}"
                if resource(obj) in (CLAIM, VOLUME):
                    name = label(self.identity(obj))
                    self.hook_notes.append(f"{name} is a hook, separate from ordinary release objects.")
                if active:
                    policy = annotations.get("helm.sh/hook-delete-policy", "before-hook-creation")
                    rules = [rule.strip() for rule in policy.split(",")]
                    known = {"before-hook-creation", "hook-succeeded", "hook-failed"}
                    cleanup = ", ".join(rules) if set(rules) <= known else "unknown"
                    self.gaps.append(f"{name} runs as a {', '.join(sorted(active))} hook. "
                                     f"Hook cleanup policy {cleanup}. Its effects are unknown.")
                continue
            if hooks_only:
                raise ValueError("Expected only hook resources in --hooks.")
            key = self.identity(obj)
            if key in regular:
                raise ValueError("Duplicate release identity " + label(key) + ".")
            regular[key] = obj
        return regular

    def select(self, old, new=None, hooks=None, no_hooks=False):
        event = "upgrade" if new is not None else "delete"
        active = None if no_hooks else event
        before = self.manifest(old, active if new is None else None)
        after = self.manifest(new, active) if new is not None else {}
        if not before:
            self.gaps.append("No ordinary objects in the installed manifest. Check the export.")
        if new is not None and not after:
            self.gaps.append("No ordinary objects in the upgrade. Check for an empty render.")
        if hooks is not None:
            # A complete helm template render includes its own hooks.
            if hooks != new:
                self.manifest(hooks, event, hooks_only=True)
        elif not no_hooks:
            self.gaps.append("Hook list missing. Supply --hooks FILE or confirm --no-hooks.")
        for key, proposed in after.items():
            if key[:2] != VOLUME or key not in self.objects:
                continue
            # Helm may patch a retained volume before deleting a dropped PVC.
            current = self.objects[key]["spec"].get(RECLAIM)
            original = before.get(key, {}).get("spec", {})
            target = proposed.get("spec", {})
            if (RECLAIM in original or RECLAIM in target) and target.get(RECLAIM) != current:
                self.changing.add(key)
                self.gaps.append(label(key) + " reclaim policy may change before claim deletion.")
        for key, obj in before.items():
            live = self.objects.get(key)
            if live is None:
                self.gaps.append("Missing live " + label(key) + ".")
                continue
            if key[:2] == SET:
                # Pre-existing v2 exports preserved retention but lacked
                # template names. Keep the stored name match conditional.
                self.templates[key] = obj.get("spec", {}).get("volumeClaimTemplates", [])
            if key in after:
                self.reasons[key] = "still in the upgrade"
                if key[:2] == SET:
                    self.check_scale(live, after[key], key)
                continue
            if new is None:
                annotations = obj["metadata"].get("annotations") or {}
                keep = annotations.get(POLICY, "").strip().lower() == "keep"
                if POLICY in annotations and not keep:
                    self.gaps.append("Unrecognised release policy on " + label(key) + ".")
                    continue
                reason = "stored keep" if keep else "uninstall target"
            else:
                annotations = live["metadata"].get("annotations")
                if not isinstance(annotations, dict) or not isinstance(annotations.get(POLICY, ""), str):
                    self.gaps.append("Live keep unknown for " + label(key) + ". Export again.")
                    continue
                keep = annotations.get(POLICY) == "keep"
                reason = "live keep" if keep else "dropped on upgrade"
            self.reasons[key] = reason
            if not keep:
                self.roots.add(key)

    def check_scale(self, live, new, key):
        current, proposed = live["spec"], new["spec"]
        field = "persistentVolumeClaimRetentionPolicy"
        if any(s.get(field, {}).get("whenScaled") == "Delete" for s in (current, proposed)):
            old, target = current.get("replicas"), proposed.get("replicas", 1)
            start = current.get("ordinals", {}).get("start", 0)
            if (type(old) is not int or type(target) is not int or old > target
                    or start != proposed.get("ordinals", {}).get("start", 0)):
                self.gaps.append(label(key) + " may scale down with whenScaled Delete.")


def evaluate(plan, data, engine):
    # Both readers must see the very same bytes, including duplicate keys
    # and the original pagination evidence. Do not reopen a mutable path.
    with tempfile.TemporaryFile() as snapshot, tempfile.TemporaryDirectory() as folder:
        snapshot.write(data)
        snapshot.seek(0)
        fd = snapshot.fileno()
        command = [*engine, f"/dev/fd/{fd}", ""]
        if plan.roots:
            for key in sorted(plan.roots):
                command.append("uid/" + word(plan.objects[key]["metadata"]["uid"]))
        else:
            # The normal CLI refuses an empty target list. An unchanged
            # prune still checks discovery, pagination, owners and age.
            same = Path(folder) / "same"
            same.mkdir()
            (same / "namespace.json").write_text(json.dumps(
                dict(apiVersion="v1", kind="Namespace", metadata=dict(name=plan.namespace))))
            command += ["--prune", str(same), str(same)]
        result = subprocess.run(command, pass_fds=(fd,), capture_output=True, text=True)
    if result.returncode not in range(5):
        raise ValueError("The deletion check did not finish.")
    for line in result.stderr.splitlines():
        if not line.startswith("Preview ignores Flux "):
            print(line, file=sys.stderr)
    return result


def losses(result):
    # The packaged core reports one Claim line per affected index. Require
    # its count and status to agree before using the complement as survivors.
    removed = {}
    count = None
    clear = False
    for line in result.stdout.splitlines():
        if line.startswith("LOSS."):
            match = re.match(r"LOSS\. Claims that go: ([0-9]+)\.", line)
            if not match or count is not None:
                raise ValueError("Invalid loss summary.")
            count = int(match[1])
        elif line.startswith("Claim "):
            match = re.match(r"Claim (\S+)/(\S+) \([^)]+\) goes (.*?)\. (?:The disk|PV |Disk outcome|Pending\.)", line)
            if not match:
                raise ValueError("Invalid claim report.")
            key = (*CLAIM, match[1], match[2])
            if key in removed:
                raise ValueError("Repeated claim report.")
            removed[key] = match[3]
        elif line == "No claim, snapshot or emptyDir volume goes.":
            clear = True
        elif line.startswith(("Inventory of ", "Snapshot ", "Files in emptyDir ", "The emptyDir files of ")):
            print(line)
    status = result.returncode
    if (len(removed) != (count or 0) or clear != (status == 0)
            or (status in (0, 4) and count is not None)
            or (status in (1, 2) and count is None)
            or (status == 2 and not removed)):
        raise ValueError("Incomplete deletion report.")
    return removed


def bindings(claims, volumes):
    """Return only unique, reciprocal bindings and detect shared CSI disks."""
    bound = {}
    disks = defaultdict(list)
    by_volume = defaultdict(list)
    for key, claim in claims.items():
        name = claim["spec"].get("volumeName")
        if name:
            by_volume[name].append(key)
    for key, pv in volumes.items():
        spec = pv["spec"]
        csi = spec.get("csi", {})
        if csi.get("driver") and csi.get("volumeHandle"):
            disks[csi["driver"], csi["volumeHandle"]].append(key)
        ref = spec.get("claimRef", {})
        other = (*CLAIM, ref.get("namespace"), ref.get("name"))
        claim = claims.get(other)
        if (claim and by_volume[key[3]] == [other] and ref.get("uid") == claim["metadata"]["uid"]
                and all(o.get("status", {}).get("phase") == "Bound" for o in (claim, pv))):
            bound[key] = other
            bound[other] = key
    shared = {k for group in disks.values() if len(group) > 1 for k in group}
    return bound, shared


def template_notes(plan, claims):
    templates = defaultdict(list)
    for key, obj in plan.objects.items():
        if key[:2] == SET:
            for template in obj["spec"].get("volumeClaimTemplates", plan.templates.get(key, [])):
                prefix = word(template["metadata"]["name"]) + "-" + key[3]
                templates[key[2], prefix].append((key, obj))
    notes = defaultdict(list)
    for key, claim in claims.items():
        prefix, _, ordinal = key[3].rpartition("-")
        if not re.fullmatch("0|[1-9][0-9]*", ordinal):
            continue
        owners = {ref["uid"] for ref in claim["metadata"]["ownerReferences"]}
        for parent, obj in templates[key[2], prefix]:
            policy = obj["spec"].get("persistentVolumeClaimRetentionPolicy", {})
            deleted, scaled = policy.get("whenDeleted", "Retain"), policy.get("whenScaled", "Retain")
            if {deleted, scaled} - {"Retain", "Delete"}:
                raise ValueError("Invalid StatefulSet retention policy.")
            owns = obj["metadata"]["uid"] in owners
            link = "owner UID matches" if owns else "no matching owner UID"
            notes[key].append(f"Template name matches {label(parent)}, whenDeleted {deleted}, whenScaled {scaled}, {link}")
            if parent in plan.roots and owns != (deleted == "Delete"):
                plan.gaps.append(f"{label(key)} retention and owner disagree. Recheck after reconciliation.")
    return notes


def report(plan, result):
    removed = losses(result)
    claims = {k: v for k, v in plan.objects.items() if k[:2] == CLAIM}
    volumes = {k: v for k, v in plan.objects.items() if k[:2] == VOLUME}
    if removed.keys() - claims.keys() or (result.returncode != 3 and (plan.roots & claims.keys()) - removed.keys()):
        raise ValueError("Claim identities disagree with the deletion report.")
    bound, shared = bindings(claims, volumes)
    notes = template_notes(plan, claims)
    for note in plan.hook_notes:
        print(note)
    for key, reason in plan.reasons.items():
        print(f"{label(key)} ({reason}).")
    for key, obj in {**claims, **volumes}.items():
        if "deletionTimestamp" in obj["metadata"]:
            plan.gaps.append(label(key) + " is already terminating.")
    # The general engine can correctly say a claim will disappear anyway
    # with an already absent owner. It must not appear here as retained.
    if "The owners of " in result.stderr:
        plan.gaps.append("Missing owners can trigger collection independently of Helm.")
    uncertain = bool(plan.gaps) or result.returncode == 3
    for key, obj in claims.items():
        path = "/".join(key[2:])
        owners = obj["metadata"]["ownerReferences"]
        if key in removed:
            fate = "goes " + removed[key]
            if key in plan.roots:
                fate = "goes (" + plan.reasons[key] + ")"
        else:
            fate = "unknown" if uncertain else "stays"
            reason = plan.reasons.get(key, "outside Helm targets")
            fate += " (" + reason + (", owner chain survives" if owners and not uncertain else "") + ")"
        if key in bound:
            disk = "Bound to PV " + bound[key][3]
        else:
            disk = "Disk unknown, no verified binding"
            plan.gaps.append(label(key) + " has no verified two-way binding.")
        print(f"PVC {path} {fate}. {disk}." +
              "".join(" " + part + "." for part in notes[key]))

    diagnostics = set(result.stderr.splitlines())
    live = {obj["metadata"]["uid"] for obj in plan.objects.values()
            if "deletionTimestamp" not in obj["metadata"]}
    for key, obj in volumes.items():
        policy = obj["spec"].get(RECLAIM)
        if policy not in ("Delete", "Retain", "Recycle"):
            policy = "unknown"
        claim = bound.get(key)
        check = True
        if key in plan.roots or f"Unknown. {label(key)} itself goes. Check its storage separately." in diagnostics:
            fate = "goes under the deletion rule, disk unknown"
        elif key in plan.changing:
            fate = "unknown, changing reclaim policy"
        elif any(owner["uid"] not in live for owner in obj["metadata"]["ownerReferences"]):
            fate = "unknown, unresolved volume owner"
        elif key in shared:
            fate = "unknown, shared CSI disk"
        elif claim is None:
            if obj.get("status", {}).get("phase") == "Available" and "claimRef" not in obj["spec"] and not uncertain:
                fate = "stays unbound, disk stays"
                check = False
            else:
                fate = "unknown, no verified two-way binding"
        elif "deletionTimestamp" in obj["metadata"]:
            fate = "unknown, already terminating"
        elif claim in removed:
            check = policy not in ("Delete", "Retain")
            fate = {"Delete": "goes, disk deletion requested", "Retain": "stays released, disk stays",
                    "Recycle": "may be reused, data may be scrubbed, disk unknown"}.get(policy, "unknown")
        elif uncertain:
            # The existing warning already applies to the whole selection.
            fate = "unknown"
            check = False
        else:
            fate = "stays bound, disk stays"
            check = False
        if policy == "unknown" or check:
            plan.gaps.append(label(key) + " needs a storage check.")
        source = " for " + "/".join(claim[2:]) if claim else ""
        print(f"PV {key[3]} {fate}. Reclaim policy {policy}{source}.")
    for gap in plan.gaps:
        print("Unknown. " + gap, file=sys.stderr)
    return 3 if plan.gaps else result.returncode


def run(args, engine):
    try:
        data = Path(args.inventory).read_bytes()
        plan = Plan(json.loads(data, object_pairs_hook=unique), args.namespace)
        paths = args.helm_upgrade[0] if args.helm_upgrade else args.helm_uninstall
        plan.select(*paths, hooks=args.hooks[0] if args.hooks else None, no_hooks=args.no_hooks)
        result = evaluate(plan, data, engine)
        print("Helm 3.19.2 background deletion. Disk outcomes assume the driver follows policy.")
        if plan.gaps or result.returncode == 3:
            print("Unknown overall. Listed losses assume ordinary deletion without hook effects.")
        status = report(plan, result)
        sys.stdout.flush()
        return status
    except (KeyError, AttributeError, TypeError, IndexError, OverflowError, RecursionError) as error:
        raise ValueError("Missing or invalid fields in Helm input or inventory.") from error
    except OSError:
        # An error flushing a pipe must not turn exit 3 into Python's 120.
        with open(os.devnull, "w") as sink:
            os.dup2(sink.fileno(), sys.stdout.fileno())
        raise
