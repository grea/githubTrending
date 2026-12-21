"""CLI entry point for scraping GitHub Trending into data/trending.db."""

from __future__ import annotations

import argparse
import logging
from pathlib import Path
from typing import Any, Sequence

import httpx
from dotenv import load_dotenv

from scraper.db import (
    PROJECT_ROOT,
    resolve_trending_db_path,
    save_scraped_items,
    today_date_str,
)
from scraper.github_api import GitHubAPIClient
from scraper.trending_parser import VALID_SINCE, fetch_trending_html, parse_trending_html

logger = logging.getLogger(__name__)


def _load_env() -> None:
    env_file = PROJECT_ROOT / ".env"
    if env_file.is_file():
        load_dotenv(env_file, override=False)


def run_scraper(
    since: str = "daily",
    language: str | None = None,
    snapshot_date: str | None = None,
    db_path: Path | str | None = None,
    skip_api: bool = False,
    limit: int | None = None,
    http_client: httpx.Client | None = None,
    api_client: GitHubAPIClient | None = None,
) -> dict[str, Any]:
    """Fetch GitHub Trending, optionally enrich via REST API, and persist snapshots."""
    _load_env()

    language_filter = (
        language.strip().lower()
        if language and language.strip() and language.strip().lower() != "all"
        else "all"
    )
    target_date = snapshot_date or today_date_str()

    logger.info(
        "Fetching GitHub Trending (since=%s, language_filter=%s, date=%s)",
        since,
        language_filter,
        target_date,
    )
    html = fetch_trending_html(language=language, since=since, client=http_client)
    items = parse_trending_html(html)
    if not items:
        raise RuntimeError("Parsed 0 repositories from GitHub Trending HTML")

    if limit is not None and limit > 0:
        items = items[:limit]

    if skip_api:
        logger.info("Skipping GitHub REST API enrichment (--skip-api)")
        enriched_items = items
        enriched_count = 0
        degraded_count = len(items)
    elif api_client is not None:
        enriched_items, enriched_count, degraded_count = api_client.enrich_items(items)
    else:
        with GitHubAPIClient() as client:
            enriched_items, enriched_count, degraded_count = client.enrich_items(items)

    saved_count = save_scraped_items(
        enriched_items,
        snapshot_date=target_date,
        language_filter=language_filter,
        db_path=db_path,
    )
    resolved_db = str(resolve_trending_db_path(db_path))
    logger.info(
        "Saved %d snapshots to %s (date=%s, enriched=%d, degraded=%d)",
        saved_count,
        resolved_db,
        target_date,
        enriched_count,
        degraded_count,
    )
    return {
        "snapshot_date": target_date,
        "language_filter": language_filter,
        "saved_count": saved_count,
        "enriched_count": enriched_count,
        "degraded_count": degraded_count,
        "db_path": resolved_db,
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Scrape GitHub Trending and store snapshots in data/trending.db"
    )
    parser.add_argument(
        "--since",
        choices=VALID_SINCE,
        default="daily",
        help="Trending time window (default: daily)",
    )
    parser.add_argument(
        "--language",
        default=None,
        help="Optional language filter slug (default: global all-languages board)",
    )
    parser.add_argument(
        "--date",
        dest="snapshot_date",
        default=None,
        help="Override snapshot date YYYY-MM-DD (default: today in Asia/Shanghai)",
    )
    parser.add_argument(
        "--db-path",
        default=None,
        help="Override path to trending.db",
    )
    parser.add_argument(
        "--skip-api",
        action="store_true",
        help="Skip GitHub REST API metadata enrichment",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Limit number of scraped repositories saved (useful for debugging)",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
    )
    args = _build_parser().parse_args(argv)
    run_scraper(
        since=args.since,
        language=args.language,
        snapshot_date=args.snapshot_date,
        db_path=args.db_path,
        skip_api=args.skip_api,
        limit=args.limit,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
