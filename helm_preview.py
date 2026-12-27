"""Translate saved Helm release files to deletion roots for claimloss-core."""

import json
from pathlib import Path
import re

POLICY = "helm.sh/resource-policy"
HOOK = "helm.sh/hook"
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
        return list(yaml.load_all(Path(path).read_bytes(), Loader))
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
        self.gaps = []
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
            annotations = meta.get("annotations", {})
            if HOOK in annotations:
                events = {e.strip().lower() for e in annotations[HOOK].split(",")}
                active = {"pre-" + event, "post-" + event} & events if event else set()
                if active:
                    self.gaps.append(f"{word(obj['kind'])}/{word(meta['name'])} runs as a "
                                     f"{', '.join(sorted(active))} hook. Its effects are unknown.")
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
            raise ValueError("No ordinary objects in the installed manifest.")
        if hooks is not None:
            self.manifest(hooks, event, hooks_only=True)
        elif not no_hooks:
            self.gaps.append("Hook list missing. Supply --hooks FILE or confirm --no-hooks.")
        for key, obj in before.items():
            live = self.objects.get(key)
            if live is None:
                self.gaps.append("Missing live " + label(key) + ".")
                continue
            if key in after:
                self.reasons[key] = "still in the upgrade"
                if key[:2] == SET:
                    self.check_scale(live, after[key], key)
                continue
            if new is None:
                annotations = obj["metadata"].get("annotations", {})
                keep = annotations.get(POLICY, "").strip().lower() == "keep"
                if POLICY in annotations and not keep:
                    self.gaps.append("Unrecognised release policy on " + label(key) + ".")
                    continue
                reason = "stored keep" if keep else "uninstall target"
            else:
                annotations = live["metadata"].get("annotations")
                if annotations is None:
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
            if (current.get("replicas") != proposed.get("replicas", 1)
                    or current.get("ordinals", {}).get("start", 0) != proposed.get("ordinals", {}).get("start", 0)):
                self.gaps.append(label(key) + " may scale down with whenScaled Delete.")
