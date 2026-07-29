# k8s-diff-explainer

Turn opaque Kubernetes YAML diffs into plain-English impact summaries — on
your CLI and automatically on every Pull Request.

[!["GitHub Actions status"](https://github.com/your-org/k8s-diff-explainer/workflows/k8s-diff-explainer/badge.svg)](https://github.com/your-org/k8s-diff-explainer/actions?query=workflow%3A%22k8s-diff-explainer%22)

---

## Problem

A typical code review for a Kubernetes manifest change looks like this:

```diff
-          image: my-app:v1.0.0
+          image: my-app:v2.0.0
```

-          memory: "512Mi"
+          memory: "1Gi"

-  replicas: 3
+  replicas: 5
```

Is that safe? Will it cause downtime? Does the team need to know about a
rolling restart or a change in autoscaling behaviour?

**k8s-diff-explainer** bridges the gap between raw YAML diffs and the
operational questions reviewers actually care about.

---

## How it works

```
YAML (old) ──┐
              ├── parser.py ──→ rules.py ──→ report.py ──→ CLI / GitHub comment
YAML (new) ──┘                  │
                                └── explain_change(field, old, new)
                                      → {summary, severity}
```

1. **Parser** (`parser.py`) — loads two Kubernetes Deployment manifests and
   uses [DeepDiff](https://github.com/seperman/deepdiff) to produce a
   structured list of changes at the field level.

2. **Rule engine** (`rules.py`) — a lookup table of ~10 built-in rules that
   translate each field change into a human-readable impact *summary* and a
   *severity* level (`critical`, `warning`, `info`).  Rules cover:
   - Image tags (rolling restart)
   - Replica counts (scale-up / scale-down)
   - CPU / memory requests & limits (throttling, OOMKill risk)
   - Liveness & readiness probes (health-check disruption)
   - Environment variables (pod restart required)
   - Container ports (service connectivity)

3. **Report generator** (`report.py`) — groups changes by severity and renders
   a clean Markdown document suitable for PR comments or terminal output.

4. **GitHub bot** (`github_bot.py`) — posts the report as a PR comment using
   PyGithub, with automatic replacement of previous comments so the PR thread
   stays clean.

---

## Installation

```bash
git clone https://github.com/your-org/k8s-diff-explainer.git
cd k8s-diff-explainer
pip install -r requirements.txt
```

---

## CLI usage

Compare two manifests and print the report to stdout:

```bash
python -m k8s_diff_explainer.cli compare --old examples/old_deployment.yaml --new examples/new_deployment.yaml
```

Save the report to a file:

```bash
python -m k8s_diff_explainer.cli compare \
  --old examples/old_deployment.yaml \
  --new examples/new_deployment.yaml \
  --output report.md
```

---

## Example

### Input: old vs. new manifest

| Field              | Old            | New            |
|--------------------|----------------|----------------|
| `image`            | `my-app:v1.0.0` | `my-app:v2.0.0` |
| `replicas`         | 3              | 5              |
| `resources.limits.memory` | `512Mi` | `1Gi`          |

### Output report

```markdown
## Kubernetes Manifest Impact Summary

### :large_blue_circle: Info

- **image** _(container: my-app)_ `my-app:v1.0.0` -> `my-app:v2.0.0`
  - Image update for container 'my-app': my-app:v1.0.0 -> my-app:v2.0.0.
    Will trigger a rolling restart of pods running this container.

- **replicas** `3` -> `5`
  - Replicas increased: 3 -> 5. Cluster will schedule 2 additional pods;
    check available cluster resources.

- **resources.limits.memory** _(container: my-app)_ `512Mi` -> `1Gi`
  - Memory limit changed for container 'my-app': 512Mi -> 1Gi.
```

Every change includes *what* changed, *why it matters*, and the operational
consequence.

---

## GitHub Action

Add the workflow to your repository to get automatic impact comments on every
PR that touches your Kubernetes manifests.

1. Copy `.github/workflows/diff-explainer.yml` from this repo into your own
   repository at the same path.

2. The workflow triggers automatically on PRs that modify files under
   `k8s/` or `manifests/`.  Adjust the `paths` globs in the workflow file to
   match your repo's layout:

   ```yaml
   on:
     pull_request:
       paths:
         - "k8s/**/*.yaml"
         - "manifests/**/*.yaml"
   ```

3. No token setup is required.  GitHub Actions auto-injects a
   `GITHUB_TOKEN` secret into every workflow run.  The workflow declares
   `pull-requests: write` permission so the token can post comments.

That's it.  On the next PR that touches a YAML manifest, the action runs and
the explainer bot comments on the PR with the impact report.  Subsequent
pushes to the same PR update the existing comment in-place.

---

## Future improvements

- **More resource types** — support StatefulSet, DaemonSet, Job, CronJob, and
  ConfigMap changes (each has its own risk profile).
- **Custom rule configuration** — let teams define their own severity levels or
  write domain-specific rules via a YAML config file.
- **Helm chart diffing** — accept a `helm template` output or Chart directory,
  extract the rendered manifests, and diff the expanded YAML.
- **Slack / webhook notifications** — deliver impact reports outside of GitHub
  for teams that rely on other communication channels.
- **Suggested safe-rollback detection** — warn when a PR reverts a subset of
  changes from a previous commit (partial rollback).

---

## CV bullet

> **k8s-diff-explainer** — Automated tool that translates raw Kubernetes YAML
> manifest diffs into plain-English operational impact summaries, cutting
> review time by eliminating manual cross-referencing of manifest changes
> against their runtime consequences.
