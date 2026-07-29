"""GitHub PR comment integration for k8s-diff-explainer.

Provides a convenience function to post the Markdown impact report as a
comment on a GitHub Pull Request using PyGithub.
"""

from typing import Optional

from github import Github
from github.GithubException import GithubException


def post_pr_comment(
    repo_name: str,
    pr_number: int,
    github_token: str,
    report_markdown: str,
    *,
    replace_previous: bool = True,
) -> str:
    """Post (or update) a k8s-diff-explainer report comment on a GitHub PR.

    Parameters
    ----------
    repo_name:
        Full repository name, e.g. ``"my-org/my-repo"``.
    pr_number:
        Pull request number.
    github_token:
        GitHub personal access token (classic or fine-grained) with
        ``pull_requests: write`` permission.
    report_markdown:
        The Markdown report string to post.
    replace_previous:
        If ``True`` (the default), any previous comment from this tool on the
        same PR will be updated in-place rather than creating a brand-new
        comment each time.

    Returns
    -------
    str
        The HTML URL of the posted/updated comment.
    """
    gh = Github(github_token)
    repo = gh.get_repo(repo_name)
    pr = repo.get_pull(pr_number)
    comments = pr.get_issue_comments()

    marker = "<!-- k8s-diff-explainer -->"
    body = f"{marker}\n{report_markdown}"

    if replace_previous:
        # Look for an existing comment we previously posted.
        for comment in comments:
            if comment.body and comment.body.startswith(marker):
                comment.edit(body)
                return comment.html_url

    # No existing comment found (or replace_previous is False) — create new.
    new_comment = pr.create_issue_comment(body)
    return new_comment.html_url
