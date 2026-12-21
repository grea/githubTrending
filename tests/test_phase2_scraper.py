"""Offline unit tests for Phase 2 scraping pipeline."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import httpx

from backend import db as backend_db
from scraper.github_api import GitHubAPIClient
from scraper.main import run_scraper
from scraper.trending_parser import build_trending_url, parse_count, parse_trending_html

SAMPLE_TRENDING_HTML = """
<html>
<body>
  <div class="Box">
    <article class="Box-row">
      <div class="float-right d-flex">
        <a href="/sponsors/acme" class="btn">Sponsor</a>
      </div>
      <h2 class="h3 lh-condensed">
        <a href="/acme/one">
          <svg class="octicon"></svg>
          <span class="text-normal">acme /</span>
          one
        </a>
      </h2>
      <p class="col-9 color-fg-muted my-1 pr-4">
        Multi-line   awesome
        tool 🚀
      </p>
      <div class="f6 color-fg-muted mt-2">
        <span class="d-inline-block ml-0 mr-3">
          <span itemprop="programmingLanguage">Python</span>
        </span>
        <a href="/acme/one/stargazers" class="Link--muted mr-3">12,345</a>
        <a href="/acme/one/forks" class="Link--muted mr-3">1,020</a>
        <span class="d-inline-block float-sm-right">456 stars today</span>
      </div>
    </article>

    <article class="Box-row">
      <h2 class="h3 lh-condensed">
        <a href="/acme/two">acme / two</a>
      </h2>
      <div class="f6 color-fg-muted mt-2">
        <a href="/acme/two/stargazers" class="Link--muted mr-3">1.5k</a>
      </div>
    </article>

    <article class="Box-row">
      <h2 class="h3 lh-condensed">
        <a href="/acme/deleted">acme / deleted</a>
      </h2>
      <p>Soon to be removed</p>
      <div class="f6 color-fg-muted mt-2">
        <span itemprop="programmingLanguage">Go</span>
        <a href="/acme/deleted/stargazers" class="Link--muted mr-3">842</a>
        <a href="/acme/deleted/network/members" class="Link--muted mr-3">99</a>
        <span class="d-inline-block float-sm-right">88 stars today</span>
      </div>
    </article>
  </div>
</body>
</html>
"""


class TestPhase2Scraper(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmp_dir.name)
        self.trending_db = self.tmp_path / "trending.db"
        self.notes_db = self.tmp_path / "user_notes.db"

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def test_helpers(self) -> None:
        self.assertEqual(parse_count("12,345"), 12345)
        self.assertEqual(parse_count(" 842 "), 842)
        self.assertEqual(parse_count("12.3k"), 12300)
        self.assertEqual(parse_count("1.5M"), 1500000)
        self.assertEqual(parse_count(""), 0)
        self.assertEqual(parse_count(None), 0)

        self.assertEqual(
            build_trending_url(None, "daily"),
            "https://github.com/trending?since=daily",
        )
        self.assertEqual(
            build_trending_url("C++", "weekly"),
            "https://github.com/trending/c%2B%2B?since=weekly",
        )

    def test_parse_trending_html_edge_cases(self) -> None:
        items = parse_trending_html(SAMPLE_TRENDING_HTML)
        self.assertEqual(len(items), 3)

        one = items[0]
        self.assertEqual(one["rank"], 1)
        self.assertEqual(one["repo_full_name"], "acme/one")
        self.assertEqual(one["owner"], "acme")
        self.assertEqual(one["name"], "one")
        self.assertEqual(one["description"], "Multi-line awesome tool 🚀")
        self.assertEqual(one["language"], "Python")
        self.assertEqual(one["stars_total"], 12345)
        self.assertEqual(one["forks"], 1020)
        self.assertEqual(one["stars_today"], 456)

        two = items[1]
        self.assertEqual(two["rank"], 2)
        self.assertEqual(two["repo_full_name"], "acme/two")
        self.assertIsNone(two["description"])
        self.assertIsNone(two["language"])
        self.assertEqual(two["stars_total"], 1500)
        self.assertIsNone(two["forks"])
        self.assertEqual(two["stars_today"], 0)

        deleted = items[2]
        self.assertEqual(deleted["rank"], 3)
        self.assertEqual(deleted["forks"], 99)
        self.assertEqual(deleted["stars_today"], 88)

    def test_github_api_enrichment_404_and_noassertion_license(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            path = request.url.path
            if path == "/repos/acme/one":
                return httpx.Response(
                    200,
                    json={
                        "homepage": "https://one.dev",
                        "description": "Updated desc",
                        "language": "Python",
                        "stargazers_count": 12400,
                        "forks_count": 1030,
                        "open_issues_count": 15,
                        "license": {"spdx_id": "MIT"},
                        "topics": ["ai", "agent"],
                        "created_at": "2026-01-10T00:00:00Z",
                        "pushed_at": "2026-12-20T05:00:00Z",
                        "default_branch": "develop",
                    },
                )
            if path == "/repos/acme/one/releases/latest":
                return httpx.Response(200, json={"tag_name": "v2.1.0"})
            if path == "/repos/acme/two":
                return httpx.Response(
                    200,
                    json={
                        "homepage": "",
                        "description": None,
                        "language": None,
                        "stargazers_count": 1505,
                        "forks_count": 20,
                        "open_issues_count": 3,
                        "license": {"spdx_id": "NOASSERTION"},
                        "topics": [],
                        "created_at": "2026-05-01T00:00:00Z",
                        "pushed_at": "2026-12-19T00:00:00Z",
                        "default_branch": "main",
                    },
                )
            if path == "/repos/acme/two/releases/latest":
                return httpx.Response(404, json={"message": "Not Found"})
            if path == "/repos/acme/deleted":
                return httpx.Response(404, json={"message": "Not Found"})
            return httpx.Response(404)

        items = parse_trending_html(SAMPLE_TRENDING_HTML)
        with httpx.Client(transport=httpx.MockTransport(handler)) as http:
            api = GitHubAPIClient(token="test-token", client=http)
            enriched, enriched_count, degraded_count = api.enrich_items(items)

        self.assertEqual(enriched_count, 2)
        self.assertEqual(degraded_count, 1)

        one = enriched[0]
        self.assertEqual(one["homepage"], "https://one.dev")
        self.assertEqual(one["license"], "MIT")
        self.assertEqual(one["topics"], ["ai", "agent"])
        self.assertEqual(one["default_branch"], "develop")
        self.assertEqual(one["latest_release"], "v2.1.0")
        self.assertEqual(one["stars_total"], 12400)

        two = enriched[1]
        self.assertIsNone(two["homepage"])
        self.assertIsNone(two["license"])
        self.assertIsNone(two["latest_release"])
        self.assertEqual(two["default_branch"], "main")
        self.assertEqual(two["stars_total"], 1505)

        deleted = enriched[2]
        self.assertEqual(deleted["description"], "Soon to be removed")
        self.assertEqual(deleted["language"], "Go")
        self.assertEqual(deleted["stars_total"], 842)

    def test_github_api_rate_limit_circuit_breaker(self) -> None:
        calls: list[str] = []

        def handler(request: httpx.Request) -> httpx.Response:
            calls.append(request.url.path)
            return httpx.Response(
                403,
                headers={
                    "X-RateLimit-Remaining": "0",
                    "X-RateLimit-Reset": "1799999999",
                },
                json={"message": "API rate limit exceeded"},
            )

        items = parse_trending_html(SAMPLE_TRENDING_HTML)
        with httpx.Client(transport=httpx.MockTransport(handler)) as http:
            api = GitHubAPIClient(token=None, client=http)
            _, enriched_count, degraded_count = api.enrich_items(items)

        self.assertTrue(api.rate_limited)
        self.assertEqual(enriched_count, 0)
        self.assertEqual(degraded_count, 3)
        self.assertEqual(calls, ["/repos/acme/one"])

    def test_run_scraper_end_to_end_and_idempotency(self) -> None:
        def html_handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, text=SAMPLE_TRENDING_HTML)

        def api_ok_handler(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/repos/acme/one":
                return httpx.Response(
                    200,
                    json={
                        "homepage": "https://one.dev",
                        "stargazers_count": 12400,
                        "forks_count": 1030,
                        "open_issues_count": 5,
                        "license": {"spdx_id": "Apache-2.0"},
                        "topics": ["cli", "python"],
                        "created_at": "2026-01-01T00:00:00Z",
                        "pushed_at": "2026-12-20T00:00:00Z",
                        "default_branch": "develop",
                    },
                )
            if request.url.path == "/repos/acme/one/releases/latest":
                return httpx.Response(200, json={"tag_name": "v3.0.0"})
            return httpx.Response(404, json={"message": "Not Found"})

        def api_limited_handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                403,
                headers={"X-RateLimit-Remaining": "0"},
                text=json.dumps({"message": "rate limit exceeded"}),
            )

        with httpx.Client(transport=httpx.MockTransport(html_handler)) as html_client:
            with httpx.Client(transport=httpx.MockTransport(api_ok_handler)) as api_http:
                api = GitHubAPIClient(client=api_http)
                res1 = run_scraper(
                    snapshot_date="2026-12-21",
                    db_path=self.trending_db,
                    http_client=html_client,
                    api_client=api,
                )
            self.assertEqual(res1["saved_count"], 3)
            self.assertEqual(res1["enriched_count"], 1)
            self.assertEqual(res1["degraded_count"], 2)

            # Second run on same date hits rate limit; snapshots stay deduplicated and enriched fields persist.
            with httpx.Client(transport=httpx.MockTransport(api_limited_handler)) as api_http2:
                api2 = GitHubAPIClient(client=api_http2)
                res2 = run_scraper(
                    snapshot_date="2026-12-21",
                    db_path=self.trending_db,
                    http_client=html_client,
                    api_client=api2,
                )
            self.assertEqual(res2["saved_count"], 3)
            self.assertEqual(res2["enriched_count"], 0)
            self.assertEqual(res2["degraded_count"], 3)

        merged = backend_db.get_merged_trending_list(
            snapshot_date="2026-12-21",
            trending_db_path=self.trending_db,
            notes_db_path=self.notes_db,
        )
        self.assertEqual(len(merged["items"]), 3)

        detail = backend_db.get_merged_repo_detail(
            "acme/one",
            trending_db_path=self.trending_db,
            notes_db_path=self.notes_db,
        )
        assert detail is not None
        self.assertEqual(len(detail["snapshots"]), 1)
        self.assertEqual(detail["repo"]["topics"], ["cli", "python"])
        self.assertEqual(detail["repo"]["latest_release"], "v3.0.0")
        self.assertEqual(detail["repo"]["default_branch"], "develop")
        self.assertEqual(detail["repo"]["license"], "Apache-2.0")

        # Empty HTML must fail loudly instead of silently saving 0 rows.
        def empty_handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, text="<html><body>empty</body></html>")

        with httpx.Client(transport=httpx.MockTransport(empty_handler)) as empty_client:
            with self.assertRaises(RuntimeError):
                run_scraper(
                    snapshot_date="2026-12-21",
                    db_path=self.trending_db,
                    http_client=empty_client,
                    skip_api=True,
                )


if __name__ == "__main__":
    unittest.main()
