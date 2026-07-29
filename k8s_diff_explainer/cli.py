"""CLI entry point for k8s-diff-explainer."""

import sys
from pathlib import Path

import click

from .parser import diff_manifests, load_manifest
from .report import generate_report


@click.group()
def cli():
    """Compare Kubernetes manifests and understand the operational impact."""


@cli.command()
@click.option("--old", "-o", required=True, type=click.Path(exists=True),
              help="Path to the old Kubernetes manifest.")
@click.option("--new", "-n", required=True, type=click.Path(exists=True),
              help="Path to the new Kubernetes manifest.")
@click.option("--output", "-O", type=click.Path(),
              help="Save the report to this file instead of printing to stdout.")
def compare(old, new, output):
    """Compare two Kubernetes manifests and explain the differences.

    \b
    Example:
        k8s-diff-explainer compare --old old.yaml --new new.yaml
        k8s-diff-explainer compare --old old.yaml --new new.yaml --output report.md
    """
    # 1. Load both YAMLs
    old_manifest = load_manifest(old)
    new_manifest = load_manifest(new)

    # 2. Compute the diff
    changes = diff_manifests(old_manifest, new_manifest)

    if not changes:
        click.echo("No differences detected between the two manifests.")
        return

    # 3 & 4. Generate Markdown report (explanations attached internally)
    report = generate_report(changes)

    # 5. Output or save
    if output:
        Path(output).write_text(report, encoding="utf-8")
        click.echo(f"Report saved to {output}")
    else:
        sys.stdout.reconfigure(encoding="utf-8")
        click.echo(report)


if __name__ == "__main__":
    cli()
