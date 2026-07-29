"""Parsing and diffing logic for Kubernetes manifests.

Provides functions to load a Deployment YAML and compute a structured,
field-level diff between two manifests.
"""

from pathlib import Path
from typing import Any, Dict, List

import yaml
from deepdiff import DeepDiff

# ── Tracked field definitions ────────────────────────────────────────────

# Top-level Deployment spec fields we care about.
TOP_LEVEL_FIELDS = {"replicas", "strategy"}

# Per-container fields we care about.
CONTAINER_FIELDS = {
    "image",
    "resources",
    "env",
    "livenessProbe",
    "readinessProbe",
    "ports",
}


# ── Public API ───────────────────────────────────────────────────────────


def load_manifest(yaml_path: str) -> Dict[str, Any]:
    """Read a Kubernetes YAML manifest and return it as a Python dict."""
    path = Path(yaml_path)
    with open(path, "r") as f:
        return yaml.safe_load(f)


def diff_manifests(
    old_manifest: Dict[str, Any],
    new_manifest: Dict[str, Any],
) -> List[Dict[str, Any]]:
    """Compare two Deployment manifests and return a structured list of changes.

    Each change dict has the keys:
      field       – dotted path to the changed field (e.g. ``"spec.replicas"``
                    or ``"resources.limits.memory"``)
      change_type – ``"modified"``, ``"added"``, or ``"removed"``
      old         – previous value (or ``None`` for additions)
      new         – new value (or ``None`` for removals)
      container   – set when the change lives inside a specific container

    Only fields listed in *TOP_LEVEL_FIELDS* and *CONTAINER_FIELDS* (plus
    their sub-paths) are reported.
    """
    changes: List[Dict[str, Any]] = []

    diff = DeepDiff(old_manifest, new_manifest, verbose_level=2)

    # ── 1. Scalar values that changed ────────────────────────────────────
    for path, info in diff.get("values_changed", {}).items():
        keys = _parse_path(path)
        old_val = info.get("old_value", "<unknown>")
        new_val = info.get("new_value", "<unknown>")

        if _is_top_level_field(keys):
            changes.append(
                _build_change(
                    field=".".join(keys[1:]),  # e.g. "spec.replicas"
                    old=old_val,
                    new=new_val,
                )
            )

        elif _is_container_field(keys):
            cname = _container_name(old_manifest, new_manifest, int(keys[4]))
            field_path = ".".join(keys[5:])
            category = field_path.split(".", maxsplit=1)[0]
            if category in CONTAINER_FIELDS:
                # For env vars, replace the numeric index with the
                # actual variable name so rules can identify it by name.
                if category == "env" and len(keys) >= 7:
                    env_idx = int(keys[6])
                    env_name = _env_var_name(new_manifest, int(keys[4]), env_idx)
                    field = f"env.{env_name}"
                else:
                    field = field_path
                changes.append(
                    _build_change(
                        field=field,
                        container=cname,
                        old=old_val,
                        new=new_val,
                    )
                )

    # ── 2. Items added to a list (e.g. new env var, new port) ────────────
    for path, info in diff.get("iterable_item_added", {}).items():
        keys = _parse_path(path)
        if _is_container_field(keys):
            cname = _container_name(old_manifest, new_manifest, int(keys[4]))
            field_name = keys[5]
            if field_name in CONTAINER_FIELDS:
                field = _enrich_env_field(field_name, info, cname, keys, new_manifest)
                changes.append(
                    _build_change(
                        field=field,
                        container=cname,
                        change_type="added",
                        old=None,
                        new=info,
                    )
                )

    # ── 3. Items removed from a list ─────────────────────────────────────
    for path, info in diff.get("iterable_item_removed", {}).items():
        keys = _parse_path(path)
        if _is_container_field(keys):
            cname = _container_name(old_manifest, new_manifest, int(keys[4]))
            field_name = keys[5]
            if field_name in CONTAINER_FIELDS:
                field = _enrich_env_field(field_name, info, cname, keys, old_manifest)
                changes.append(
                    _build_change(
                        field=field,
                        container=cname,
                        change_type="removed",
                        old=info,
                        new=None,
                    )
                )

    # ── 4. Dictionary entries added (e.g. new key inside resources) ──────
    for path, _info in diff.get("dictionary_item_added", {}).items():
        keys = _parse_path(path)
        if _is_container_field(keys):
            cname = _container_name(old_manifest, new_manifest, int(keys[4]))
            field_path = ".".join(keys[5:])
            category = field_path.split(".", maxsplit=1)[0]
            if category in CONTAINER_FIELDS:
                # Retrieve the actual new value by traversing new_manifest.
                new_val = _traverse(new_manifest, keys)
                # Env lists add as a single-entry list — extract name + value.
                if category == "env" and isinstance(new_val, list) and len(new_val) == 1:
                    entry = new_val[0]
                    if isinstance(entry, dict):
                        field = _enrich_env_field("env", entry, cname, keys, new_manifest)
                        if "value" in entry:
                            new_val = entry["value"]
                    else:
                        field = _enrich_env_field("env", new_val, cname, keys, new_manifest)
                else:
                    field = _enrich_env_field(field_path, new_val, cname, keys, new_manifest)
                changes.append(
                    _build_change(
                        field=field,
                        container=cname,
                        change_type="added",
                        old=None,
                        new=new_val,
                    )
                )

    # ── 5. Dictionary entries removed ────────────────────────────────────
    for path, _info in diff.get("dictionary_item_removed", {}).items():
        keys = _parse_path(path)
        if _is_container_field(keys):
            cname = _container_name(old_manifest, new_manifest, int(keys[4]))
            field_path = ".".join(keys[5:])
            category = field_path.split(".", maxsplit=1)[0]
            if category in CONTAINER_FIELDS:
                old_val = _traverse(old_manifest, keys)
                field = _enrich_env_field(field_path, old_val, cname, keys, old_manifest)
                changes.append(
                    _build_change(
                        field=field,
                        container=cname,
                        change_type="removed",
                        old=old_val,
                        new=None,
                    )
                )

    return changes


# ── Internal helpers ─────────────────────────────────────────────────────


def _parse_path(path: str) -> List[str]:
    """Convert a DeepDiff path string into a list of key segments.

    Example: ``root['spec']['replicas']`` → ``["spec", "replicas"]``
    """
    path = path.strip()
    if path.startswith("root"):
        path = path[4:]

    keys: List[str] = []
    for part in path.split("["):
        part = part.strip().rstrip("]").strip()
        if not part:
            continue
        # Strip surrounding single or double quotes
        if len(part) >= 2 and part[0] == part[-1] and part[0] in ("'", '"'):
            part = part[1:-1]
        keys.append(part)
    return keys


def _container_name(
    old: Dict[str, Any], new: Dict[str, Any], index: int
) -> str:
    """Get the container name at *index*, falling back to a label."""
    for manifest in (old, new):
        try:
            return manifest["spec"]["template"]["spec"]["containers"][index]["name"]
        except (KeyError, IndexError, TypeError):
            continue
    return f"container-{index}"


def _is_top_level_field(keys: List[str]) -> bool:
    """Does *keys* point to a tracked top-level field under ``spec``?"""
    return len(keys) >= 2 and keys[0] == "spec" and keys[1] in TOP_LEVEL_FIELDS


def _is_container_field(keys: List[str]) -> bool:
    """Does *keys* point inside ``spec.template.spec.containers[N]``?"""
    return (
        len(keys) >= 6
        and keys[0] == "spec"
        and keys[1] == "template"
        and keys[2] == "spec"
        and keys[3] == "containers"
        and keys[4].isdigit()
    )


def _build_change(
    field: str,
    old: Any,
    new: Any,
    *,
    container: str | None = None,
    change_type: str = "modified",
) -> Dict[str, Any]:
    """Build a standardised change dictionary."""
    entry: Dict[str, Any] = {
        "field": field,
        "change_type": change_type,
        "old": old,
        "new": new,
    }
    if container is not None:
        entry["container"] = container
    return entry


def _traverse(root: Any, keys: List[str]) -> Any:
    """Follow *keys* into *root*, returning the value or a placeholder.

    Handles both dict keys (``"spec"``) and list indices (``"0"``).
    """
    current: Any = root
    for k in keys:
        if isinstance(current, dict) and k in current:
            current = current[k]
        elif isinstance(current, (list, tuple)) and k.isdigit():
            idx = int(k)
            if idx < len(current):
                current = current[idx]
            else:
                return "<missing>"
        else:
            return "<missing>"
    return current


def _env_var_name(
    manifest: Dict[str, Any], container_idx: int, env_idx: int
) -> str:
    """Get the ``name`` field of an env var entry, falling back to index."""
    try:
        env_list = manifest["spec"]["template"]["spec"]["containers"][container_idx].get("env", [])
        entry = env_list[env_idx]
        if isinstance(entry, dict) and "name" in entry:
            return entry["name"]
    except (KeyError, IndexError, TypeError):
        pass
    return f"env-{env_idx}"


def _enrich_env_field(
    field: str,
    info: Any,
    cname: str,
    keys: List[str],
    manifest: Dict[str, Any],
) -> str:
    """Replace 'env' with 'env.<varname>' when *info* contains a name."""
    if field != "env" and not field.startswith("env."):
        return field

    # Info is the full list — grab the first item's name.
    if isinstance(info, list):
        for item in info:
            if isinstance(item, dict) and "name" in item:
                return f"env.{item['name']}"
    # Info is a single env-var dict.
    if isinstance(info, dict) and "name" in info:
        return f"env.{info['name']}"
    # Fallback: try to extract from path.
    if len(keys) >= 7 and keys[5] == "env":
        env_idx = int(keys[6])
        env_name = _env_var_name(manifest, int(keys[4]), env_idx)
        return f"env.{env_name}"
    return field
