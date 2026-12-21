"""Dual-SQLite database access layer for the FastAPI backend.

- data/trending.db: read-only, short-lived URI connections (`?mode=ro`).
- local/user_notes.db: read-write local database for user notes and AI caches.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator, Sequence
from zoneinfo import ZoneInfo

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_TRENDING_DB_PATH = PROJECT_ROOT / "data" / "trending.db"
DEFAULT_USER_NOTES_DB_PATH = PROJECT_ROOT / "local" / "user_notes.db"
DEFAULT_TIMEZONE = "Asia/Shanghai"

VALID_STATUSES = ("unread", "read", "to_try", "archived")

USER_NOTES_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS user_repo_meta (
    repo_full_name TEXT PRIMARY KEY,
    status TEXT NOT NULL DEFAULT 'unread',
    custom_tags TEXT DEFAULT '[]',
    notes_markdown TEXT DEFAULT '',
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS repo_ai_summaries (
    repo_full_name TEXT PRIMARY KEY,
    ai_summary_zh TEXT NOT NULL,
    ai_features TEXT DEFAULT '[]',
    ai_tech_stack TEXT,
    model_name TEXT,
    generated_at TEXT NOT NULL
);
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


def resolve_user_notes_db_path(db_path: Path | str | None = None) -> Path:
    """Resolve the path to local user_notes.db from argument, env var, or default."""
    if db_path is not None:
        return Path(db_path)
    env_path = os.getenv("USER_NOTES_DB_PATH")
    if env_path:
        path = Path(env_path)
        return path if path.is_absolute() else PROJECT_ROOT / path
    return DEFAULT_USER_NOTES_DB_PATH


def _now_iso() -> str:
    tz_name = os.getenv("TZ") or DEFAULT_TIMEZONE
    return datetime.now(ZoneInfo(tz_name)).isoformat(timespec="seconds")


def trending_db_exists(db_path: Path | str | None = None) -> bool:
    """Return True if trending.db exists and is non-empty."""
    path = resolve_trending_db_path(db_path)
    return path.is_file() and path.stat().st_size > 0


@contextmanager
def get_trending_conn(
    db_path: Path | str | None = None,
) -> Iterator[sqlite3.Connection | None]:
    """Yield a short-lived read-only connection to trending.db, or None if missing."""
    path = resolve_trending_db_path(db_path)
    if not trending_db_exists(path):
        yield None
        return

    uri = f"{path.resolve().as_uri()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True, timeout=5.0)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()


def init_user_notes_db(db_path: Path | str | None = None) -> Path:
    """Create local/user_notes.db schema if it does not exist."""
    path = resolve_user_notes_db_path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=10.0)
    try:
        with conn:
            conn.executescript(USER_NOTES_SCHEMA_SQL)
    finally:
        conn.close()
    return path


@contextmanager
def get_user_notes_conn(
    db_path: Path | str | None = None,
) -> Iterator[sqlite3.Connection]:
    """Yield a read-write connection to local/user_notes.db with auto-init."""
    path = resolve_user_notes_db_path(db_path)
    if not path.is_file() or path.stat().st_size == 0:
        init_user_notes_db(path)

    conn = sqlite3.connect(str(path), timeout=10.0)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _parse_json_list(raw: Any) -> list[str]:
    if not raw:
        return []
    if isinstance(raw, list):
        return [str(x) for x in raw]
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, list):
                return [str(x) for x in parsed]
        except json.JSONDecodeError:
            return []
    return []


def _default_user_meta(repo_full_name: str) -> dict[str, Any]:
    return {
        "repo_full_name": repo_full_name,
        "status": "unread",
        "custom_tags": [],
        "notes_markdown": "",
        "updated_at": None,
    }


def _row_to_user_meta(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "repo_full_name": row["repo_full_name"],
        "status": row["status"] or "unread",
        "custom_tags": _parse_json_list(row["custom_tags"]),
        "notes_markdown": row["notes_markdown"] or "",
        "updated_at": row["updated_at"],
    }


def _row_to_ai_summary(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "repo_full_name": row["repo_full_name"],
        "ai_summary_zh": row["ai_summary_zh"],
        "ai_features": _parse_json_list(row["ai_features"]),
        "ai_tech_stack": row["ai_tech_stack"],
        "model_name": row["model_name"],
        "generated_at": row["generated_at"],
    }


def _first_sentence(text: str | None) -> str | None:
    if not text:
        return None
    stripped = text.strip()
    if not stripped:
        return None
    match = re.split(r"(?<=[。！？])|(?<=[.!?])\s+", stripped, maxsplit=1)
    return match[0].strip() if match else stripped


def list_snapshot_dates(
    language_filter: str = "all",
    trending_db_path: Path | str | None = None,
) -> list[str]:
    """Return available snapshot dates in descending order."""
    with get_trending_conn(trending_db_path) as conn:
        if conn is None:
            return []
        rows = conn.execute(
            """
            SELECT DISTINCT snapshot_date
            FROM daily_snapshots
            WHERE language_filter = ?
            ORDER BY snapshot_date DESC
            """,
            (language_filter,),
        ).fetchall()
        return [row["snapshot_date"] for row in rows]


def list_languages(trending_db_path: Path | str | None = None) -> list[str]:
    """Return sorted distinct non-empty programming languages from repos."""
    with get_trending_conn(trending_db_path) as conn:
        if conn is None:
            return []
        rows = conn.execute(
            """
            SELECT DISTINCT language
            FROM repos
            WHERE language IS NOT NULL AND TRIM(language) != ''
            ORDER BY language ASC
            """
        ).fetchall()
        return [row["language"] for row in rows]


def get_user_meta(
    repo_full_name: str,
    notes_db_path: Path | str | None = None,
) -> dict[str, Any]:
    """Fetch user metadata for a repo, defaulting unrecorded repos to unread."""
    meta_map = get_user_meta_map([repo_full_name], notes_db_path=notes_db_path)
    return meta_map.get(repo_full_name, _default_user_meta(repo_full_name))


def get_user_meta_map(
    repo_names: Sequence[str],
    notes_db_path: Path | str | None = None,
) -> dict[str, dict[str, Any]]:
    """Fetch user metadata for multiple repos keyed by repo_full_name."""
    if not repo_names:
        return {}
    path = resolve_user_notes_db_path(notes_db_path)
    if not path.is_file() or path.stat().st_size == 0:
        return {}

    placeholders = ",".join("?" for _ in repo_names)
    with get_user_notes_conn(path) as conn:
        rows = conn.execute(
            f"SELECT * FROM user_repo_meta WHERE repo_full_name IN ({placeholders})",
            tuple(repo_names),
        ).fetchall()
        return {row["repo_full_name"]: _row_to_user_meta(row) for row in rows}


def upsert_user_meta(
    repo_full_name: str,
    status: str = "unread",
    custom_tags: Sequence[str] | None = None,
    notes_markdown: str = "",
    notes_db_path: Path | str | None = None,
) -> dict[str, Any]:
    """Create or update local user status, tags, and markdown notes."""
    if status not in VALID_STATUSES:
        raise ValueError(
            f"Invalid status {status!r}; must be one of {', '.join(VALID_STATUSES)}"
        )

    cleaned_tags: list[str] = []
    seen: set[str] = set()
    for tag in custom_tags or []:
        t = str(tag).strip()
        if t and t not in seen:
            cleaned_tags.append(t)
            seen.add(t)

    updated_at = _now_iso()
    tags_json = json.dumps(cleaned_tags, ensure_ascii=False)
    notes_text = notes_markdown or ""

    with get_user_notes_conn(notes_db_path) as conn:
        conn.execute(
            """
            INSERT INTO user_repo_meta (
                repo_full_name, status, custom_tags, notes_markdown, updated_at
            ) VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(repo_full_name) DO UPDATE SET
                status = excluded.status,
                custom_tags = excluded.custom_tags,
                notes_markdown = excluded.notes_markdown,
                updated_at = excluded.updated_at
            """,
            (repo_full_name, status, tags_json, notes_text, updated_at),
        )

    return {
        "repo_full_name": repo_full_name,
        "status": status,
        "custom_tags": cleaned_tags,
        "notes_markdown": notes_text,
        "updated_at": updated_at,
    }


def get_ai_summary(
    repo_full_name: str,
    notes_db_path: Path | str | None = None,
) -> dict[str, Any] | None:
    """Fetch cached AI summary for a single repo, if present."""
    summary_map = get_ai_summaries_map([repo_full_name], notes_db_path=notes_db_path)
    return summary_map.get(repo_full_name)


def get_ai_summaries_map(
    repo_names: Sequence[str],
    notes_db_path: Path | str | None = None,
) -> dict[str, dict[str, Any]]:
    """Fetch cached AI summaries for multiple repos keyed by repo_full_name."""
    if not repo_names:
        return {}
    path = resolve_user_notes_db_path(notes_db_path)
    if not path.is_file() or path.stat().st_size == 0:
        return {}

    placeholders = ",".join("?" for _ in repo_names)
    with get_user_notes_conn(path) as conn:
        rows = conn.execute(
            f"SELECT * FROM repo_ai_summaries WHERE repo_full_name IN ({placeholders})",
            tuple(repo_names),
        ).fetchall()
        return {row["repo_full_name"]: _row_to_ai_summary(row) for row in rows}


def upsert_ai_summary(
    repo_full_name: str,
    ai_summary_zh: str,
    ai_features: Sequence[str] | None = None,
    ai_tech_stack: str | None = None,
    model_name: str | None = None,
    notes_db_path: Path | str | None = None,
) -> dict[str, Any]:
    """Create or replace a locally cached AI summary in user_notes.db."""
    features_list = [str(f).strip() for f in (ai_features or []) if str(f).strip()]
    features_json = json.dumps(features_list, ensure_ascii=False)
    generated_at = _now_iso()

    with get_user_notes_conn(notes_db_path) as conn:
        conn.execute(
            """
            INSERT INTO repo_ai_summaries (
                repo_full_name,
                ai_summary_zh,
                ai_features,
                ai_tech_stack,
                model_name,
                generated_at
            ) VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(repo_full_name) DO UPDATE SET
                ai_summary_zh = excluded.ai_summary_zh,
                ai_features = excluded.ai_features,
                ai_tech_stack = excluded.ai_tech_stack,
                model_name = excluded.model_name,
                generated_at = excluded.generated_at
            """,
            (
                repo_full_name,
                ai_summary_zh.strip(),
                features_json,
                ai_tech_stack,
                model_name,
                generated_at,
            ),
        )

    return {
        "repo_full_name": repo_full_name,
        "ai_summary_zh": ai_summary_zh.strip(),
        "ai_features": features_list,
        "ai_tech_stack": ai_tech_stack,
        "model_name": model_name,
        "generated_at": generated_at,
    }


def get_merged_trending_list(
    snapshot_date: str | None = None,
    language: str | None = None,
    status: str | None = None,
    only_new: bool = False,
    q: str | None = None,
    language_filter: str = "all",
    trending_db_path: Path | str | None = None,
    notes_db_path: Path | str | None = None,
) -> dict[str, Any]:
    """Return a date's trending repos merged with local user state and AI summary."""
    with get_trending_conn(trending_db_path) as conn:
        if conn is None:
            return {"date": snapshot_date, "items": [], "db_ready": False}

        target_date = snapshot_date
        if not target_date:
            latest = conn.execute(
                """
                SELECT snapshot_date
                FROM daily_snapshots
                WHERE language_filter = ?
                ORDER BY snapshot_date DESC
                LIMIT 1
                """,
                (language_filter,),
            ).fetchone()
            if latest is None:
                return {"date": None, "items": [], "db_ready": True}
            target_date = latest["snapshot_date"]

        clauses = ["s.snapshot_date = ?", "s.language_filter = ?"]
        params: list[Any] = [target_date, language_filter]

        if language:
            clauses.append("r.language = ?")
            params.append(language)
        if only_new:
            clauses.append("r.first_seen_date = s.snapshot_date")

        where_sql = " AND ".join(clauses)
        rows = conn.execute(
            f"""
            SELECT
                s.snapshot_date,
                s.rank,
                s.stars_total,
                s.stars_today,
                s.language_filter,
                r.repo_full_name,
                r.name,
                r.owner,
                r.url,
                r.homepage,
                r.description,
                r.language,
                r.stars,
                r.forks,
                r.open_issues,
                r.license,
                r.topics,
                r.default_branch,
                r.first_seen_date,
                r.last_seen_date
            FROM daily_snapshots s
            JOIN repos r ON r.repo_full_name = s.repo_full_name
            WHERE {where_sql}
            ORDER BY s.rank ASC
            """,
            tuple(params),
        ).fetchall()

    repo_names = [row["repo_full_name"] for row in rows]
    meta_map = get_user_meta_map(repo_names, notes_db_path=notes_db_path)
    summary_map = get_ai_summaries_map(repo_names, notes_db_path=notes_db_path)

    query_lower = q.strip().lower() if q and q.strip() else None
    items: list[dict[str, Any]] = []

    for row in rows:
        repo_full_name = row["repo_full_name"]
        meta = meta_map.get(repo_full_name, _default_user_meta(repo_full_name))
        summary = summary_map.get(repo_full_name)
        topics = _parse_json_list(row["topics"])

        if status and status != "all" and meta["status"] != status:
            continue

        ai_summary_zh = summary["ai_summary_zh"] if summary else None
        if query_lower:
            haystack = " ".join(
                [
                    repo_full_name,
                    row["description"] or "",
                    " ".join(topics),
                    " ".join(meta["custom_tags"]),
                    ai_summary_zh or "",
                ]
            ).lower()
            if query_lower not in haystack:
                continue

        items.append(
            {
                "repo_full_name": repo_full_name,
                "name": row["name"],
                "owner": row["owner"],
                "url": row["url"],
                "homepage": row["homepage"],
                "description": row["description"],
                "language": row["language"],
                "rank": row["rank"],
                "stars_total": row["stars_total"],
                "stars_today": row["stars_today"],
                "forks": row["forks"],
                "open_issues": row["open_issues"],
                "license": row["license"],
                "topics": topics,
                "default_branch": row["default_branch"] or "main",
                "first_seen_date": row["first_seen_date"],
                "last_seen_date": row["last_seen_date"],
                "snapshot_date": row["snapshot_date"],
                "is_new": row["first_seen_date"] == row["snapshot_date"],
                "status": meta["status"],
                "custom_tags": meta["custom_tags"],
                "has_notes": bool(meta["notes_markdown"].strip()),
                "ai_summary_zh": ai_summary_zh,
                "ai_summary_short": _first_sentence(ai_summary_zh),
                "has_ai_summary": summary is not None,
            }
        )

    return {"date": target_date, "items": items, "db_ready": True}


def get_merged_repo_detail(
    repo_full_name: str,
    language_filter: str = "all",
    trending_db_path: Path | str | None = None,
    notes_db_path: Path | str | None = None,
) -> dict[str, Any] | None:
    """Return full repo metadata, ranking stats, snapshots, user meta, and AI summary."""
    with get_trending_conn(trending_db_path) as conn:
        if conn is None:
            return None

        repo_row = conn.execute(
            "SELECT * FROM repos WHERE repo_full_name = ?",
            (repo_full_name,),
        ).fetchone()
        if repo_row is None:
            return None

        snapshot_rows = conn.execute(
            """
            SELECT snapshot_date, rank, stars_total, stars_today, language_filter
            FROM daily_snapshots
            WHERE repo_full_name = ? AND language_filter = ?
            ORDER BY snapshot_date ASC
            """,
            (repo_full_name, language_filter),
        ).fetchall()

    repo_dict = dict(repo_row)
    repo_dict["topics"] = _parse_json_list(repo_dict.get("topics"))
    repo_dict["default_branch"] = repo_dict.get("default_branch") or "main"

    snapshots = [dict(s) for s in snapshot_rows]
    total_days = len(snapshots)
    best_rank = min((s["rank"] for s in snapshots), default=None)

    return {
        "repo": repo_dict,
        "stats": {
            "first_seen_date": repo_dict["first_seen_date"],
            "total_days": total_days,
            "best_rank": best_rank,
        },
        "snapshots": snapshots,
        "user_meta": get_user_meta(repo_full_name, notes_db_path=notes_db_path),
        "ai_summary": get_ai_summary(repo_full_name, notes_db_path=notes_db_path),
    }
