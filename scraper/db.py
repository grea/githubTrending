"""Write-layer database helpers for the cloud-synced trending.db SQLite file."""

from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any, Sequence
from zoneinfo import ZoneInfo

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_TRENDING_DB_PATH = PROJECT_ROOT / "data" / "trending.db"
DEFAULT_TIMEZONE = "Asia/Shanghai"

TRENDING_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS repos (
    repo_full_name TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    owner TEXT NOT NULL,
    url TEXT NOT NULL,
    homepage TEXT,
    description TEXT,
    language TEXT,
    stars INTEGER DEFAULT 0,
    forks INTEGER DEFAULT 0,
    open_issues INTEGER DEFAULT 0,
    license TEXT,
    topics TEXT DEFAULT '[]',
    repo_created_at TEXT,
    last_pushed_at TEXT,
    latest_release TEXT,
    default_branch TEXT DEFAULT 'main',
    first_seen_date TEXT NOT NULL,
    last_seen_date TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS daily_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    snapshot_date TEXT NOT NULL,
    repo_full_name TEXT NOT NULL,
    rank INTEGER NOT NULL,
    stars_total INTEGER NOT NULL,
    stars_today INTEGER NOT NULL,
    language_filter TEXT DEFAULT 'all',
    FOREIGN KEY (repo_full_name) REFERENCES repos(repo_full_name),
    UNIQUE(snapshot_date, repo_full_name, language_filter)
);

CREATE INDEX IF NOT EXISTS idx_snapshots_date ON daily_snapshots(snapshot_date);
CREATE INDEX IF NOT EXISTS idx_snapshots_repo ON daily_snapshots(repo_full_name);
"""


def resolve_trending_db_path(db_path: Path | str | None = None) -> Path:
    """Resolve the path to trending.db from argument, env var, or default."""
    if db_path is not None:
        return Path(db_path)
    env_path = os.getenv("TRENDING_DB_PATH")
    if env_path:
        path = Path(env_path)
        return path if path.is_absolute() else PROJECT_ROOT / path
    return DEFAULT_TRENDING_DB_PATH


def _get_timezone(tz_name: str | None = None) -> ZoneInfo:
    name = tz_name or os.getenv("TZ") or DEFAULT_TIMEZONE
    return ZoneInfo(name)


def now_iso(tz_name: str | None = None) -> str:
    """Return current timestamp in ISO 8601 format using configured timezone."""
    return datetime.now(_get_timezone(tz_name)).isoformat(timespec="seconds")


def today_date_str(tz_name: str | None = None) -> str:
    """Return current date string (YYYY-MM-DD) using configured timezone."""
    return datetime.now(_get_timezone(tz_name)).strftime("%Y-%m-%d")


def get_connection(db_path: Path | str | None = None) -> sqlite3.Connection:
    """Open a write connection to trending.db with DELETE journal mode."""
    path = resolve_trending_db_path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=DELETE;")
    conn.execute("PRAGMA synchronous=FULL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    return conn


def init_trending_db(db_path: Path | str | None = None) -> Path:
    """Create trending.db schema and indexes if they do not exist."""
    path = resolve_trending_db_path(db_path)
    conn = get_connection(path)
    try:
        with conn:
            conn.executescript(TRENDING_SCHEMA_SQL)
        # executescript commits pending transactions; ensure DELETE mode persists.
        conn.execute("PRAGMA journal_mode=DELETE;")
    finally:
        conn.close()
    return path


def _serialize_topics(topics: Any) -> str:
    if topics is None:
        return "[]"
    if isinstance(topics, str):
        try:
            parsed = json.loads(topics)
            if isinstance(parsed, list):
                return json.dumps(parsed, ensure_ascii=False)
        except json.JSONDecodeError:
            pass
        return "[]"
    return json.dumps(list(topics), ensure_ascii=False)


def upsert_repo(
    conn: sqlite3.Connection,
    repo_data: dict[str, Any],
    seen_date: str,
    updated_at: str | None = None,
) -> None:
    """Insert or update a repository record while preserving prior enriched fields."""
    repo_full_name = repo_data["repo_full_name"].strip()
    if "/" not in repo_full_name:
        raise ValueError(f"Invalid repo_full_name: {repo_full_name!r}")

    default_owner, default_name = repo_full_name.split("/", 1)
    owner = repo_data.get("owner") or default_owner
    name = repo_data.get("name") or default_name
    url = repo_data.get("url") or f"https://github.com/{repo_full_name}"
    ts = updated_at or now_iso()

    stars_raw = repo_data.get("stars")
    forks_raw = repo_data.get("forks")
    open_issues_raw = repo_data.get("open_issues")
    default_branch_raw = repo_data.get("default_branch")
    default_branch_insert = (
        default_branch_raw.strip() if isinstance(default_branch_raw, str) and default_branch_raw.strip() else "main"
    )
    default_branch_provided = (
        default_branch_raw.strip() if isinstance(default_branch_raw, str) and default_branch_raw.strip() else None
    )

    topics_json = _serialize_topics(repo_data.get("topics"))
    has_topics = repo_data.get("topics") is not None and topics_json != "[]"

    conn.execute(
        """
        INSERT INTO repos (
            repo_full_name,
            name,
            owner,
            url,
            homepage,
            description,
            language,
            stars,
            forks,
            open_issues,
            license,
            topics,
            repo_created_at,
            last_pushed_at,
            latest_release,
            default_branch,
            first_seen_date,
            last_seen_date,
            updated_at
        ) VALUES (
            ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
        )
        ON CONFLICT(repo_full_name) DO UPDATE SET
            name = excluded.name,
            owner = excluded.owner,
            url = excluded.url,
            homepage = COALESCE(excluded.homepage, repos.homepage),
            description = COALESCE(excluded.description, repos.description),
            language = COALESCE(excluded.language, repos.language),
            stars = CASE WHEN ? IS NOT NULL THEN excluded.stars ELSE repos.stars END,
            forks = CASE WHEN ? IS NOT NULL THEN excluded.forks ELSE repos.forks END,
            open_issues = CASE WHEN ? IS NOT NULL THEN excluded.open_issues ELSE repos.open_issues END,
            license = COALESCE(excluded.license, repos.license),
            topics = CASE WHEN ? THEN excluded.topics ELSE repos.topics END,
            repo_created_at = COALESCE(excluded.repo_created_at, repos.repo_created_at),
            last_pushed_at = COALESCE(excluded.last_pushed_at, repos.last_pushed_at),
            latest_release = COALESCE(excluded.latest_release, repos.latest_release),
            default_branch = CASE WHEN ? IS NOT NULL THEN excluded.default_branch ELSE repos.default_branch END,
            first_seen_date = MIN(repos.first_seen_date, excluded.first_seen_date),
            last_seen_date = MAX(repos.last_seen_date, excluded.last_seen_date),
            updated_at = excluded.updated_at
        """,
        (
            repo_full_name,
            name,
            owner,
            url,
            repo_data.get("homepage"),
            repo_data.get("description"),
            repo_data.get("language"),
            int(stars_raw) if stars_raw is not None else 0,
            int(forks_raw) if forks_raw is not None else 0,
            int(open_issues_raw) if open_issues_raw is not None else 0,
            repo_data.get("license"),
            topics_json,
            repo_data.get("repo_created_at"),
            repo_data.get("last_pushed_at"),
            repo_data.get("latest_release"),
            default_branch_insert,
            seen_date,
            seen_date,
            ts,
            stars_raw,
            forks_raw,
            open_issues_raw,
            1 if has_topics else 0,
            default_branch_provided,
        ),
    )


def upsert_daily_snapshot(
    conn: sqlite3.Connection,
    snapshot_data: dict[str, Any],
) -> None:
    """Insert or update a daily trending snapshot without duplicating rows."""
    conn.execute(
        """
        INSERT INTO daily_snapshots (
            snapshot_date,
            repo_full_name,
            rank,
            stars_total,
            stars_today,
            language_filter
        ) VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(snapshot_date, repo_full_name, language_filter) DO UPDATE SET
            rank = excluded.rank,
            stars_total = excluded.stars_total,
            stars_today = excluded.stars_today
        """,
        (
            snapshot_data["snapshot_date"],
            snapshot_data["repo_full_name"].strip(),
            int(snapshot_data["rank"]),
            int(snapshot_data["stars_total"]),
            int(snapshot_data["stars_today"]),
            snapshot_data.get("language_filter") or "all",
        ),
    )


def save_scraped_items(
    items: Sequence[dict[str, Any]],
    snapshot_date: str | None = None,
    language_filter: str = "all",
    db_path: Path | str | None = None,
) -> int:
    """Persist scraped repo metadata and daily snapshots in a single transaction."""
    target_date = snapshot_date or today_date_str()
    ts = now_iso()
    path = init_trending_db(db_path)

    conn = get_connection(path)
    try:
        with conn:
            for idx, item in enumerate(items, start=1):
                repo_full_name = item["repo_full_name"].strip()
                stars_total = item.get("stars_total")
                if stars_total is None:
                    stars_total = item.get("stars", 0)

                repo_payload = dict(item)
                repo_payload["repo_full_name"] = repo_full_name
                if "stars" not in repo_payload and stars_total is not None:
                    repo_payload["stars"] = int(stars_total)
                if "default_branch" not in repo_payload:
                    repo_payload["default_branch"] = None

                upsert_repo(conn, repo_payload, seen_date=target_date, updated_at=ts)
                upsert_daily_snapshot(
                    conn,
                    {
                        "snapshot_date": target_date,
                        "repo_full_name": repo_full_name,
                        "rank": item.get("rank", idx),
                        "stars_total": int(stars_total or 0),
                        "stars_today": int(item.get("stars_today", 0) or 0),
                        "language_filter": item.get("language_filter") or language_filter,
                    },
                )
        return len(items)
    finally:
        conn.close()
