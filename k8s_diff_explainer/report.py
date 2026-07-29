"""Markdown report generator for Kubernetes manifest changes.

Groups changes by severity and produces a clean, readable report suitable
for GitHub comments, PR summaries, or terminal output.
"""

from typing import Any, Dict, List

from .rules import explain_change

# ── Severity display configuration ───────────────────────────────────────

SEVERITY_HEADINGS = [
    ("critical", ":red_circle: Critical"),
    ("warning", ":yellow_circle: Warning"),
    ("info", ":large_blue_circle: Info"),
]

SEVERITY_ORDER = {sev: i for i, (sev, _) in enumerate(SEVERITY_HEADINGS)}


# ── Public API ───────────────────────────────────────────────────────────


def generate_report(changes: List[Dict[str, Any]]) -> str:
    """Generate a Markdown-formatted impact report from a list of changes.

    Each change dict should have the shape produced by
    :func:`k8s_diff_explainer.parser.diff_manifests`.  The function
    internally calls :func:`k8s_diff_explainer.rules.explain_change`
    to attach explanations and severity.

    Returns a Markdown string ready for display (GitHub comment, CLI, etc.).
    """
    # Attach explanations and sort by severity order.
    enriched: List[Dict[str, Any]] = []
    for change in changes:
        explanation = explain_change(change)
        enriched.append(
            {
                "change": change,
                "summary": explanation["summary"],
                "severity": explanation["severity"],
            }
        )

    # Sort so "critical" items come first, then "warning", then "info".
    enriched.sort(key=lambda x: SEVERITY_ORDER.get(x["severity"], 99))

    # Build report sections.
    sections: List[str] = [
        "## Kubernetes Manifest Impact Summary\n",
    ]

    for sev_key, heading in SEVERITY_HEADINGS:
        items = [e for e in enriched if e["severity"] == sev_key]
        if not items:
            continue

        sections.append(f"### {heading}\n")
        for item in items:
            sections.append(_format_item(item["change"], item["summary"], item["severity"]))
        sections.append("")

    if not sections:
        sections.append("No changes detected.\n")

    return "\n".join(sections)


# ── Internal helpers ─────────────────────────────────────────────────────


def _format_item(change: Dict[str, Any], summary: str, severity: str) -> str:
    """Format a single change as a bullet-point Markdown list item."""
    field = change.get("field", "?")
    change_type = change.get("change_type", "modified")
    old = change.get("old")
    new = change.get("new")
    container = change.get("container")

    # Build a concise field + context prefix.
    label = f"**{field}**"
    if container:
        label += f" _(container: {container})_"

    # Show old → new values on the first line when they exist.
    delta = ""
    if old is not None and new is not None:
        delta = f" `{old}` -> `{new}`"
    elif change_type == "added" and new is not None:
        delta = f" `{new}` *(added)*"
    elif change_type == "removed" and old is not None:
        delta = f" `{old}` *(removed)*"

    # Indent the explanation on the following line.
    lines = [
        f"- {label}{delta}",
        f"  - {summary}",
    ]

    # For critical items, add an extra visual cue.
    if severity == "critical":
        lines.append("")

    return "\n".join(lines)
