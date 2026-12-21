"""Offline unit and API tests for Phase 4 FastAPI backend."""

from __future__ import annotations

import asyncio
import json
import tempfile
import unittest
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from backend.ai_summarizer import (
    AISummarizer,
    AISummarizerServiceError,
    fetch_repo_readme,
    parse_llm_summary_output,
)
from backend.main import create_app
from scraper import db as scraper_db

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _seed_sample_trending_db(db_path: Path) -> None:
    scraper_db.save_scraped_items(
        [
            {
                "repo_full_name": "acme/alpha",
                "description": "Fast Python workflow engine",
                "language": "Python",
                "rank": 1,
                "stars_total": 1000,
                "stars_today": 250,
                "forks": 100,
                "open_issues": 10,
                "license": "MIT",
                "topics": ["python", "workflow"],
                "default_branch": "main",
            }
        ],
        snapshot_date="2026-12-20",
        db_path=db_path,
    )
    scraper_db.save_scraped_items(
        [
            {
                "repo_full_name": "acme/alpha",
                "description": "Fast Python workflow engine",
                "language": "Python",
                "rank": 2,
                "stars_total": 1200,
                "stars_today": 200,
                "forks": 110,
                "open_issues": 12,
                "license": "MIT",
                "topics": ["python", "workflow"],
                "default_branch": "main",
            },
            {
                "repo_full_name": "acme/beta",
                "description": "Rust terminal dashboard",
                "language": "Rust",
                "rank": 1,
                "stars_total": 500,
                "stars_today": 500,
                "forks": 30,
                "open_issues": 4,
                "license": "Apache-2.0",
                "topics": ["rust", "tui"],
                "default_branch": "master",
            },
            {
                "repo_full_name": "acme/gamma",
                "description": "TypeScript UI kit",
                "language": "TypeScript",
                "rank": 3,
                "stars_total": 300,
                "stars_today": 300,
                "default_branch": "main",
            },
        ],
        snapshot_date="2026-12-21",
        db_path=db_path,
    )


class TestPhase4BackendSync(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmp_dir.name)
        self.trending_db = self.tmp_path / "trending.db"
        self.notes_db = self.tmp_path / "user_notes.db"

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def test_parse_llm_summary_output_variants(self) -> None:
        # Clean JSON
        clean = json.dumps(
            {
                "ai_summary_zh": "一个高性能工作流引擎。",
                "ai_features": ["轻量部署", "支持异步"],
                "ai_tech_stack": "Python + FastAPI",
            },
            ensure_ascii=False,
        )
        parsed = parse_llm_summary_output(clean)
        self.assertEqual(parsed["ai_summary_zh"], "一个高性能工作流引擎。")
        self.assertEqual(parsed["ai_features"], ["轻量部署", "支持异步"])
        self.assertEqual(parsed["ai_tech_stack"], "Python + FastAPI")

        # Reasoning <think> block + markdown fenced JSON + trailing comma
        noisy = (
            "<think>先分析一下这个仓库的 README...</think>\n"
            "```json\n"
            "{\n"
            '  "ai_summary_zh": "终端监控工具，适合运维排查。",\n'
            '  "ai_features": ["- 实时刷新", "低内存占用",],\n'
            '  "ai_tech_stack": ["Rust", "ratatui"],\n'
            "}\n"
            "```"
        )
        parsed_noisy = parse_llm_summary_output(noisy)
        self.assertEqual(parsed_noisy["ai_summary_zh"], "终端监控工具，适合运维排查。")
        self.assertEqual(parsed_noisy["ai_features"], ["实时刷新", "低内存占用"])
        self.assertEqual(parsed_noisy["ai_tech_stack"], "Rust, ratatui")

        # Malformed non-JSON plain-text fallback
        fallback = parse_llm_summary_output(
            "<think>thinking</think>\n这是一个用于快速构建知识库的本地开源工具。"
        )
        self.assertEqual(
            fallback["ai_summary_zh"], "这是一个用于快速构建知识库的本地开源工具。"
        )
        self.assertEqual(fallback["ai_features"], [])
        self.assertIsNone(fallback["ai_tech_stack"])

        # Empty output raises AISummarizerServiceError
        with self.assertRaises(AISummarizerServiceError):
            parse_llm_summary_output("   ")
        with self.assertRaises(AISummarizerServiceError):
            parse_llm_summary_output("<think>only reasoning</think>")

    def test_rest_endpoints_crud_filters_and_sync(self) -> None:
        _seed_sample_trending_db(self.trending_db)
        before_bytes = self.trending_db.read_bytes()

        async def mock_completion(messages: list[dict[str, str]], model: str) -> str:
            return json.dumps(
                {
                    "ai_summary_zh": "轻量级终端仪表盘工具。支持跨平台实时监控。",
                    "ai_features": ["零依赖二进制", "键盘快捷键"],
                    "ai_tech_stack": "Rust",
                },
                ensure_ascii=False,
            )

        async def mock_readme_handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, text="# Beta\nAwesome Rust TUI")

        pull_state = {"mode": "ok_updated"}

        async def mock_pull() -> tuple[int, str, str]:
            if pull_state["mode"] == "ok_updated":
                return 0, "Updating abc..def\nFast-forward", ""
            return (
                128,
                "",
                "fatal: Not possible to fast-forward, aborting.",
            )

        summarizer = AISummarizer(
            base_url="http://localhost:11434/v1",
            api_key="local",
            model="qwen2.5:7b",
            completion_fn=mock_completion,
            http_client=httpx.AsyncClient(
                transport=httpx.MockTransport(mock_readme_handler)
            ),
        )
        app = create_app(
            trending_db_path=self.trending_db,
            notes_db_path=self.notes_db,
            summarizer=summarizer,
            git_pull_runner=mock_pull,
        )

        with TestClient(app) as client:
            # Lifespan auto-initializes user_notes.db
            self.assertTrue(self.notes_db.is_file())

            # Health & CORS
            health = client.get("/api/health")
            self.assertEqual(health.status_code, 200)
            self.assertTrue(health.json()["trending_db_ready"])

            preflight = client.options(
                "/api/trending",
                headers={
                    "Origin": "http://localhost:5173",
                    "Access-Control-Request-Method": "GET",
                },
            )
            self.assertEqual(preflight.status_code, 200)
            self.assertEqual(
                preflight.headers.get("access-control-allow-origin"),
                "http://localhost:5173",
            )

            # Dates & languages
            self.assertEqual(
                client.get("/api/dates").json(), ["2026-12-21", "2026-12-20"]
            )
            self.assertEqual(
                client.get("/api/languages").json(), ["Python", "Rust", "TypeScript"]
            )

            # Trending filters: default latest date, unread includes unrecorded repos
            res_unread = client.get("/api/trending", params={"status": "unread"})
            self.assertEqual(res_unread.status_code, 200)
            self.assertEqual(res_unread.json()["total"], 3)

            res_new = client.get("/api/trending", params={"only_new": "true"})
            self.assertEqual(
                [i["repo_full_name"] for i in res_new.json()["items"]],
                ["acme/beta", "acme/gamma"],
            )

            res_lang = client.get("/api/trending", params={"language": "Rust"})
            self.assertEqual(
                [i["repo_full_name"] for i in res_lang.json()["items"]],
                ["acme/beta"],
            )

            self.assertEqual(
                client.get("/api/trending", params={"status": "bogus"}).status_code,
                422,
            )

            # Repo detail 200 & 404
            detail = client.get("/api/repos/acme/alpha")
            self.assertEqual(detail.status_code, 200)
            self.assertEqual(detail.json()["stats"]["total_days"], 2)
            self.assertEqual(detail.json()["stats"]["best_rank"], 1)
            self.assertEqual(detail.json()["user_meta"]["status"], "unread")
            self.assertIsNone(detail.json()["ai_summary"])

            self.assertEqual(
                client.get("/api/repos/acme/missing").status_code, 404
            )

            # Update user note & verify persistence + trending.db immutability
            note_res = client.put(
                "/api/repos/acme/beta/note",
                json={
                    "status": "to_try",
                    "custom_tags": ["#终端", "#工具"],
                    "notes_markdown": "周末试用",
                },
            )
            self.assertEqual(note_res.status_code, 200)
            self.assertEqual(note_res.json()["status"], "to_try")
            self.assertEqual(client.get("/api/trending?status=unread").json()["total"], 2)

            # Summarize single repo
            sum_res = client.post("/api/repos/acme/beta/summarize")
            self.assertEqual(sum_res.status_code, 200)
            self.assertEqual(sum_res.json()["model_name"], "qwen2.5:7b")

            # Chinese keyword search now matches cached AI summary
            q_res = client.get("/api/trending", params={"q": "仪表盘"})
            self.assertEqual(
                [i["repo_full_name"] for i in q_res.json()["items"]],
                ["acme/beta"],
            )
            self.assertEqual(
                q_res.json()["items"][0]["ai_summary_short"],
                "轻量级终端仪表盘工具。",
            )

            # Sync success & diverged branch error
            sync_ok = client.post("/api/sync")
            self.assertEqual(sync_ok.status_code, 200)
            self.assertTrue(sync_ok.json()["success"])
            self.assertTrue(sync_ok.json()["updated"])

            pull_state["mode"] = "diverged"
            sync_err = client.post("/api/sync")
            self.assertEqual(sync_err.status_code, 200)
            self.assertFalse(sync_err.json()["success"])
            self.assertIn("分叉", sync_err.json()["message"])

        # Ensure trending.db was never mutated
        self.assertEqual(self.trending_db.read_bytes(), before_bytes)

        # Missing LLM config returns HTTP 503
        unconfigured = AISummarizer(base_url="", model="")
        app_no_llm = create_app(
            trending_db_path=self.trending_db,
            notes_db_path=self.notes_db,
            summarizer=unconfigured,
        )
        with TestClient(app_no_llm) as client:
            res = client.post("/api/repos/acme/beta/summarize")
            self.assertEqual(res.status_code, 503)

        # Missing trending.db returns empty list cleanly (no HTTP 500)
        missing_db = self.tmp_path / "missing.db"
        app_empty = create_app(
            trending_db_path=missing_db,
            notes_db_path=self.tmp_path / "notes_empty.db",
        )
        with TestClient(app_empty) as client:
            res = client.get("/api/trending")
            self.assertEqual(res.status_code, 200)
            self.assertFalse(res.json()["db_ready"])
            self.assertEqual(res.json()["items"], [])
            self.assertEqual(client.get("/api/dates").json(), [])
            self.assertFalse(missing_db.exists())

    def test_real_phase2_trending_db_smoke(self) -> None:
        real_db = PROJECT_ROOT / "data" / "trending.db"
        if not real_db.is_file():
            self.skipTest("data/trending.db not generated yet")

        before_bytes = real_db.read_bytes()
        app = create_app(
            trending_db_path=real_db,
            notes_db_path=self.notes_db,
        )
        with TestClient(app) as client:
            dates = client.get("/api/dates").json()
            self.assertGreaterEqual(len(dates), 1)
            langs = client.get("/api/languages").json()
            self.assertGreaterEqual(len(langs), 1)
            trending = client.get("/api/trending").json()
            self.assertTrue(trending["db_ready"])
            self.assertGreater(trending["total"], 0)
            first_repo = trending["items"][0]["repo_full_name"]
            detail = client.get(f"/api/repos/{first_repo}")
            self.assertEqual(detail.status_code, 200)
            self.assertEqual(detail.json()["repo"]["repo_full_name"], first_repo)

        self.assertEqual(real_db.read_bytes(), before_bytes)


class TestPhase4BackendAsync(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmp_dir.name)
        self.trending_db = self.tmp_path / "trending.db"
        self.notes_db = self.tmp_path / "user_notes.db"
        _seed_sample_trending_db(self.trending_db)

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    async def test_fetch_repo_readme_raw_first_and_api_fallback(self) -> None:
        requested: list[str] = []

        def handler(request: httpx.Request) -> httpx.Response:
            url = str(request.url)
            requested.append(url)
            if url == "https://raw.githubusercontent.com/acme/a/main/README.md":
                return httpx.Response(200, text="A" * 6500)
            if url.startswith("https://raw.githubusercontent.com/acme/b/"):
                return httpx.Response(404, text="Not Found")
            if url == "https://api.github.com/repos/acme/b/readme":
                self.assertEqual(
                    request.headers.get("accept"), "application/vnd.github.raw+json"
                )
                return httpx.Response(200, text="# Repo B README")
            return httpx.Response(404)

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            readme_a = await fetch_repo_readme(
                "acme/a", default_branch="main", http_client=client, max_chars=5000
            )
            self.assertIsNotNone(readme_a)
            assert readme_a is not None
            self.assertEqual(len(readme_a), 5000)
            self.assertEqual(
                requested,
                ["https://raw.githubusercontent.com/acme/a/main/README.md"],
            )

            requested.clear()
            readme_b = await fetch_repo_readme(
                "acme/b", default_branch="master", http_client=client
            )
            self.assertEqual(readme_b, "# Repo B README")
            self.assertEqual(
                requested,
                [
                    "https://raw.githubusercontent.com/acme/b/master/README.md",
                    "https://raw.githubusercontent.com/acme/b/master/readme.md",
                    "https://api.github.com/repos/acme/b/readme",
                ],
            )

    async def test_batch_summarize_mutex_and_progress(self) -> None:
        gate = asyncio.Event()
        calls: list[str] = []

        async def gated_completion(
            messages: list[dict[str, str]], model: str
        ) -> str:
            calls.append(messages[1]["content"].splitlines()[0])
            await gate.wait()
            return json.dumps(
                {
                    "ai_summary_zh": "批量生成的中文摘要。",
                    "ai_features": ["特性一"],
                    "ai_tech_stack": "Python",
                },
                ensure_ascii=False,
            )

        def readme_handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, text="# Demo")

        async with httpx.AsyncClient(
            transport=httpx.MockTransport(readme_handler)
        ) as readme_client:
            summarizer = AISummarizer(
                base_url="http://localhost:11434/v1",
                api_key="local",
                model="qwen2.5:7b",
                completion_fn=gated_completion,
                http_client=readme_client,
            )
            app = create_app(
                trending_db_path=self.trending_db,
                notes_db_path=self.notes_db,
                summarizer=summarizer,
            )
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://test"
            ) as client:
                first = await client.post(
                    "/api/trending/summarize-batch",
                    json={"date": "2026-12-21", "only_new": True},
                )
                self.assertEqual(first.status_code, 200)
                self.assertEqual(first.json()["state"], "running")
                self.assertFalse(first.json()["already_running"])
                self.assertEqual(first.json()["total"], 2)

                # Second trigger while running must be rejected via mutex
                second = await client.post(
                    "/api/trending/summarize-batch",
                    json={"date": "2026-12-21", "only_new": True},
                )
                self.assertEqual(second.status_code, 200)
                self.assertTrue(second.json()["already_running"])
                self.assertEqual(second.json()["state"], "running")

                # Release gate and wait for completion
                gate.set()
                status_data = None
                for _ in range(50):
                    await asyncio.sleep(0.02)
                    st = await client.get("/api/trending/summarize-batch/status")
                    status_data = st.json()
                    if status_data["state"] != "running":
                        break

                assert status_data is not None
                self.assertEqual(status_data["state"], "completed")
                self.assertEqual(status_data["completed"], 2)
                self.assertEqual(status_data["succeeded"], 2)
                self.assertEqual(status_data["failed"], 0)
                self.assertEqual(len(calls), 2)

                # Re-running now skips already-cached repos
                rerun = await client.post(
                    "/api/trending/summarize-batch",
                    json={"date": "2026-12-21", "only_new": True},
                )
                self.assertEqual(rerun.status_code, 200)
                self.assertEqual(rerun.json()["state"], "completed")
                self.assertEqual(rerun.json()["total"], 0)


if __name__ == "__main__":
    unittest.main()
