from __future__ import annotations

import logging
import httpx

from app.config import settings

logger = logging.getLogger("gh_triage_agents.github")


class GitHubClient:
    """Async GitHub REST API wrapper with dry-run support."""

    BASE_URL = "https://api.github.com"

    def __init__(self, token: str | None = None, post_enabled: bool | None = None) -> None:
        self.token = token if token is not None else settings.github_token
        self.post_enabled = post_enabled if post_enabled is not None else settings.post_to_github

    def _headers(self, accept: str = "application/vnd.github+json") -> dict[str, str]:
        headers = {
            "Accept": accept,
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "gh-triage-agents/0.1",
        }
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return headers

    async def list_open_issues(self, repo_full_name: str, limit: int = 50) -> list[dict]:
        """Fetch recent open issues for duplicate detection."""
        if not self.token:
            return []
        url = f"{self.BASE_URL}/repos/{repo_full_name}/issues"
        params = {"state": "open", "per_page": min(limit, 100)}
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(url, headers=self._headers(), params=params)
            if resp.status_code >= 400:
                logger.warning("Failed to list issues (%s): %s", resp.status_code, resp.text[:200])
                return []
            items = resp.json()
            return [i for i in items if "pull_request" not in i]

    async def get_pr_diff(self, repo_full_name: str, pr_number: int) -> str:
        """Fetch unified diff for a pull request."""
        if not self.token:
            return ""
        url = f"{self.BASE_URL}/repos/{repo_full_name}/pulls/{pr_number}"
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.get(
                url,
                headers=self._headers(accept="application/vnd.github.v3.diff"),
            )
            if resp.status_code >= 400:
                logger.warning("Failed to fetch PR diff (%s): %s", resp.status_code, resp.text[:200])
                return ""
            return resp.text[: settings.max_diff_chars]

    async def post_comment(self, repo_full_name: str, issue_number: int, body: str) -> dict:
        """Post a comment on an issue or PR (or log in dry-run mode)."""
        if not self.post_enabled or not self.token:
            logger.info("[DRY-RUN] Would comment on %s#%d:\n%s", repo_full_name, issue_number, body)
            return {"dry_run": True, "repo": repo_full_name, "number": issue_number}

        url = f"{self.BASE_URL}/repos/{repo_full_name}/issues/{issue_number}/comments"
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(url, headers=self._headers(), json={"body": body})
            resp.raise_for_status()
            return resp.json()

    async def add_labels(self, repo_full_name: str, issue_number: int, labels: list[str]) -> dict:
        """Apply labels to an issue or PR (or log in dry-run mode)."""
        if not labels:
            return {"skipped": True}
        if not self.post_enabled or not self.token:
            logger.info("[DRY-RUN] Would add labels %s to %s#%d", labels, repo_full_name, issue_number)
            return {"dry_run": True, "labels": labels}

        url = f"{self.BASE_URL}/repos/{repo_full_name}/issues/{issue_number}/labels"
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(url, headers=self._headers(), json={"labels": labels})
            resp.raise_for_status()
            return resp.json()
