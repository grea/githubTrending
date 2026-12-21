"""Phase 1 unit tests for dual-SQLite database layer and .gitignore rules."""

from __future__ import annotations

import sqlite3
import subprocess
import tempfile
import unittest
from pathlib import Path

from backend import db as backend_db
from scraper import db as scraper_db

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class TestPhase1DatabaseLayer(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmp_dir.name)
        self.trending_db = self.tmp_path / "trending.db"
        self.notes_db = self.tmp_path / "user_notes.db"

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def test_journal_mode_delete_and_idempotent_snapshots(self) -> None:
        day1_items = [
            {
                "repo_full_name": "acme/alpha",
                "description": "Fast CLI tool",
                "language": "Rust",
                "rank": 1,
                "stars_total": 1200,
                "stars_today": 300,
                "homepage": "https://alpha.dev",
                "forks": 80,
                "open_issues": 12,
                "license": "MIT",
                "topics": ["cli", "rust"],
                "repo_created_at": "2026-01-01T00:00:00Z",
                "last_pushed_at": "2026-12-20T00:00:00Z",
                "latest_release": "v1.2.0",
                "default_branch": "main",
            },
            {
                "repo_full_name": "acme/beta",
                "description": "Python agent framework",
                "language": "Python",
                "rank": 2,
                "stars_total": 500,
                "stars_today": 150,
            },
        ]

        written = scraper_db.save_scraped_items(
            day1_items, snapshot_date="2026-12-20", db_path=self.trending_db
        )
        self.assertEqual(written, 2)

        # Ensure DELETE journal mode and no WAL/SHM sidecar files remain.
        conn = sqlite3.connect(str(self.trending_db))
        try:
            mode = conn.execute("PRAGMA journal_mode;").fetchone()[0]
            self.assertEqual(mode.lower(), "delete")
        finally:
            conn.close()
        self.assertFalse(Path(f"{self.trending_db}-wal").exists())
        self.assertFalse(Path(f"{self.trending_db}-shm").exists())

        # Re-running the same day updates rank/stars without duplicate snapshots.
        day1_rerun = [
            {
                "repo_full_name": "acme/alpha",
                "description": None,  # API degradation should not wipe existing metadata
                "language": None,
                "rank": 3,
                "stars_total": 1250,
                "stars_today": 350,
                "homepage": None,
                "forks": None,
                "open_issues": None,
                "license": None,
                "topics": None,
                "latest_release": None,
                "default_branch": None,
            }
        ]
        scraper_db.save_scraped_items(
            day1_rerun, snapshot_date="2026-12-20", db_path=self.trending_db
        )

        # Day 2 keeps earliest first_seen_date and updates last_seen_date.
        day2_items = [
            {
                "repo_full_name": "acme/alpha",
                "rank": 1,
                "stars_total": 1600,
                "stars_today": 350,
            }
        ]
        scraper_db.save_scraped_items(
            day2_items, snapshot_date="2026-12-21", db_path=self.trending_db
        )

        detail = backend_db.get_merged_repo_detail(
            "acme/alpha",
            trending_db_path=self.trending_db,
            notes_db_path=self.notes_db,
        )
        self.assertIsNotNone(detail)
        assert detail is not None
        self.assertEqual(detail["repo"]["first_seen_date"], "2026-12-20")
        self.assertEqual(detail["repo"]["last_seen_date"], "2026-12-21")
        self.assertEqual(detail["repo"]["homepage"], "https://alpha.dev")
        self.assertEqual(detail["repo"]["description"], "Fast CLI tool")
        self.assertEqual(detail["repo"]["language"], "Rust")
        self.assertEqual(detail["repo"]["forks"], 80)
        self.assertEqual(detail["repo"]["open_issues"], 12)
        self.assertEqual(detail["repo"]["license"], "MIT")
        self.assertEqual(detail["repo"]["topics"], ["cli", "rust"])
        self.assertEqual(detail["repo"]["latest_release"], "v1.2.0")
        self.assertEqual(detail["repo"]["default_branch"], "main")
        self.assertEqual(detail["stats"]["total_days"], 2)
        self.assertEqual(detail["stats"]["best_rank"], 1)
        self.assertEqual(len(detail["snapshots"]), 2)
        self.assertEqual(detail["snapshots"][0]["rank"], 3)
        self.assertEqual(detail["snapshots"][0]["stars_total"], 1250)

        # Repo inserted without default_branch defaults to 'main'; existing 'develop' is preserved on None.
        beta = backend_db.get_merged_repo_detail(
            "acme/beta",
            trending_db_path=self.trending_db,
            notes_db_path=self.notes_db,
        )
        assert beta is not None
        self.assertEqual(beta["repo"]["default_branch"], "main")

        scraper_db.save_scraped_items(
            [{"repo_full_name": "acme/devbranch", "default_branch": "develop", "rank": 1, "stars_total": 10, "stars_today": 10}],
            snapshot_date="2026-12-20",
            db_path=self.trending_db,
        )
        scraper_db.save_scraped_items(
            [{"repo_full_name": "acme/devbranch", "default_branch": None, "rank": 1, "stars_total": 12, "stars_today": 2}],
            snapshot_date="2026-12-21",
            db_path=self.trending_db,
        )
        dev_detail = backend_db.get_merged_repo_detail(
            "acme/devbranch",
            trending_db_path=self.trending_db,
            notes_db_path=self.notes_db,
        )
        assert dev_detail is not None
        self.assertEqual(dev_detail["repo"]["default_branch"], "develop")

    def test_missing_trending_db_returns_empty_without_creating_file(self) -> None:
        missing_db = self.tmp_path / "does_not_exist.db"
        self.assertFalse(missing_db.exists())

        self.assertEqual(
            backend_db.list_snapshot_dates(trending_db_path=missing_db), []
        )
        self.assertEqual(backend_db.list_languages(trending_db_path=missing_db), [])
        merged = backend_db.get_merged_trending_list(
            trending_db_path=missing_db, notes_db_path=self.notes_db
        )
        self.assertFalse(merged["db_ready"])
        self.assertEqual(merged["items"], [])
        self.assertIsNone(
            backend_db.get_merged_repo_detail(
                "acme/alpha",
                trending_db_path=missing_db,
                notes_db_path=self.notes_db,
            )
        )
        self.assertFalse(missing_db.exists())

    def test_read_only_isolation(self) -> None:
        scraper_db.save_scraped_items(
            [
                {
                    "repo_full_name": "acme/gamma",
                    "description": "Read-only test repo",
                    "language": "Go",
                    "rank": 1,
                    "stars_total": 400,
                    "stars_today": 100,
                }
            ],
            snapshot_date="2026-12-20",
            db_path=self.trending_db,
        )
        before_bytes = self.trending_db.read_bytes()

        with backend_db.get_trending_conn(self.trending_db) as conn:
            self.assertIsNotNone(conn)
            assert conn is not None
            with self.assertRaises(sqlite3.OperationalError):
                conn.execute(
                    "UPDATE repos SET description = 'mutated' WHERE repo_full_name = 'acme/gamma'"
                )

        backend_db.upsert_user_meta(
            "acme/gamma",
            status="to_try",
            custom_tags=["#工具", "#工具"],
            notes_markdown="Worth trying",
            notes_db_path=self.notes_db,
        )
        backend_db.upsert_ai_summary(
            "acme/gamma",
            ai_summary_zh="这是一个高性能命令行工具。支持多平台部署。",
            ai_features=["轻量", "快速"],
            ai_tech_stack="Go",
            model_name="qwen2.5:7b",
            notes_db_path=self.notes_db,
        )

        self.assertEqual(self.trending_db.read_bytes(), before_bytes)
        self.assertTrue(self.notes_db.exists())

    def test_dual_db_merge_unread_default_and_search(self) -> None:
        scraper_db.save_scraped_items(
            [
                {
                    "repo_full_name": "acme/one",
                    "description": "First repo",
                    "language": "Python",
                    "rank": 1,
                    "stars_total": 900,
                    "stars_today": 200,
                },
                {
                    "repo_full_name": "acme/two",
                    "description": "Second repo",
                    "language": "TypeScript",
                    "rank": 2,
                    "stars_total": 600,
                    "stars_today": 120,
                },
            ],
            snapshot_date="2026-12-20",
            db_path=self.trending_db,
        )
        # Add a second-day snapshot where acme/one is returning and acme/three is new.
        scraper_db.save_scraped_items(
            [
                {
                    "repo_full_name": "acme/one",
                    "rank": 1,
                    "stars_total": 1050,
                    "stars_today": 150,
                },
                {
                    "repo_full_name": "acme/three",
                    "description": "Brand new repo",
                    "language": "Python",
                    "rank": 2,
                    "stars_total": 300,
                    "stars_today": 300,
                },
            ],
            snapshot_date="2026-12-21",
            db_path=self.trending_db,
        )
        # Add a non-default language_filter snapshot that should not leak into 'all'.
        scraper_db.save_scraped_items(
            [
                {
                    "repo_full_name": "acme/lang-only",
                    "description": "Python board only",
                    "language": "Python",
                    "rank": 1,
                    "stars_total": 100,
                    "stars_today": 50,
                }
            ],
            snapshot_date="2026-12-21",
            language_filter="python",
            db_path=self.trending_db,
        )

        # Unrecorded repos must appear under status='unread'.
        unread = backend_db.get_merged_trending_list(
            snapshot_date="2026-12-21",
            status="unread",
            trending_db_path=self.trending_db,
            notes_db_path=self.notes_db,
        )
        self.assertTrue(unread["db_ready"])
        self.assertEqual(
            [item["repo_full_name"] for item in unread["items"]],
            ["acme/one", "acme/three"],
        )

        # Mark acme/one as read and attach a Chinese AI summary.
        backend_db.upsert_user_meta(
            "acme/one",
            status="read",
            custom_tags=["#工作可用"],
            notes_markdown="已阅",
            notes_db_path=self.notes_db,
        )
        backend_db.upsert_ai_summary(
            "acme/one",
            ai_summary_zh="面向开发者的自动化追踪框架。适合每日信息聚合。",
            ai_features=["定时抓取", "本地缓存"],
            ai_tech_stack="Python + FastAPI",
            model_name="qwen2.5:7b",
            notes_db_path=self.notes_db,
        )

        unread_after = backend_db.get_merged_trending_list(
            snapshot_date="2026-12-21",
            status="unread",
            trending_db_path=self.trending_db,
            notes_db_path=self.notes_db,
        )
        self.assertEqual(
            [item["repo_full_name"] for item in unread_after["items"]],
            ["acme/three"],
        )
        self.assertTrue(unread_after["items"][0]["is_new"])

        only_new = backend_db.get_merged_trending_list(
            snapshot_date="2026-12-21",
            only_new=True,
            trending_db_path=self.trending_db,
            notes_db_path=self.notes_db,
        )
        self.assertEqual(
            [item["repo_full_name"] for item in only_new["items"]],
            ["acme/three"],
        )

        # Search by Chinese text from cached AI summary.
        zh_search = backend_db.get_merged_trending_list(
            snapshot_date="2026-12-21",
            q="自动化追踪",
            trending_db_path=self.trending_db,
            notes_db_path=self.notes_db,
        )
        self.assertEqual(
            [item["repo_full_name"] for item in zh_search["items"]],
            ["acme/one"],
        )
        self.assertEqual(
            zh_search["items"][0]["ai_summary_short"],
            "面向开发者的自动化追踪框架。",
        )

        # Invalid status is rejected.
        with self.assertRaises(ValueError):
            backend_db.upsert_user_meta(
                "acme/one", status="invalid", notes_db_path=self.notes_db
            )

        # Languages and dates endpoints return expected values.
        self.assertEqual(
            backend_db.list_snapshot_dates(trending_db_path=self.trending_db),
            ["2026-12-21", "2026-12-20"],
        )
        self.assertEqual(
            backend_db.list_languages(trending_db_path=self.trending_db),
            ["Python", "TypeScript"],
        )

    def test_gitignore_rules(self) -> None:
        for ignored_path in (
            "local/user_notes.db",
            "local/user_notes.db-wal",
            "data/trending.db-wal",
            "data/trending.db-shm",
            ".env",
        ):
            res = subprocess.run(
                ["git", "check-ignore", "-q", ignored_path],
                cwd=PROJECT_ROOT,
                check=False,
            )
            self.assertEqual(
                res.returncode, 0, f"Expected {ignored_path} to be gitignored"
            )

        for tracked_path in ("data/trending.db", ".env.example"):
            res = subprocess.run(
                ["git", "check-ignore", "-q", tracked_path],
                cwd=PROJECT_ROOT,
                check=False,
            )
            self.assertNotEqual(
                res.returncode, 0, f"Expected {tracked_path} NOT to be gitignored"
            )


if __name__ == "__main__":
    unittest.main()
