"""Impact explanation rules for Kubernetes manifest changes.

Each rule is a callable ``(change: dict) -> Explanation | None`` keyed by
field name (or dotted field prefix) in the *RULES* lookup table.
"""

from typing import Callable, Dict, Optional, TypedDict


class Explanation(TypedDict):
    """A single change explanation with severity."""

    summary: str
    severity: str  # "info", "warning", or "critical"


# Convenience severity constants
INFO = "info"
WARNING = "warning"
CRITICAL = "critical"


# ── Rule helpers ─────────────────────────────────────────────────────────


def _old_val(change: dict) -> str:
    return str(change.get("old", ""))


def _new_val(change: dict) -> str:
    return str(change.get("new", ""))


def _container(change: dict) -> str:
    return change.get("container", "?")


# ── Individual rules ─────────────────────────────────────────────────────


def _rule_image(change: dict) -> Explanation:
    return Explanation(
        summary=f"Image update for container '{_container(change)}': "
        f"{_old_val(change)}  -> {_new_val(change)}. "
        f"Will trigger a rolling restart of pods running this container.",
        severity=INFO,
    )


def _rule_replicas(change: dict) -> Explanation:
    old, new = int(change.get("old", 0)), int(change.get("new", 0))
    if new > old:
        delta = new - old
        return Explanation(
            summary=f"Replicas increased: {old}  -> {new}. "
            f"Cluster will schedule {delta} additional pod{'s' if delta > 1 else ''}; "
            f"check available cluster resources.",
            severity=INFO,
        )
    else:
        delta = old - new
        return Explanation(
            summary=f"Replicas decreased: {old}  -> {new}. "
            f"{delta} pod{'s' if delta > 1 else ''} will be terminated; "
            f"ensure no in-flight requests are lost.",
            severity=WARNING,
        )


def _rule_memory_limit(change: dict) -> Explanation:
    old, new = _old_val(change), _new_val(change)
    # Try numeric comparison (strip Ki/Mi/Gi/ki/mi/gi suffixes for rough
    # magnitude check).
    old_num = _parse_resource_value(old)
    new_num = _parse_resource_value(new)
    if old_num is not None and new_num is not None and new_num < old_num:
        return Explanation(
            summary=f"Memory limit decreased for container '{_container(change)}': "
            f"{old}  -> {new}. "
            f"WARNING: if current memory usage exceeds the new limit, "
            f"pods may be OOMKilled.",
            severity=CRITICAL,
        )
    return Explanation(
        summary=f"Memory limit changed for container '{_container(change)}': "
        f"{old}  -> {new}.",
        severity=INFO,
    )


def _rule_resource_request(change: dict) -> Explanation:
    return Explanation(
        summary=f"Resource request changed for container '{_container(change)}': "
        f"{_old_val(change)}  -> {_new_val(change)}. "
        f"May affect pod scheduling and autoscaling behavior.",
        severity=INFO,
    )


def _rule_probe(change: dict) -> Explanation:
    field = change.get("field", "probe")
    return Explanation(
        summary=f"Health check ({field}) changed for container "
        f"'{_container(change)}'. "
        f"Will take effect on next pod restart. "
        f"Misconfiguration could cause crash loops or pods being marked unready.",
        severity=WARNING,
    )


def _rule_env(change: dict) -> Explanation:
    action = change.get("change_type", "modified")
    cname = _container(change)
    key = change.get("field", "env").removeprefix("env.")
    if action == "added":
        val = _new_val(change)
        val_text = f" with value '{val}'" if val and val != "None" else ""
        return Explanation(
            summary=f"Environment variable '{key}' added to container '{cname}'{val_text}. "
            f"Will trigger a pod restart to apply the new value.",
            severity=INFO,
        )
    elif action == "removed":
        return Explanation(
            summary=f"Environment variable '{key}' removed from container '{cname}'. "
            f"Will trigger a pod restart.",
            severity=WARNING,
        )
    return Explanation(
        summary=f"Environment variable '{key}' changed for container '{cname}': "
        f"{_old_val(change)}  -> {_new_val(change)}. "
        f"Will trigger a pod restart to apply new environment values.",
        severity=INFO,
    )


def _rule_port(change: dict) -> Explanation:
    action = change.get("change_type", "modified")
    cname = _container(change)
    if action in ("added", "removed"):
        verb = "Added" if action == "added" else "Removed"
        return Explanation(
            summary=f"{verb} port on container '{cname}'. "
            f"WARNING: May break service connectivity if the Service/Ingress "
            f"isn't updated to match.",
            severity=WARNING,
        )
    return Explanation(
        summary=f"Port configuration changed for container '{cname}': "
        f"{_old_val(change)}  -> {_new_val(change)}. "
        f"WARNING: May break service connectivity if the Service/Ingress "
        f"isn't updated to match.",
        severity=WARNING,
    )


def _rule_cpu_limit(change: dict) -> Explanation:
    return Explanation(
        summary=f"CPU limit changed for container '{_container(change)}': "
        f"{_old_val(change)}  -> {_new_val(change)}. "
        f"May affect CPU throttling behavior.",
        severity=INFO,
    )


# ── Rule lookup table ────────────────────────────────────────────────────
#
# Keys are field-name prefixes (longest match wins). The sentinel key
# ``"__fallback__"`` is used when no other rule applies.
# Add new rules here to extend the knowledge base.

RULES: Dict[str, Callable[[dict], Optional[Explanation]]] = {
    "image": _rule_image,
    "replicas": _rule_replicas,
    "resources.limits.memory": _rule_memory_limit,
    "resources.limits.cpu": _rule_cpu_limit,
    "resources.requests": _rule_resource_request,
    "livenessProbe": _rule_probe,
    "readinessProbe": _rule_probe,
    "env": _rule_env,
    "ports": _rule_port,
}


# ── Public API ───────────────────────────────────────────────────────────


def explain_change(change: dict) -> Explanation:
    """Return a plain-English impact *Explanation* for a single change dict.

    The *change* dict is expected to have the shape produced by
    ``diff_manifests()`` in ``parser.py``:
        ``{"field": …, "change_type": …, "old": …, "new": …,
          "container": …}``

    The returned *Explanation* is a TypedDict with keys ``summary`` (str) and
    ``severity`` (``"info"`` | ``"warning"`` | ``"critical"``).

    If no specific rule matches the field an ``INFO``-level generic summary is
    returned.
    """
    field: str = change.get("field", "")
    container = change.get("container")

    # Longest-prefix match — first by descending key length so that
    # ``"resources.limits.memory"`` beats ``"resources.limits"``.
    for key in sorted(RULES, key=len, reverse=True):
        if field == key or field.startswith(key + ".") or field.startswith(key + "["):
            rule = RULES[key]
            result = rule(change)
            if result is not None:
                return result
            break

    # Fallback generic explanation.
    old, new = _old_val(change), _new_val(change)
    action = change.get("change_type", "modified")
    parts = [f"'{field}'"]
    if container:
        parts.append(f"on container '{container}'")
    parts.append(f"{action}")
    if old or new:
        parts.append(f"({old}  -> {new})" if old and new else f"({new or old})")
    return Explanation(
        summary=" ".join(parts) + ".",
        severity=INFO,
    )


# ── Internal helpers ─────────────────────────────────────────────────────


def _parse_resource_value(raw: str) -> Optional[float]:
    """Parse a Kubernetes resource string into a numeric value in bytes / millis.

    Supports suffixes: ``Ki``, ``Mi``, ``Gi``, ``Ti``, ``m`` (milli), and
    bare integer/float values.  Returns ``None`` when the value cannot be
    parsed.
    """
    raw = raw.strip()
    if not raw:
        return None

    multipliers = {
        "Ti": 2**40,
        "Gi": 2**30,
        "Mi": 2**20,
        "Ki": 2**10,
    }

    # Binary suffixes (case-insensitive)
    upper = raw.upper()
    for suffix, mult in multipliers.items():
        if upper.endswith(suffix.upper()):
            try:
                return float(raw[: -len(suffix)]) * mult
            except ValueError:
                return None

    # Milli suffix
    if raw.endswith("m"):
        try:
            return float(raw[:-1])
        except ValueError:
            return None

    # Bare number
    try:
        return float(raw)
    except ValueError:
        return None
