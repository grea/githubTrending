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

from backend.categories import (
    cosine_similarity,
    match_star_range,
    mean_vector,
    pack_vector,
    unpack_vector,
)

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
    category TEXT,
    category_source TEXT,
    category_score REAL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS repo_embeddings (
    repo_full_name TEXT PRIMARY KEY,
    model_name TEXT NOT NULL,
    text_hash TEXT NOT NULL,
    dim INTEGER NOT NULL,
    vector_blob BLOB NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS category_prototypes (
    category_key TEXT PRIMARY KEY,
    model_name TEXT NOT NULL,
    text_hash TEXT NOT NULL,
    dim INTEGER NOT NULL,
    vector_blob BLOB NOT NULL,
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

CREATE TABLE IF NOT EXISTS custom_repos (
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
    added_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_custom_repos_added_at ON custom_repos(added_at DESC);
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


def _migrate_user_notes_schema(conn: sqlite3.Connection) -> None:
    """Idempotently add new columns to existing local user_notes.db tables."""
    cols = {
        row[1]
        for row in conn.execute("PRAGMA table_info(user_repo_meta)").fetchall()
    }
    if "category" not in cols:
        conn.execute("ALTER TABLE user_repo_meta ADD COLUMN category TEXT")
    if "category_source" not in cols:
        conn.execute("ALTER TABLE user_repo_meta ADD COLUMN category_source TEXT")
    if "category_score" not in cols:
        conn.execute("ALTER TABLE user_repo_meta ADD COLUMN category_score REAL")


def init_user_notes_db(db_path: Path | str | None = None) -> Path:
    """Create local/user_notes.db schema if it does not exist."""
    path = resolve_user_notes_db_path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=10.0)
    try:
        with conn:
            conn.executescript(USER_NOTES_SCHEMA_SQL)
            _migrate_user_notes_schema(conn)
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
        conn.executescript(USER_NOTES_SCHEMA_SQL)
        _migrate_user_notes_schema(conn)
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
        "category": None,
        "category_source": None,
        "category_score": None,
        "updated_at": None,
    }


def _row_to_user_meta(row: sqlite3.Row) -> dict[str, Any]:
    keys = row.keys()
    return {
        "repo_full_name": row["repo_full_name"],
        "status": row["status"] or "unread",
        "custom_tags": _parse_json_list(row["custom_tags"]),
        "notes_markdown": row["notes_markdown"] or "",
        "category": row["category"] if "category" in keys else None,
        "category_source": row["category_source"] if "category_source" in keys else None,
        "category_score": row["category_score"] if "category_score" in keys else None,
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
    category: str | None = None,
    category_source: str | None = None,
    category_score: float | None = None,
    notes_db_path: Path | str | None = None,
) -> dict[str, Any]:
    """Create or update local user status, tags, markdown notes, and optional category."""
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
        existing = conn.execute(
            "SELECT category, category_source, category_score FROM user_repo_meta WHERE repo_full_name = ?",
            (repo_full_name,),
        ).fetchone()

        final_cat = category if category is not None else (existing["category"] if existing else None)
        final_src = (
            category_source
            if category_source is not None
            else (
                "manual"
                if category is not None
                else (existing["category_source"] if existing else None)
            )
        )
        final_score = (
            category_score
            if category_score is not None
            else (
                None
                if category is not None and (category_source or "manual") == "manual"
                else (existing["category_score"] if existing else None)
            )
        )

        conn.execute(
            """
            INSERT INTO user_repo_meta (
                repo_full_name, status, custom_tags, notes_markdown,
                category, category_source, category_score, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(repo_full_name) DO UPDATE SET
                status = excluded.status,
                custom_tags = excluded.custom_tags,
                notes_markdown = excluded.notes_markdown,
                category = excluded.category,
                category_source = excluded.category_source,
                category_score = excluded.category_score,
                updated_at = excluded.updated_at
            """,
            (
                repo_full_name,
                status,
                tags_json,
                notes_text,
                final_cat,
                final_src,
                final_score,
                updated_at,
            ),
        )

    return {
        "repo_full_name": repo_full_name,
        "status": status,
        "custom_tags": cleaned_tags,
        "notes_markdown": notes_text,
        "category": final_cat,
        "category_source": final_src,
        "category_score": final_score,
        "updated_at": updated_at,
    }


def upsert_repo_category(
    repo_full_name: str,
    category: str,
    category_source: str,
    category_score: float | None = None,
    force: bool = False,
    notes_db_path: Path | str | None = None,
) -> dict[str, Any]:
    """Update only category fields for a repo, preserving manual overrides unless force=True."""
    updated_at = _now_iso()
    with get_user_notes_conn(notes_db_path) as conn:
        existing = conn.execute(
            "SELECT * FROM user_repo_meta WHERE repo_full_name = ?",
            (repo_full_name,),
        ).fetchone()
        if (
            existing is not None
            and not force
            and existing["category_source"] == "manual"
        ):
            return _row_to_user_meta(existing)

        if existing is None:
            conn.execute(
                """
                INSERT INTO user_repo_meta (
                    repo_full_name, status, custom_tags, notes_markdown,
                    category, category_source, category_score, updated_at
                ) VALUES (?, 'unread', '[]', '', ?, ?, ?, ?)
                """,
                (repo_full_name, category, category_source, category_score, updated_at),
            )
        else:
            conn.execute(
                """
                UPDATE user_repo_meta
                SET category = ?, category_source = ?, category_score = ?, updated_at = ?
                WHERE repo_full_name = ?
                """,
                (category, category_source, category_score, updated_at, repo_full_name),
            )

        saved = conn.execute(
            "SELECT * FROM user_repo_meta WHERE repo_full_name = ?",
            (repo_full_name,),
        ).fetchone()
        assert saved is not None
        return _row_to_user_meta(saved)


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


def get_repo_embeddings_map(
    repo_names: Sequence[str] | None = None,
    notes_db_path: Path | str | None = None,
) -> dict[str, dict[str, Any]]:
    """Fetch stored embedding records (with unpacked float vectors)."""
    path = resolve_user_notes_db_path(notes_db_path)
    if not path.is_file() or path.stat().st_size == 0:
        return {}

    with get_user_notes_conn(path) as conn:
        if repo_names is None:
            rows = conn.execute("SELECT * FROM repo_embeddings").fetchall()
        elif not repo_names:
            return {}
        else:
            placeholders = ",".join("?" for _ in repo_names)
            rows = conn.execute(
                f"SELECT * FROM repo_embeddings WHERE repo_full_name IN ({placeholders})",
                tuple(repo_names),
            ).fetchall()

    result: dict[str, dict[str, Any]] = {}
    for row in rows:
        vec = unpack_vector(row["vector_blob"], row["dim"])
        result[row["repo_full_name"]] = {
            "repo_full_name": row["repo_full_name"],
            "model_name": row["model_name"],
            "text_hash": row["text_hash"],
            "dim": row["dim"],
            "vector": vec,
            "updated_at": row["updated_at"],
        }
    return result


def upsert_repo_embedding(
    repo_full_name: str,
    model_name: str,
    text_hash: str,
    vector: Sequence[float],
    notes_db_path: Path | str | None = None,
) -> None:
    """Insert or update a repo's semantic embedding vector."""
    updated_at = _now_iso()
    blob = pack_vector(vector)
    dim = len(vector)
    with get_user_notes_conn(notes_db_path) as conn:
        conn.execute(
            """
            INSERT INTO repo_embeddings (
                repo_full_name, model_name, text_hash, dim, vector_blob, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(repo_full_name) DO UPDATE SET
                model_name = excluded.model_name,
                text_hash = excluded.text_hash,
                dim = excluded.dim,
                vector_blob = excluded.vector_blob,
                updated_at = excluded.updated_at
            """,
            (repo_full_name, model_name, text_hash, dim, blob, updated_at),
        )


def get_category_prototypes_map(
    notes_db_path: Path | str | None = None,
) -> dict[str, dict[str, Any]]:
    """Fetch cached category prototype embeddings keyed by category_key."""
    path = resolve_user_notes_db_path(notes_db_path)
    if not path.is_file() or path.stat().st_size == 0:
        return {}
    with get_user_notes_conn(path) as conn:
        rows = conn.execute("SELECT * FROM category_prototypes").fetchall()
    return {
        row["category_key"]: {
            "category_key": row["category_key"],
            "model_name": row["model_name"],
            "text_hash": row["text_hash"],
            "dim": row["dim"],
            "vector": unpack_vector(row["vector_blob"], row["dim"]),
            "updated_at": row["updated_at"],
        }
        for row in rows
    }


def upsert_category_prototype(
    category_key: str,
    model_name: str,
    text_hash: str,
    vector: Sequence[float],
    notes_db_path: Path | str | None = None,
) -> None:
    """Insert or update a category prototype embedding vector."""
    updated_at = _now_iso()
    blob = pack_vector(vector)
    dim = len(vector)
    with get_user_notes_conn(notes_db_path) as conn:
        conn.execute(
            """
            INSERT INTO category_prototypes (
                category_key, model_name, text_hash, dim, vector_blob, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(category_key) DO UPDATE SET
                model_name = excluded.model_name,
                text_hash = excluded.text_hash,
                dim = excluded.dim,
                vector_blob = excluded.vector_blob,
                updated_at = excluded.updated_at
            """,
            (category_key, model_name, text_hash, dim, blob, updated_at),
        )


def get_interest_repo_names(
    notes_db_path: Path | str | None = None,
) -> set[str]:
    """Return repo_full_names that represent the user's interests (custom repos + to_try)."""
    path = resolve_user_notes_db_path(notes_db_path)
    if not path.is_file() or path.stat().st_size == 0:
        return set()
    with get_user_notes_conn(path) as conn:
        custom_rows = conn.execute("SELECT repo_full_name FROM custom_repos").fetchall()
        to_try_rows = conn.execute(
            "SELECT repo_full_name FROM user_repo_meta WHERE status = 'to_try'"
        ).fetchall()
    return {r["repo_full_name"] for r in custom_rows} | {
        r["repo_full_name"] for r in to_try_rows
    }


def compute_interest_scores_map(
    candidate_names: Sequence[str],
    notes_db_path: Path | str | None = None,
) -> dict[str, float]:
    """Compute cosine similarity of each candidate repo against the user's interest centroid."""
    if not candidate_names:
        return {}
    interest_names = get_interest_repo_names(notes_db_path=notes_db_path)
    if not interest_names:
        return {}

    all_embeddings = get_repo_embeddings_map(notes_db_path=notes_db_path)
    if not all_embeddings:
        return {}

    interest_vecs = [
        all_embeddings[name]["vector"]
        for name in interest_names
        if name in all_embeddings and all_embeddings[name]["vector"]
    ]
    if not interest_vecs:
        return {}

    centroid = mean_vector(interest_vecs)
    if not centroid:
        return {}

    scores: dict[str, float] = {}
    for name in candidate_names:
        rec = all_embeddings.get(name)
        if rec and rec["vector"] and len(rec["vector"]) == len(centroid):
            # If the repo itself is already in interest_names, use leave-one-out centroid
            if name in interest_names and len(interest_vecs) > 1:
                others = [
                    all_embeddings[n]["vector"]
                    for n in interest_names
                    if n != name and n in all_embeddings and all_embeddings[n]["vector"]
                ]
                ref = mean_vector(others)
                scores[name] = round(cosine_similarity(rec["vector"], ref), 4) if ref else 0.0
            else:
                scores[name] = round(cosine_similarity(rec["vector"], centroid), 4)
    return scores


def list_all_known_repos(
    scope: str = "all",
    snapshot_date: str | None = None,
    trending_db_path: Path | str | None = None,
    notes_db_path: Path | str | None = None,
) -> list[dict[str, Any]]:
    """Return deduplicated repository dicts across trending.db and/or custom_repos."""
    by_name: dict[str, dict[str, Any]] = {}

    if scope in ("all", "trending"):
        with get_trending_conn(trending_db_path) as conn:
            if conn is not None:
                if snapshot_date:
                    rows = conn.execute(
                        """
                        SELECT r.*
                        FROM daily_snapshots s
                        JOIN repos r ON r.repo_full_name = s.repo_full_name
                        WHERE s.snapshot_date = ?
                        """,
                        (snapshot_date,),
                    ).fetchall()
                else:
                    rows = conn.execute("SELECT * FROM repos").fetchall()
                for row in rows:
                    d = dict(row)
                    d["topics"] = _parse_json_list(d.get("topics"))
                    d["default_branch"] = d.get("default_branch") or "main"
                    by_name[d["repo_full_name"]] = d

    if scope in ("all", "custom"):
        path = resolve_user_notes_db_path(notes_db_path)
        if path.is_file() and path.stat().st_size > 0:
            with get_user_notes_conn(path) as conn:
                rows = conn.execute("SELECT * FROM custom_repos").fetchall()
            for row in rows:
                d = _row_to_custom_repo(row)
                by_name[d["repo_full_name"]] = d

    names = list(by_name.keys())
    meta_map = get_user_meta_map(names, notes_db_path=notes_db_path)
    summary_map = get_ai_summaries_map(names, notes_db_path=notes_db_path)

    result: list[dict[str, Any]] = []
    for name, repo in by_name.items():
        result.append(
            {
                **repo,
                "user_meta": meta_map.get(name, _default_user_meta(name)),
                "ai_summary": summary_map.get(name),
            }
        )
    return result


def get_merged_trending_list(
    snapshot_date: str | None = None,
    language: str | None = None,
    status: str | None = None,
    category: str | None = None,
    star_range: str | None = None,
    sort_by: str = "rank",
    only_new: bool = False,
    q: str | None = None,
    language_filter: str = "all",
    trending_db_path: Path | str | None = None,
    notes_db_path: Path | str | None = None,
) -> dict[str, Any]:
    """Return a date's trending repos merged with local user state, AI summary, and categories."""
    with get_trending_conn(trending_db_path) as conn:
        if conn is None:
            return {
                "date": snapshot_date,
                "items": [],
                "category_counts": {},
                "db_ready": False,
            }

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
                return {
                    "date": None,
                    "items": [],
                    "category_counts": {},
                    "db_ready": True,
                }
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
    relevance_map = compute_interest_scores_map(repo_names, notes_db_path=notes_db_path)

    query_lower = q.strip().lower() if q and q.strip() else None
    norm_category = (
        category.strip()
        if category and category.strip() and category.strip().lower() != "all"
        else None
    )

    category_counts: dict[str, int] = {}
    items: list[dict[str, Any]] = []

    for row in rows:
        repo_full_name = row["repo_full_name"]
        meta = meta_map.get(repo_full_name, _default_user_meta(repo_full_name))
        summary = summary_map.get(repo_full_name)
        topics = _parse_json_list(row["topics"])

        if status and status != "all" and meta["status"] != status:
            continue
        if not match_star_range(row["stars_total"] or 0, star_range):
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

        cat_key = meta.get("category") or "unclassified"
        category_counts[cat_key] = category_counts.get(cat_key, 0) + 1

        if norm_category:
            if norm_category == "unclassified":
                if meta.get("category"):
                    continue
            elif meta.get("category") != norm_category:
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
                "category": meta.get("category"),
                "category_source": meta.get("category_source"),
                "category_score": meta.get("category_score"),
                "relevance_score": relevance_map.get(repo_full_name),
            }
        )

    if sort_by == "stars_today":
        items.sort(key=lambda x: int(x["stars_today"] or 0), reverse=True)
    elif sort_by == "stars_total":
        items.sort(key=lambda x: int(x["stars_total"] or 0), reverse=True)
    elif sort_by == "relevance":
        items.sort(
            key=lambda x: (
                x["relevance_score"] is not None,
                float(x["relevance_score"] or -1.0),
                -int(x["rank"]),
            ),
            reverse=True,
        )

    return {
        "date": target_date,
        "items": items,
        "category_counts": category_counts,
        "db_ready": True,
    }


def _row_to_custom_repo(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "repo_full_name": row["repo_full_name"],
        "name": row["name"],
        "owner": row["owner"],
        "url": row["url"],
        "homepage": row["homepage"],
        "description": row["description"],
        "language": row["language"],
        "stars": int(row["stars"] or 0),
        "forks": int(row["forks"] or 0),
        "open_issues": int(row["open_issues"] or 0),
        "license": row["license"],
        "topics": _parse_json_list(row["topics"]),
        "repo_created_at": row["repo_created_at"],
        "last_pushed_at": row["last_pushed_at"],
        "latest_release": row["latest_release"],
        "default_branch": row["default_branch"] or "main",
        "added_at": row["added_at"],
        "updated_at": row["updated_at"],
    }


def _ensure_user_notes_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(USER_NOTES_SCHEMA_SQL)


def get_custom_repo(
    repo_full_name: str,
    notes_db_path: Path | str | None = None,
) -> dict[str, Any] | None:
    """Fetch a manually tracked repository by full name (case-insensitive)."""
    path = resolve_user_notes_db_path(notes_db_path)
    if not path.is_file() or path.stat().st_size == 0:
        return None

    with get_user_notes_conn(path) as conn:
        try:
            row = conn.execute(
                """
                SELECT * FROM custom_repos
                WHERE repo_full_name = ? OR LOWER(repo_full_name) = LOWER(?)
                LIMIT 1
                """,
                (repo_full_name, repo_full_name),
            ).fetchone()
        except sqlite3.OperationalError:
            return None
        return _row_to_custom_repo(row) if row is not None else None


def upsert_custom_repo(
    repo_data: dict[str, Any],
    notes_db_path: Path | str | None = None,
) -> tuple[dict[str, Any], bool]:
    """Insert or refresh a manually tracked repository in user_notes.db.

    Returns `(repo_dict, created)` where `created` is True for a new record.
    """
    repo_full_name = repo_data["repo_full_name"].strip()
    if "/" not in repo_full_name:
        raise ValueError(f"Invalid repo_full_name: {repo_full_name!r}")

    default_owner, default_name = repo_full_name.split("/", 1)
    owner = (repo_data.get("owner") or default_owner).strip()
    name = (repo_data.get("name") or default_name).strip()
    url = (repo_data.get("url") or f"https://github.com/{repo_full_name}").strip()
    topics_list = _parse_json_list(repo_data.get("topics"))
    topics_json = json.dumps(topics_list, ensure_ascii=False)
    default_branch = (repo_data.get("default_branch") or "").strip() or "main"
    now = _now_iso()

    with get_user_notes_conn(notes_db_path) as conn:
        _ensure_user_notes_schema(conn)
        existing = conn.execute(
            """
            SELECT repo_full_name, added_at FROM custom_repos
            WHERE repo_full_name = ? OR LOWER(repo_full_name) = LOWER(?)
            LIMIT 1
            """,
            (repo_full_name, repo_full_name),
        ).fetchone()

        created = existing is None
        added_at = existing["added_at"] if existing is not None else now
        if existing is not None and existing["repo_full_name"] != repo_full_name:
            conn.execute(
                "DELETE FROM custom_repos WHERE repo_full_name = ?",
                (existing["repo_full_name"],),
            )

        conn.execute(
            """
            INSERT INTO custom_repos (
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
                added_at,
                updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(repo_full_name) DO UPDATE SET
                name = excluded.name,
                owner = excluded.owner,
                url = excluded.url,
                homepage = excluded.homepage,
                description = excluded.description,
                language = excluded.language,
                stars = excluded.stars,
                forks = excluded.forks,
                open_issues = excluded.open_issues,
                license = excluded.license,
                topics = excluded.topics,
                repo_created_at = excluded.repo_created_at,
                last_pushed_at = excluded.last_pushed_at,
                latest_release = excluded.latest_release,
                default_branch = excluded.default_branch,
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
                int(repo_data.get("stars") or 0),
                int(repo_data.get("forks") or 0),
                int(repo_data.get("open_issues") or 0),
                repo_data.get("license"),
                topics_json,
                repo_data.get("repo_created_at"),
                repo_data.get("last_pushed_at"),
                repo_data.get("latest_release"),
                default_branch,
                added_at,
                now,
            ),
        )
        saved_row = conn.execute(
            "SELECT * FROM custom_repos WHERE repo_full_name = ?",
            (repo_full_name,),
        ).fetchone()
        assert saved_row is not None
        return _row_to_custom_repo(saved_row), created


def delete_custom_repo(
    repo_full_name: str,
    notes_db_path: Path | str | None = None,
) -> bool:
    """Remove a repository from the manual custom_repos list (preserving notes & AI cache)."""
    path = resolve_user_notes_db_path(notes_db_path)
    if not path.is_file() or path.stat().st_size == 0:
        return False

    with get_user_notes_conn(path) as conn:
        try:
            cur = conn.execute(
                """
                DELETE FROM custom_repos
                WHERE repo_full_name = ? OR LOWER(repo_full_name) = LOWER(?)
                """,
                (repo_full_name, repo_full_name),
            )
        except sqlite3.OperationalError:
            return False
        return cur.rowcount > 0


def list_custom_languages(notes_db_path: Path | str | None = None) -> list[str]:
    """Return sorted distinct non-empty programming languages from custom_repos."""
    path = resolve_user_notes_db_path(notes_db_path)
    if not path.is_file() or path.stat().st_size == 0:
        return []

    with get_user_notes_conn(path) as conn:
        try:
            rows = conn.execute(
                """
                SELECT DISTINCT language
                FROM custom_repos
                WHERE language IS NOT NULL AND TRIM(language) != ''
                ORDER BY language ASC
                """
            ).fetchall()
        except sqlite3.OperationalError:
            return []
        return [row["language"] for row in rows]


def _merge_custom_repo_item(
    repo: dict[str, Any],
    meta: dict[str, Any],
    summary: dict[str, Any] | None,
    relevance_score: float | None = None,
) -> dict[str, Any]:
    ai_summary_zh = summary["ai_summary_zh"] if summary else None
    return {
        "repo_full_name": repo["repo_full_name"],
        "name": repo["name"],
        "owner": repo["owner"],
        "url": repo["url"],
        "homepage": repo["homepage"],
        "description": repo["description"],
        "language": repo["language"],
        "stars": repo["stars"],
        "forks": repo["forks"],
        "open_issues": repo["open_issues"],
        "license": repo["license"],
        "topics": repo["topics"],
        "default_branch": repo["default_branch"],
        "last_pushed_at": repo.get("last_pushed_at"),
        "added_at": repo["added_at"],
        "updated_at": repo["updated_at"],
        "status": meta["status"],
        "custom_tags": meta["custom_tags"],
        "has_notes": bool(meta["notes_markdown"].strip()),
        "ai_summary_zh": ai_summary_zh,
        "ai_summary_short": _first_sentence(ai_summary_zh),
        "has_ai_summary": summary is not None,
        "category": meta.get("category"),
        "category_source": meta.get("category_source"),
        "category_score": meta.get("category_score"),
        "relevance_score": relevance_score,
    }


def get_merged_custom_repo_item(
    repo_full_name: str,
    notes_db_path: Path | str | None = None,
) -> dict[str, Any] | None:
    """Return a single custom repo merged with user meta and AI summary."""
    repo = get_custom_repo(repo_full_name, notes_db_path=notes_db_path)
    if repo is None:
        return None
    canonical = repo["repo_full_name"]
    meta = get_user_meta(canonical, notes_db_path=notes_db_path)
    summary = get_ai_summary(canonical, notes_db_path=notes_db_path)
    rel_map = compute_interest_scores_map([canonical], notes_db_path=notes_db_path)
    return _merge_custom_repo_item(repo, meta, summary, rel_map.get(canonical))


def get_merged_custom_repos_list(
    language: str | None = None,
    status: str | None = None,
    category: str | None = None,
    star_range: str | None = None,
    sort_by: str = "added_at",
    q: str | None = None,
    notes_db_path: Path | str | None = None,
) -> dict[str, Any]:
    """Return manually added repos merged with local user meta, AI summaries, and categories."""
    path = resolve_user_notes_db_path(notes_db_path)
    if not path.is_file() or path.stat().st_size == 0:
        return {"languages": [], "items": [], "category_counts": {}}

    with get_user_notes_conn(path) as conn:
        try:
            lang_rows = conn.execute(
                """
                SELECT DISTINCT language
                FROM custom_repos
                WHERE language IS NOT NULL AND TRIM(language) != ''
                ORDER BY language ASC
                """
            ).fetchall()
            clauses: list[str] = []
            params: list[Any] = []
            if language:
                clauses.append("language = ?")
                params.append(language)
            where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
            rows = conn.execute(
                f"""
                SELECT * FROM custom_repos
                {where_sql}
                ORDER BY added_at DESC, repo_full_name ASC
                """,
                tuple(params),
            ).fetchall()
        except sqlite3.OperationalError:
            return {"languages": [], "items": [], "category_counts": {}}

    languages = [row["language"] for row in lang_rows]
    repos = [_row_to_custom_repo(row) for row in rows]
    repo_names = [r["repo_full_name"] for r in repos]
    meta_map = get_user_meta_map(repo_names, notes_db_path=notes_db_path)
    summary_map = get_ai_summaries_map(repo_names, notes_db_path=notes_db_path)
    relevance_map = compute_interest_scores_map(repo_names, notes_db_path=notes_db_path)

    query_lower = q.strip().lower() if q and q.strip() else None
    norm_category = (
        category.strip()
        if category and category.strip() and category.strip().lower() != "all"
        else None
    )

    category_counts: dict[str, int] = {}
    items: list[dict[str, Any]] = []

    for repo in repos:
        canonical = repo["repo_full_name"]
        meta = meta_map.get(canonical, _default_user_meta(canonical))
        summary = summary_map.get(canonical)

        if status and status != "all" and meta["status"] != status:
            continue
        if not match_star_range(repo["stars"], star_range):
            continue

        ai_summary_zh = summary["ai_summary_zh"] if summary else None
        if query_lower:
            haystack = " ".join(
                [
                    canonical,
                    repo["description"] or "",
                    " ".join(repo["topics"]),
                    " ".join(meta["custom_tags"]),
                    ai_summary_zh or "",
                ]
            ).lower()
            if query_lower not in haystack:
                continue

        cat_key = meta.get("category") or "unclassified"
        category_counts[cat_key] = category_counts.get(cat_key, 0) + 1

        if norm_category:
            if norm_category == "unclassified":
                if meta.get("category"):
                    continue
            elif meta.get("category") != norm_category:
                continue

        items.append(
            _merge_custom_repo_item(
                repo, meta, summary, relevance_map.get(canonical)
            )
        )

    if sort_by == "stars":
        items.sort(key=lambda x: int(x["stars"] or 0), reverse=True)
    elif sort_by == "forks":
        items.sort(key=lambda x: int(x["forks"] or 0), reverse=True)
    elif sort_by == "last_pushed_at":
        items.sort(key=lambda x: x.get("last_pushed_at") or "", reverse=True)
    elif sort_by == "relevance":
        items.sort(
            key=lambda x: (
                x["relevance_score"] is not None,
                float(x["relevance_score"] or -1.0),
            ),
            reverse=True,
        )

    return {"languages": languages, "items": items, "category_counts": category_counts}


def get_merged_repo_detail(
    repo_full_name: str,
    language_filter: str = "all",
    trending_db_path: Path | str | None = None,
    notes_db_path: Path | str | None = None,
) -> dict[str, Any] | None:
    """Return full repo metadata, ranking stats, snapshots, user meta, and AI summary.

    Supports both repositories from trending.db and manually added custom_repos
    in local/user_notes.db.
    """
    trending_repo_row: sqlite3.Row | None = None
    snapshot_rows: list[sqlite3.Row] = []

    with get_trending_conn(trending_db_path) as conn:
        if conn is not None:
            trending_repo_row = conn.execute(
                """
                SELECT * FROM repos
                WHERE repo_full_name = ? OR LOWER(repo_full_name) = LOWER(?)
                LIMIT 1
                """,
                (repo_full_name, repo_full_name),
            ).fetchone()
            if trending_repo_row is not None:
                snapshot_rows = conn.execute(
                    """
                    SELECT snapshot_date, rank, stars_total, stars_today, language_filter
                    FROM daily_snapshots
                    WHERE repo_full_name = ? AND language_filter = ?
                    ORDER BY snapshot_date ASC
                    """,
                    (trending_repo_row["repo_full_name"], language_filter),
                ).fetchall()

    custom_repo = get_custom_repo(repo_full_name, notes_db_path=notes_db_path)

    if trending_repo_row is None and custom_repo is None:
        return None

    if trending_repo_row is not None:
        repo_dict = dict(trending_repo_row)
        repo_dict["topics"] = _parse_json_list(repo_dict.get("topics"))
        repo_dict["default_branch"] = repo_dict.get("default_branch") or "main"
        if custom_repo is not None and (
            custom_repo["updated_at"] > (repo_dict.get("updated_at") or "")
        ):
            for field in (
                "homepage",
                "description",
                "language",
                "stars",
                "forks",
                "open_issues",
                "license",
                "topics",
                "repo_created_at",
                "last_pushed_at",
                "latest_release",
                "default_branch",
                "updated_at",
            ):
                if custom_repo.get(field) is not None:
                    repo_dict[field] = custom_repo[field]
    else:
        assert custom_repo is not None
        added_date = custom_repo["added_at"][:10]
        repo_dict = {
            "repo_full_name": custom_repo["repo_full_name"],
            "name": custom_repo["name"],
            "owner": custom_repo["owner"],
            "url": custom_repo["url"],
            "homepage": custom_repo["homepage"],
            "description": custom_repo["description"],
            "language": custom_repo["language"],
            "stars": custom_repo["stars"],
            "forks": custom_repo["forks"],
            "open_issues": custom_repo["open_issues"],
            "license": custom_repo["license"],
            "topics": custom_repo["topics"],
            "repo_created_at": custom_repo["repo_created_at"],
            "last_pushed_at": custom_repo["last_pushed_at"],
            "latest_release": custom_repo["latest_release"],
            "default_branch": custom_repo["default_branch"],
            "first_seen_date": added_date,
            "last_seen_date": added_date,
            "updated_at": custom_repo["updated_at"],
        }

    canonical_name = repo_dict["repo_full_name"]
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
        "user_meta": get_user_meta(canonical_name, notes_db_path=notes_db_path),
        "ai_summary": get_ai_summary(canonical_name, notes_db_path=notes_db_path),
        "is_custom": custom_repo is not None,
        "added_at": custom_repo["added_at"] if custom_repo is not None else None,
    }
