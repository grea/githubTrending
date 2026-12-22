"""Validation tests for Phase 3 GitHub Actions workflow."""

from __future__ import annotations

import unittest
from pathlib import Path

import yaml

PROJECT_ROOT = Path(__file__).resolve().parent.parent
WORKFLOW_PATH = PROJECT_ROOT / ".github" / "workflows" / "daily_fetch.yml"


class TestPhase3Workflow(unittest.TestCase):
    def setUp(self) -> None:
        self.raw_text = WORKFLOW_PATH.read_text(encoding="utf-8")
        self.data = yaml.safe_load(self.raw_text)

    def test_workflow_triggers_permissions_and_concurrency(self) -> None:
        self.assertTrue(WORKFLOW_PATH.is_file())
        self.assertIsInstance(self.data, dict)

        triggers = self.data.get("on") or self.data.get(True)
        self.assertIsInstance(triggers, dict)
        self.assertEqual(triggers["schedule"], [{"cron": "17 1 * * *"}])
        self.assertIn("workflow_dispatch", triggers)
        dispatch_inputs = triggers["workflow_dispatch"]["inputs"]
        self.assertIn("since", dispatch_inputs)
        self.assertIn("language", dispatch_inputs)

        self.assertEqual(self.data["permissions"], {"contents": "write"})
        concurrency = self.data["concurrency"]
        self.assertEqual(concurrency["group"], "daily-trending-fetch")
        self.assertIs(concurrency["cancel-in-progress"], False)

        job = self.data["jobs"]["fetch-trending"]
        self.assertEqual(job["runs-on"], "ubuntu-latest")
        checkout_step = job["steps"][0]
        self.assertEqual(checkout_step["with"]["fetch-depth"], 0)

    def test_workflow_scraper_step_and_zero_ai_dependency(self) -> None:
        steps = self.data["jobs"]["fetch-trending"]["steps"]
        scraper_step = next(
            step for step in steps if "scraper" in step.get("name", "").lower()
        )
        env = scraper_step["env"]
        self.assertEqual(env["GITHUB_TOKEN"], "${{ secrets.GITHUB_TOKEN }}")
        self.assertEqual(env["TZ"], "Asia/Shanghai")
        self.assertIn("inputs.since", env["INPUT_SINCE"])
        self.assertIn("inputs.language", env["INPUT_LANGUAGE"])

        run_cmd = scraper_step["run"]
        self.assertIn("python -m scraper.main", run_cmd)
        self.assertIn("test -s data/trending.db", run_cmd)
        self.assertIn("test ! -e data/trending.db-wal", run_cmd)
        self.assertIn("test ! -e data/trending.db-shm", run_cmd)

        # Ensure workflow_dispatch inputs are never interpolated directly into shell scripts.
        for step in steps:
            if "run" in step:
                self.assertNotIn("${{ inputs.", step["run"])

        # Cloud workflow must have zero LLM/AI secret dependencies.
        self.assertNotIn("LLM_", self.raw_text)
        self.assertNotIn("OPENAI_", self.raw_text)

    def test_workflow_git_commit_rebase_push_sequence(self) -> None:
        steps = self.data["jobs"]["fetch-trending"]["steps"]
        commit_step = next(
            step for step in steps if "commit" in step.get("name", "").lower()
        )
        run_cmd = commit_step["run"]

        self.assertIn("git status --porcelain -- data/trending.db", run_cmd)
        self.assertIn("git add data/trending.db", run_cmd)

        add_idx = run_cmd.index("git add data/trending.db")
        commit_idx = run_cmd.index("git commit -m")
        rebase_idx = run_cmd.index('git pull --rebase origin "${GITHUB_REF_NAME}"')
        push_idx = run_cmd.index('git push origin "HEAD:${GITHUB_REF_NAME}"')

        self.assertLess(add_idx, commit_idx)
        self.assertLess(commit_idx, rebase_idx)
        self.assertLess(rebase_idx, push_idx)


if __name__ == "__main__":
    unittest.main()
