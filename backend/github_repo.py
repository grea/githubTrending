"""GitHub repository URL/slug parser and async REST metadata fetcher."""

from __future__ import annotations

import logging
import os
import re
from typing import Any
from urllib.parse import urlparse

import httpx

logger = logging.getLogger(__name__)

_OWNER_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9._-]{0,99})$")
_REPO_RE = re.compile(r"^[A-Za-z0-9._-]{1,100}$")
_RETRY_STATUS_CODES = {502, 503, 504}


class GitHubRepoError(RuntimeError):
    """Base error for fetching GitHub repository metadata."""


class GitHubRepoNotFoundError(GitHubRepoError):
    """Raised when the requested GitHub repository does not exist or is private."""


class GitHubRepoRateLimitError(GitHubRepoError):
    """Raised when GitHub API rejects the request due to rate limiting."""


class GitHubRepoServiceError(GitHubRepoError):
    """Raised on network failures or unexpected GitHub API errors."""


def parse_github_repo_input(raw: str) -> tuple[str, str]:
    """Parse a GitHub URL or `owner/repo` string into `(owner, repo)`.

    Supported formats:
    - `owner/repo`
    - `github.com/owner/repo`
    - `https://github.com/owner/repo`
    - `https://github.com/owner/repo.git`
    - `https://github.com/owner/repo/tree/main`
    """
    text = (raw or "").strip()
    if not text:
        raise ValueError("请输入 GitHub 仓库地址或 owner/repo。")

    # Strip leading/trailing whitespace and optional git@github.com: prefix
    if text.startswith("git@github.com:"):
        path_part = text[len("git@github.com:") :]
    elif "://" in text:
        parsed = urlparse(text)
        host = (parsed.hostname or "").lower()
        if host not in ("github.com", "www.github.com"):
            raise ValueError("目前仅支持 GitHub 仓库链接（github.com/owner/repo）。")
        path_part = parsed.path
    elif text.lower().startswith(("github.com/", "www.github.com/")):
        parsed = urlparse(f"https://{text}")
        path_part = parsed.path
    else:
        # Remove query or fragment if pasted without scheme
        path_part = text.split("?", 1)[0].split("#", 1)[0]

    segments = [seg.strip() for seg in path_part.strip("/").split("/") if seg.strip()]
    if len(segments) < 2:
        raise ValueError(
            "仓库格式无效，请输入 owner/repo 或完整链接（如 https://github.com/owner/repo）。"
        )

    owner = segments[0]
    repo = segments[1]
    if repo.endswith(".git") and len(repo) > 4:
        repo = repo[:-4]

    if (
        owner in (".", "..")
        or repo in (".", "..")
        or not _OWNER_RE.match(owner)
        or not _REPO_RE.match(repo)
    ):
        raise ValueError(
            "仓库名称格式无效，请检查 owner 与 repo 名称是否正确。"
        )

    return owner, repo


class GitHubRepoFetcher:
    """Async client for fetching single-repository metadata from GitHub REST API."""

    def __init__(
        self,
        token: str | None = None,
        timeout: float = 15.0,
        http_client: httpx.AsyncClient | None = None,
        base_url: str = "https://api.github.com",
    ) -> None:
        self._token = token
        self._timeout = timeout
        self._http_client = http_client
        self._base_url = base_url.rstrip("/")

    def _build_headers(self) -> dict[str, str]:
        raw_token = self._token if self._token is not None else os.getenv("GITHUB_TOKEN")
        token = raw_token.strip() if raw_token and raw_token.strip() else None
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "github-trending-tracker/1.0",
        }
        if token:
            headers["Authorization"] = f"Bearer {token}"
        return headers

    async def _get_json(
        self, client: httpx.AsyncClient, headers: dict[str, str], path: str
    ) -> tuple[int, dict[str, Any] | None, httpx.Headers | None, str]:
        url = f"{self._base_url}{path}"
        last_exc: Exception | None = None
        for attempt in range(1, 3):
            try:
                resp = await client.get(url, headers=headers, follow_redirects=True)
            except httpx.TransportError as exc:
                last_exc = exc
                if attempt == 1:
                    continue
                raise GitHubRepoServiceError(
                    f"无法连接 GitHub API（{exc}），请检查网络连接后重试。"
                ) from exc

            if resp.status_code in _RETRY_STATUS_CODES and attempt == 1:
                continue

            data: dict[str, Any] | None = None
            if resp.status_code == 200:
                try:
                    parsed = resp.json()
                    if isinstance(parsed, dict):
                        data = parsed
                except ValueError:
                    data = None
            return resp.status_code, data, resp.headers, resp.text

        raise GitHubRepoServiceError(
            f"请求 GitHub API 失败：{last_exc or '未知错误'}"
        )

    async def fetch_repo(self, owner: str, repo: str) -> dict[str, Any]:
        """Fetch repository metadata and latest release tag from GitHub REST API."""
        repo_slug = f"{owner}/{repo}"
        headers = self._build_headers()
        owns_client = self._http_client is None
        client = self._http_client or httpx.AsyncClient(
            timeout=self._timeout, follow_redirects=True
        )

        try:
            status, data, resp_headers, resp_text = await self._get_json(
                client, headers, f"/repos/{repo_slug}"
            )
            if status == 404:
                raise GitHubRepoNotFoundError(
                    f"未在 GitHub 上找到仓库 {repo_slug}，请检查名称是否正确（私有仓库需配置 GITHUB_TOKEN）。"
                )
            if status in (403, 429):
                remaining = (resp_headers or {}).get("X-RateLimit-Remaining")
                if remaining == "0" or "rate limit" in resp_text.lower() or status == 429:
                    raise GitHubRepoRateLimitError(
                        "GitHub API 请求频率已达上限，请在 .env 中配置 GITHUB_TOKEN 或稍后重试。"
                    )
                raise GitHubRepoServiceError(
                    f"访问 GitHub 仓库 {repo_slug} 被拒绝（HTTP {status}），请检查仓库权限或 GITHUB_TOKEN。"
                )
            if status != 200 or data is None:
                raise GitHubRepoServiceError(
                    f"获取 GitHub 仓库 {repo_slug} 信息失败（HTTP {status}）。"
                )

            canonical_full_name = (data.get("full_name") or repo_slug).strip()
            owner_obj = data.get("owner") or {}
            canonical_owner = (
                owner_obj.get("login")
                or canonical_full_name.split("/", 1)[0]
                or owner
            )
            canonical_name = (
                data.get("name")
                or canonical_full_name.split("/", 1)[-1]
                or repo
            )

            latest_release: str | None = None
            try:
                rel_status, rel_data, _, _ = await self._get_json(
                    client, headers, f"/repos/{canonical_full_name}/releases/latest"
                )
                if rel_status == 200 and rel_data is not None:
                    tag = (rel_data.get("tag_name") or "").strip()
                    latest_release = tag or None
            except GitHubRepoServiceError:
                logger.debug("Skipping release lookup for %s", canonical_full_name)

            license_obj = data.get("license") or {}
            spdx_id = (license_obj.get("spdx_id") or "").strip()
            license_value = (
                None if not spdx_id or spdx_id == "NOASSERTION" else spdx_id
            )
            topics = [
                str(t).strip() for t in (data.get("topics") or []) if str(t).strip()
            ]

            return {
                "repo_full_name": canonical_full_name,
                "name": canonical_name,
                "owner": canonical_owner,
                "url": (data.get("html_url") or f"https://github.com/{canonical_full_name}").strip(),
                "homepage": (data.get("homepage") or "").strip() or None,
                "description": (data.get("description") or "").strip() or None,
                "language": (data.get("language") or "").strip() or None,
                "stars": int(data.get("stargazers_count") or 0),
                "forks": int(data.get("forks_count") or 0),
                "open_issues": int(data.get("open_issues_count") or 0),
                "license": license_value,
                "topics": topics,
                "repo_created_at": data.get("created_at"),
                "last_pushed_at": data.get("pushed_at"),
                "latest_release": latest_release,
                "default_branch": (data.get("default_branch") or "").strip() or "main",
            }
        finally:
            if owns_client:
                await client.aclose()
