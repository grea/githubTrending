"""Fetch and parse GitHub Trending HTML pages."""

from __future__ import annotations

import logging
import re
import time
from typing import Any
from urllib.parse import quote, urlparse

import httpx
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

TRENDING_BASE_URL = "https://github.com/trending"
VALID_SINCE = ("daily", "weekly", "monthly")
DEFAULT_HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; github-trending-tracker/1.0)",
    "Accept": "text/html,application/xhtml+xml",
    "Accept-Language": "en-US,en;q=0.9",
}
_RETRY_STATUS_CODES = {502, 503, 504}
_COUNT_RE = re.compile(r"([0-9][0-9,]*(?:\.[0-9]+)?)\s*([kKmM])?")
_STARS_TODAY_RE = re.compile(
    r"([0-9][0-9,]*(?:\.[0-9]+)?\s*[kKmM]?)\s+stars?\s+(?:today|this\s+week|this\s+month)",
    re.IGNORECASE,
)


def parse_count(raw: str | None) -> int:
    """Parse GitHub count strings like '12,345', '842', '12.3k', or '1.5M'."""
    if not raw:
        return 0
    match = _COUNT_RE.search(raw.strip())
    if not match:
        return 0
    num_str = match.group(1).replace(",", "")
    suffix = (match.group(2) or "").lower()
    try:
        value = float(num_str)
    except ValueError:
        return 0
    if suffix == "k":
        value *= 1_000
    elif suffix == "m":
        value *= 1_000_000
    return int(round(value))


def build_trending_url(language: str | None = None, since: str = "daily") -> str:
    """Build the GitHub Trending URL for the given language and period."""
    since_norm = since.strip().lower()
    if since_norm not in VALID_SINCE:
        raise ValueError(
            f"Invalid since={since!r}; must be one of {', '.join(VALID_SINCE)}"
        )
    if not language or not language.strip() or language.strip().lower() == "all":
        return f"{TRENDING_BASE_URL}?since={since_norm}"
    slug = quote(language.strip().lower(), safe="")
    return f"{TRENDING_BASE_URL}/{slug}?since={since_norm}"


def fetch_trending_html(
    language: str | None = None,
    since: str = "daily",
    client: httpx.Client | None = None,
    timeout: float = 20.0,
) -> str:
    """Fetch raw HTML of the GitHub Trending page with basic retry logic."""
    url = build_trending_url(language=language, since=since)
    owns_client = client is None
    http = client or httpx.Client(
        headers=DEFAULT_HEADERS, timeout=timeout, follow_redirects=True
    )
    try:
        max_attempts = 3
        last_exc: Exception | None = None
        for attempt in range(1, max_attempts + 1):
            try:
                resp = http.get(url, headers=DEFAULT_HEADERS, follow_redirects=True)
                if resp.status_code == 200:
                    return resp.text
                if resp.status_code in _RETRY_STATUS_CODES and attempt < max_attempts:
                    logger.warning(
                        "Transient HTTP %s fetching %s (attempt %d/%d); retrying",
                        resp.status_code,
                        url,
                        attempt,
                        max_attempts,
                    )
                    time.sleep(1.0)
                    continue
                resp.raise_for_status()
            except httpx.TransportError as exc:
                last_exc = exc
                if attempt < max_attempts:
                    logger.warning(
                        "Transport error fetching %s (attempt %d/%d): %s; retrying",
                        url,
                        attempt,
                        max_attempts,
                        exc,
                    )
                    time.sleep(1.0)
                    continue
                raise RuntimeError(
                    f"Failed to fetch GitHub Trending page {url}: {exc}"
                ) from exc
        raise RuntimeError(f"Failed to fetch GitHub Trending page {url}: {last_exc}")
    finally:
        if owns_client:
            http.close()


def _extract_repo_owner_and_name(href: str | None) -> tuple[str, str] | None:
    if not href:
        return None
    path = urlparse(href).path.strip("/")
    parts = [p for p in path.split("/") if p]
    if len(parts) < 2:
        return None
    return parts[0], parts[1]


def _find_link_by_suffix(article: Any, suffixes: tuple[str, ...]) -> Any | None:
    for anchor in article.select("a[href]"):
        path = urlparse(anchor.get("href", "")).path.rstrip("/")
        if any(path.endswith(suffix) for suffix in suffixes):
            return anchor
    return None


def parse_trending_html(html: str) -> list[dict[str, Any]]:
    """Parse GitHub Trending HTML into a ranked list of repository dicts."""
    soup = BeautifulSoup(html, "html.parser")
    articles = soup.select("article.Box-row")
    if not articles:
        articles = soup.select("div.Box article")

    results: list[dict[str, Any]] = []
    seen: set[str] = set()

    for article in articles:
        repo_link = article.select_one("h2 a[href], h1.h3 a[href]")
        if repo_link is None:
            continue
        owner_name = _extract_repo_owner_and_name(repo_link.get("href"))
        if owner_name is None:
            continue
        owner, name = owner_name
        repo_full_name = f"{owner}/{name}"
        if repo_full_name in seen:
            continue
        seen.add(repo_full_name)

        desc_el = article.select_one("p")
        description: str | None = None
        if desc_el is not None:
            cleaned = " ".join(desc_el.get_text(" ", strip=True).split())
            description = cleaned or None

        lang_el = article.select_one('[itemprop="programmingLanguage"]')
        language: str | None = None
        if lang_el is not None:
            lang_text = lang_el.get_text(strip=True)
            language = lang_text or None

        stars_el = _find_link_by_suffix(article, ("/stargazers",))
        stars_total = parse_count(stars_el.get_text(" ", strip=True)) if stars_el else 0

        forks_el = _find_link_by_suffix(article, ("/forks", "/network/members"))
        forks = parse_count(forks_el.get_text(" ", strip=True)) if forks_el else None

        stars_today = 0
        today_span = article.select_one("span.d-inline-block.float-sm-right")
        if today_span is not None:
            match = _STARS_TODAY_RE.search(today_span.get_text(" ", strip=True))
            if match:
                stars_today = parse_count(match.group(1))
        if stars_today == 0:
            fallback_match = _STARS_TODAY_RE.search(article.get_text(" ", strip=True))
            if fallback_match:
                stars_today = parse_count(fallback_match.group(1))

        results.append(
            {
                "repo_full_name": repo_full_name,
                "owner": owner,
                "name": name,
                "url": f"https://github.com/{repo_full_name}",
                "description": description,
                "language": language,
                "rank": len(results) + 1,
                "stars_total": stars_total,
                "stars_today": stars_today,
                "forks": forks,
            }
        )

    return results
