"""GitHub REST API client for enriching trending repository metadata."""

from __future__ import annotations

import logging
import os
import time
from typing import Any, Sequence

import httpx

logger = logging.getLogger(__name__)

_RETRY_STATUS_CODES = {502, 503, 504}


class GitHubAPIClient:
    """Thin client for GitHub REST API v3 with rate-limit circuit breaker."""

    def __init__(
        self,
        token: str | None = None,
        timeout: float = 15.0,
        client: httpx.Client | None = None,
        base_url: str = "https://api.github.com",
    ) -> None:
        raw_token = token if token is not None else os.getenv("GITHUB_TOKEN")
        self.token = raw_token.strip() if raw_token and raw_token.strip() else None
        self.base_url = base_url.rstrip("/")
        self.rate_limited = False

        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "github-trending-tracker/1.0",
        }
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        self._headers = headers

        self._owns_client = client is None
        self._client = client or httpx.Client(
            base_url=self.base_url,
            headers=self._headers,
            timeout=timeout,
            follow_redirects=True,
        )

    def __enter__(self) -> "GitHubAPIClient":
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def _get_json(self, path: str) -> tuple[int, dict[str, Any] | None]:
        if self.rate_limited:
            return 429, None

        url = path if path.startswith("http") else f"{self.base_url}{path}"
        for attempt in range(1, 3):
            try:
                resp = self._client.get(url, headers=self._headers)
            except httpx.TransportError as exc:
                if attempt == 1:
                    logger.warning("Transport error requesting %s: %s; retrying", path, exc)
                    time.sleep(1.0)
                    continue
                logger.warning("Transport error requesting %s failed: %s", path, exc)
                return 0, None

            if resp.status_code in _RETRY_STATUS_CODES and attempt == 1:
                logger.warning(
                    "Transient HTTP %s requesting %s; retrying", resp.status_code, path
                )
                time.sleep(1.0)
                continue

            if resp.status_code in (403, 429):
                remaining = resp.headers.get("X-RateLimit-Remaining")
                if remaining == "0" or "rate limit" in resp.text.lower():
                    reset_ts = resp.headers.get("X-RateLimit-Reset")
                    self.rate_limited = True
                    logger.warning(
                        "GitHub API rate limit reached (HTTP %s, remaining=%s, reset=%s); "
                        "skipping remaining API enrichment calls",
                        resp.status_code,
                        remaining,
                        reset_ts,
                    )
                return resp.status_code, None

            if resp.status_code == 200:
                try:
                    data = resp.json()
                except ValueError:
                    return resp.status_code, None
                return 200, data if isinstance(data, dict) else None

            return resp.status_code, None

        return 0, None

    def fetch_repo_metadata(self, repo_full_name: str) -> dict[str, Any] | None:
        """Fetch repository metadata and latest release tag, returning None on error."""
        status, data = self._get_json(f"/repos/{repo_full_name}")
        if status != 200 or data is None:
            if not self.rate_limited:
                logger.warning(
                    "Skipping API enrichment for %s (HTTP %s)", repo_full_name, status
                )
            return None

        latest_release: str | None = None
        rel_status, rel_data = self._get_json(f"/repos/{repo_full_name}/releases/latest")
        if rel_status == 200 and rel_data is not None:
            tag = (rel_data.get("tag_name") or "").strip()
            latest_release = tag or None
        elif rel_status not in (404, 429, 0) and not self.rate_limited:
            logger.debug(
                "Could not fetch latest release for %s (HTTP %s)",
                repo_full_name,
                rel_status,
            )

        license_obj = data.get("license") or {}
        spdx_id = (license_obj.get("spdx_id") or "").strip()
        license_value = None if not spdx_id or spdx_id == "NOASSERTION" else spdx_id

        topics = [
            str(t).strip() for t in (data.get("topics") or []) if str(t).strip()
        ]

        return {
            "homepage": (data.get("homepage") or "").strip() or None,
            "description": (data.get("description") or "").strip() or None,
            "language": (data.get("language") or "").strip() or None,
            "stars": data.get("stargazers_count"),
            "forks": data.get("forks_count"),
            "open_issues": data.get("open_issues_count"),
            "license": license_value,
            "topics": topics,
            "repo_created_at": data.get("created_at"),
            "last_pushed_at": data.get("pushed_at"),
            "default_branch": (data.get("default_branch") or "").strip() or "main",
            "latest_release": latest_release,
        }

    def enrich_items(
        self, items: Sequence[dict[str, Any]]
    ) -> tuple[list[dict[str, Any]], int, int]:
        """Enrich parsed trending items with GitHub API metadata, degrading gracefully."""
        enriched: list[dict[str, Any]] = []
        enriched_count = 0
        degraded_count = 0

        for item in items:
            merged = dict(item)
            repo_full_name = merged["repo_full_name"]
            meta: dict[str, Any] | None = None
            try:
                meta = self.fetch_repo_metadata(repo_full_name)
            except Exception as exc:  # noqa: BLE001 - keep batch running on unexpected errors
                logger.warning("API enrichment failed for %s: %s", repo_full_name, exc)

            if meta is None:
                degraded_count += 1
                enriched.append(merged)
                continue

            enriched_count += 1
            for key, value in meta.items():
                if value is not None:
                    merged[key] = value
                else:
                    merged.setdefault(key, None)
            if isinstance(meta.get("stars"), int):
                merged["stars"] = meta["stars"]
                merged["stars_total"] = meta["stars"]

            enriched.append(merged)

        return enriched, enriched_count, degraded_count
