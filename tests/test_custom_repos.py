"""Offline unit and API tests for manually added custom repositories."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from backend.ai_summarizer import AISummarizer
from backend.github_repo import GitHubRepoFetcher, parse_github_repo_input
from backend.main import create_app
from scraper import db as scraper_db


class TestParseGitHubRepoInput(unittest.TestCase):
    def test_valid_inputs(self) -> None:
        cases = [
            ("facebook/react", ("facebook", "react")),
            ("  tiangolo/fastapi  ", ("tiangolo", "fastapi")),
            ("https://github.com/astral-sh/uv", ("astral-sh", "uv")),
            ("https://github.com/astral-sh/uv/", ("astral-sh", "uv")),
            ("https://github.com/astral-sh/uv.git", ("astral-sh", "uv")),
            (
                "https://github.com/astral-sh/uv/tree/main/crates?tab=readme#top",
                ("astral-sh", "uv"),
            ),
            ("http://www.github.com/pallets/flask", ("pallets", "flask")),
            ("github.com/vercel/next.js", ("vercel", "next.js")),
            ("git@github.com:torvalds/linux.git", ("torvalds", "linux")),
            ("org/.github", ("org", ".github")),
            ("org/_config", ("org", "_config")),
        ]
        for raw, expected in cases:
            with self.subTest(raw=raw):
                self.assertEqual(parse_github_repo_input(raw), expected)

    def test_invalid_inputs(self) -> None:
        bad_cases = [
            "",
            "   ",
            "only-owner",
            "https://gitlab.com/org/repo",
            "../etc/passwd",
            "owner/..",
            "https://github.com/only-owner",
        ]
        for raw in bad_cases:
            with self.subTest(raw=raw):
                with self.assertRaises(ValueError):
                    parse_github_repo_input(raw)


class TestCustomReposAPI(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmp_dir.name)
        self.trending_db = self.tmp_path / "trending.db"
        self.notes_db = self.tmp_path / "user_notes.db"

        scraper_db.save_scraped_items(
            [
                {
                    "repo_full_name": "acme/trending-app",
                    "description": "Already on trending",
                    "language": "Python",
                    "rank": 1,
                    "stars_total": 1000,
                    "stars_today": 120,
                    "default_branch": "main",
                }
            ],
            snapshot_date="2026-12-28",
            db_path=self.trending_db,
        )

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def test_custom_repos_full_lifecycle(self) -> None:
        before_trending_bytes = self.trending_db.read_bytes()
        repo_stars = {"astral-sh/uv": 42000}

        def gh_handler(request: httpx.Request) -> httpx.Response:
            path = request.url.path
            if path == "/repos/astral-sh/uv":
                return httpx.Response(
                    200,
                    json={
                        "full_name": "astral-sh/uv",
                        "name": "uv",
                        "owner": {"login": "astral-sh"},
                        "html_url": "https://github.com/astral-sh/uv",
                        "homepage": "https://docs.astral.sh/uv/",
                        "description": "An extremely fast Python package manager",
                        "language": "Rust",
                        "stargazers_count": repo_stars["astral-sh/uv"],
                        "forks_count": 1200,
                        "open_issues_count": 300,
                        "license": {"spdx_id": "MIT"},
                        "topics": ["python", "packaging", "rust"],
                        "created_at": "2023-10-01T00:00:00Z",
                        "pushed_at": "2026-12-27T12:00:00Z",
                        "default_branch": "main",
                    },
                )
            if path == "/repos/astral-sh/uv/releases/latest":
                return httpx.Response(200, json={"tag_name": "0.5.10"})
            if path == "/repos/acme/trending-app":
                return httpx.Response(
                    200,
                    json={
                        "full_name": "acme/trending-app",
                        "name": "trending-app",
                        "owner": {"login": "acme"},
                        "html_url": "https://github.com/acme/trending-app",
                        "description": "Updated live description",
                        "language": "Python",
                        "stargazers_count": 1500,
                        "forks_count": 80,
                        "open_issues_count": 5,
                        "default_branch": "main",
                    },
                )
            if path == "/repos/acme/trending-app/releases/latest":
                return httpx.Response(404, json={"message": "Not Found"})
            if path == "/repos/missing/repo":
                return httpx.Response(404, json={"message": "Not Found"})
            if path == "/repos/limited/repo":
                return httpx.Response(
                    403,
                    headers={"X-RateLimit-Remaining": "0"},
                    json={"message": "API rate limit exceeded"},
                )
            return httpx.Response(404, json={"message": "Not Found"})

        async def mock_completion(messages: list[dict[str, str]], model: str) -> str:
            return json.dumps(
                {
                    "ai_summary_zh": "极速 Python 包管理器。使用 Rust 编写。",
                    "ai_features": ["极速解析依赖", "兼容 pip"],
                    "ai_tech_stack": "Rust",
                },
                ensure_ascii=False,
            )

        def readme_handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, text="# uv\nFast Python package manager")

        gh_client = httpx.AsyncClient(transport=httpx.MockTransport(gh_handler))
        readme_client = httpx.AsyncClient(transport=httpx.MockTransport(readme_handler))
        fetcher = GitHubRepoFetcher(http_client=gh_client)
        summarizer = AISummarizer(
            base_url="http://localhost:11434/v1",
            api_key="local",
            model="qwen2.5:7b",
            completion_fn=mock_completion,
            http_client=readme_client,
        )

        app = create_app(
            trending_db_path=self.trending_db,
            notes_db_path=self.notes_db,
            summarizer=summarizer,
            github_fetcher=fetcher,
        )

        with TestClient(app) as client:
            # Initially empty
            empty_list = client.get("/api/custom-repos")
            self.assertEqual(empty_list.status_code, 200)
            self.assertEqual(empty_list.json()["total"], 0)
            self.assertEqual(empty_list.json()["items"], [])

            # Invalid input -> 422
            bad_req = client.post(
                "/api/custom-repos", json={"repo_input": "not-a-repo"}
            )
            self.assertEqual(bad_req.status_code, 422)

            # 404 from GitHub
            not_found = client.post(
                "/api/custom-repos", json={"repo_input": "missing/repo"}
            )
            self.assertEqual(not_found.status_code, 404)

            # 429 rate limit from GitHub
            rate_limited = client.post(
                "/api/custom-repos", json={"repo_input": "limited/repo"}
            )
            self.assertEqual(rate_limited.status_code, 429)

            # Add non-trending repo via full URL with initial status
            add_res = client.post(
                "/api/custom-repos",
                json={
                    "repo_input": "https://github.com/astral-sh/uv",
                    "status": "to_try",
                    "custom_tags": ["#效率工具"],
                },
            )
            self.assertEqual(add_res.status_code, 200)
            payload = add_res.json()
            self.assertTrue(payload["created"])
            self.assertEqual(payload["item"]["repo_full_name"], "astral-sh/uv")
            self.assertEqual(payload["item"]["stars"], 42000)
            self.assertEqual(payload["item"]["status"], "to_try")
            self.assertEqual(payload["item"]["custom_tags"], ["#效率工具"])
            original_added_at = payload["item"]["added_at"]

            # Re-adding updates metadata while preserving added_at
            repo_stars["astral-sh/uv"] = 43500
            re_add = client.post(
                "/api/custom-repos",
                json={"repo_input": "astral-sh/uv"},
            )
            self.assertEqual(re_add.status_code, 200)
            self.assertFalse(re_add.json()["created"])
            self.assertEqual(re_add.json()["item"]["stars"], 43500)
            self.assertEqual(re_add.json()["item"]["added_at"], original_added_at)

            # Repo detail works for custom-only repo
            detail = client.get("/api/repos/astral-sh/uv")
            self.assertEqual(detail.status_code, 200)
            detail_json = detail.json()
            self.assertTrue(detail_json["is_custom"])
            self.assertEqual(detail_json["added_at"], original_added_at)
            self.assertEqual(detail_json["snapshots"], [])
            self.assertEqual(detail_json["repo"]["latest_release"], "0.5.10")
            self.assertEqual(detail_json["user_meta"]["status"], "to_try")

            # AI summary works on custom-only repo
            sum_res = client.post("/api/repos/astral-sh/uv/summarize")
            self.assertEqual(sum_res.status_code, 200)
            self.assertIn("极速 Python 包管理器", sum_res.json()["ai_summary_zh"])

            # Filter custom repos by language, status, and Chinese AI summary search
            listed = client.get(
                "/api/custom-repos",
                params={"language": "Rust", "status": "to_try", "q": "包管理器"},
            )
            self.assertEqual(listed.status_code, 200)
            self.assertEqual(listed.json()["total"], 1)
            self.assertEqual(listed.json()["languages"], ["Rust"])
            self.assertTrue(listed.json()["items"][0]["has_ai_summary"])

            # Refresh endpoint updates stars
            repo_stars["astral-sh/uv"] = 45000
            refreshed = client.post("/api/custom-repos/astral-sh/uv/refresh")
            self.assertEqual(refreshed.status_code, 200)
            self.assertEqual(refreshed.json()["stars"], 45000)

            # Adding a repo that ALSO exists in trending.db merges snapshots on detail page
            add_trending = client.post(
                "/api/custom-repos",
                json={"repo_input": "acme/trending-app"},
            )
            self.assertEqual(add_trending.status_code, 200)
            merged_detail = client.get("/api/repos/acme/trending-app").json()
            self.assertTrue(merged_detail["is_custom"])
            self.assertEqual(len(merged_detail["snapshots"]), 1)

            # Delete custom repo removes from list, preserves notes & AI summary
            del_res = client.delete("/api/custom-repos/astral-sh/uv")
            self.assertEqual(del_res.status_code, 200)
            self.assertTrue(del_res.json()["deleted"])

            self.assertEqual(
                client.get("/api/repos/astral-sh/uv").status_code, 404
            )
            # Re-add and verify user notes + AI summary were preserved!
            re_added_after_del = client.post(
                "/api/custom-repos",
                json={"repo_input": "astral-sh/uv"},
            ).json()
            self.assertTrue(re_added_after_del["created"])
            self.assertEqual(re_added_after_del["item"]["status"], "to_try")
            self.assertTrue(re_added_after_del["item"]["has_ai_summary"])

        # Ensure trending.db was NEVER mutated
        self.assertEqual(self.trending_db.read_bytes(), before_trending_bytes)

    def test_custom_repos_work_without_trending_db(self) -> None:
        missing_trending = self.tmp_path / "does_not_exist.db"

        def gh_handler(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/repos/owner/solo":
                return httpx.Response(
                    200,
                    json={
                        "full_name": "owner/solo",
                        "name": "solo",
                        "owner": {"login": "owner"},
                        "html_url": "https://github.com/owner/solo",
                        "description": "Standalone repo",
                        "language": "Go",
                        "stargazers_count": 99,
                        "forks_count": 5,
                        "open_issues_count": 1,
                        "default_branch": "main",
                    },
                )
            return httpx.Response(404)

        fetcher = GitHubRepoFetcher(
            http_client=httpx.AsyncClient(transport=httpx.MockTransport(gh_handler))
        )
        app = create_app(
            trending_db_path=missing_trending,
            notes_db_path=self.notes_db,
            github_fetcher=fetcher,
        )

        with TestClient(app) as client:
            res = client.post(
                "/api/custom-repos", json={"repo_input": "owner/solo"}
            )
            self.assertEqual(res.status_code, 200)
            detail = client.get("/api/repos/owner/solo")
            self.assertEqual(detail.status_code, 200)
            self.assertTrue(detail.json()["is_custom"])
            self.assertFalse(missing_trending.exists())


if __name__ == "__main__":
    unittest.main()
