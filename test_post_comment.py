"""Manual test script for post_pr_comment.

Usage:
    python test_post_comment.py <repo-name> <pr-number> <github-token>

Example:
    python test_post_comment.py my-org/my-test-repo 3 ghp_abc123...
"""

import sys
from k8s_diff_explainer.github_bot import post_pr_comment

SAMPLE_REPORT = """## Kubernetes Manifest Impact Summary

### :red_circle: Critical

- **resources.limits.memory** _(container: my-app)_ `512Mi` -> `256Mi`
  - Memory limit decreased for container 'my-app': 512Mi -> 256Mi. WARNING: if current memory usage exceeds the new limit, pods may be OOMKilled.

### :yellow_circle: Warning

- **replicas** `5` -> `3`
  - Replicas decreased: 5 -> 3. 2 pods will be terminated; ensure no in-flight requests are lost.

### :large_blue_circle: Info

- **image** _(container: my-app)_ `my-app:v1.0.0` -> `my-app:v2.0.0`
  - Image update for container 'my-app': my-app:v1.0.0 -> my-app:v2.0.0. Will trigger a rolling restart of pods running this container.
"""


def main():
    if len(sys.argv) != 4:
        print("Usage: python test_post_comment.py <repo-name> <pr-number> <github-token>")
        print()
        print("Example: python test_post_comment.py my-org/my-test-repo 3 ghp_abc123...")
        sys.exit(1)

    repo_name = sys.argv[1]
    pr_number = int(sys.argv[2])
    token = sys.argv[3]

    print(f"Posting comment to {repo_name}#{pr_number} ...")
    url = post_pr_comment(
        repo_name=repo_name,
        pr_number=pr_number,
        github_token=token,
        report_markdown=SAMPLE_REPORT,
        replace_previous=True,
    )
    print(f"Comment posted successfully!")
    print(f"URL: {url}")


if __name__ == "__main__":
    main()
