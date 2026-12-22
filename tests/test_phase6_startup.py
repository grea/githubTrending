"""Phase 6 tests for the one-click local startup script (scripts/start_local.sh)."""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
START_SCRIPT = PROJECT_ROOT / "scripts" / "start_local.sh"
ENV_EXAMPLE = PROJECT_ROOT / ".env.example"

_NEEDS_NODE = shutil.which("node") is None or shutil.which("npm") is None


def _make_python_shim(venv_dir: Path) -> None:
    """Create a .venv/bin/python shim forwarding to the current interpreter."""
    bin_dir = venv_dir / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    shim = bin_dir / "python"
    shim.write_text(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n')
    shim.chmod(shim.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def _make_fake_root(tmp_path: Path, *, with_git: bool = False) -> Path:
    """Build a minimal repo skeleton the startup script can pass pre-checks on."""
    root = tmp_path / "repo"
    (root / "scripts").mkdir(parents=True)
    shutil.copy2(START_SCRIPT, root / "scripts" / "start_local.sh")
    shutil.copy2(ENV_EXAMPLE, root / ".env.example")
    (root / "requirements.txt").write_text("")
    (root / "frontend" / "node_modules").mkdir(parents=True)
    (root / "frontend" / "package.json").write_text('{"name": "fake", "private": true}')
    # Stub the vite binary so the dependency-completeness pre-check passes;
    # --check mode never actually launches services.
    vite_bin = root / "frontend" / "node_modules" / "vite" / "bin"
    vite_bin.mkdir(parents=True)
    (vite_bin / "vite.js").write_text("// stub for phase6 tests\n")
    _make_python_shim(root / ".venv")
    if with_git:
        subprocess.run(["git", "init", "-q", "-b", "main"], cwd=root, check=True)
        subprocess.run(
            ["git", "config", "user.name", "phase6-test"], cwd=root, check=True
        )
        subprocess.run(
            ["git", "config", "user.email", "phase6@test.local"], cwd=root, check=True
        )
    return root


def _run_script(root: Path, *args: str, timeout: int = 120) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["bash", "scripts/start_local.sh", *args],
        cwd=root,
        capture_output=True,
        text=True,
        timeout=timeout,
    )


class TestPhase6StartupScript(unittest.TestCase):
    def test_script_is_executable_and_syntax_valid(self) -> None:
        self.assertTrue(START_SCRIPT.is_file())
        self.assertTrue(
            os.access(START_SCRIPT, os.X_OK),
            "scripts/start_local.sh should carry the executable bit",
        )
        res = subprocess.run(
            ["bash", "-n", str(START_SCRIPT)], capture_output=True, text=True
        )
        self.assertEqual(res.returncode, 0, res.stderr)

    def test_help_exits_zero_without_side_effects(self) -> None:
        res = _run_script(PROJECT_ROOT, "--help")
        self.assertEqual(res.returncode, 0, res.stderr)
        for expected in ("--no-sync", "--prod", "--check", "BACKEND_PORT"):
            self.assertIn(expected, res.stdout)
        # Usage text must not leak shell implementation details.
        self.assertNotIn("set -euo pipefail", res.stdout)

    def test_unknown_flag_rejected_with_usage(self) -> None:
        res = _run_script(PROJECT_ROOT, "--definitely-not-a-flag")
        self.assertEqual(res.returncode, 2)
        self.assertIn("未知参数", res.stderr)
        self.assertIn("用法", res.stderr)

    @unittest.skipIf(_NEEDS_NODE, "node/npm not available")
    def test_check_mode_bootstraps_env_and_honors_no_sync(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = _make_fake_root(Path(tmp))

            res = _run_script(root, "--check", "--no-sync")
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

            # .env was bootstrapped from .env.example
            env_file = root / ".env"
            self.assertTrue(env_file.is_file())
            self.assertEqual(env_file.read_text(), (root / ".env.example").read_text())
            self.assertIn("已从 .env.example 初始化", res.stdout)
            self.assertIn("环境检查完成", res.stdout)
            # --no-sync must skip the git pull step entirely
            self.assertNotIn("git pull", res.stdout)

            # An existing .env must never be overwritten
            (root / ".env").write_text("LLM_MODEL=custom-model\n")
            res2 = _run_script(root, "--check", "--no-sync")
            self.assertEqual(res2.returncode, 0, res2.stdout + res2.stderr)
            self.assertEqual((root / ".env").read_text(), "LLM_MODEL=custom-model\n")
            self.assertNotIn("已从 .env.example 初始化", res2.stdout)

    @unittest.skipIf(
        _NEEDS_NODE or shutil.which("git") is None, "node/npm/git not available"
    )
    def test_check_mode_fast_forwards_from_local_remote(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            remote = tmp_path / "remote.git"
            subprocess.run(
                ["git", "init", "-q", "--bare", "-b", "main", str(remote)], check=True
            )
            root = _make_fake_root(tmp_path, with_git=True)
            (root / "data").mkdir()
            (root / "data" / "seed.txt").write_text("v1\n")
            subprocess.run(["git", "add", "-A"], cwd=root, check=True)
            subprocess.run(
                ["git", "commit", "-q", "-m", "seed"], cwd=root, check=True
            )
            subprocess.run(
                ["git", "remote", "add", "origin", str(remote)], cwd=root, check=True
            )
            subprocess.run(
                ["git", "push", "-q", "-u", "origin", "main"], cwd=root, check=True
            )

            # Advance the remote so the script's pull has something to fast-forward.
            seed = tmp_path / "seed-clone"
            subprocess.run(["git", "clone", "-q", str(remote), str(seed)], check=True)
            (seed / "data" / "new_from_remote.txt").write_text("v2\n")
            subprocess.run(["git", "add", "-A"], cwd=seed, check=True)
            subprocess.run(
                [
                    "git",
                    "-c",
                    "user.name=remote",
                    "-c",
                    "user.email=remote@test.local",
                    "commit",
                    "-q",
                    "-m",
                    "remote update",
                ],
                cwd=seed,
                check=True,
            )
            subprocess.run(["git", "push", "-q", "origin", "main"], cwd=seed, check=True)

            res = _run_script(root, "--check")
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            self.assertIn("同步最新数据", res.stdout)
            self.assertTrue(
                (root / "data" / "new_from_remote.txt").is_file(),
                "git pull --ff-only should have fast-forwarded the working tree",
            )

    @unittest.skipIf(_NEEDS_NODE, "node/npm not available")
    def test_check_mode_warns_and_continues_outside_git_repo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = _make_fake_root(Path(tmp))
            inside_git = (
                subprocess.run(
                    ["git", "rev-parse", "--git-dir"],
                    cwd=root,
                    capture_output=True,
                ).returncode
                == 0
            )
            if inside_git:
                self.skipTest("system temp dir happens to live inside a git work tree")

            res = _run_script(root, "--check")
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            self.assertIn("不是 Git 仓库", res.stdout)
            self.assertIn("环境检查完成", res.stdout)

    def test_prod_preview_subcommand_and_backend_port_proxy(self) -> None:
        script_text = START_SCRIPT.read_text(encoding="utf-8")
        self.assertIn('export BACKEND_PORT="${BACKEND_PORT:-18000}"', script_text)
        self.assertIn('FRONTEND_PORT="${FRONTEND_PORT:-15173}"', script_text)
        self.assertIn('PREVIEW_PORT="${PREVIEW_PORT:-14173}"', script_text)
        self.assertIn('exec node "${VITE_BIN}" preview', script_text)

        vite_config = (PROJECT_ROOT / "frontend" / "vite.config.ts").read_text(
            encoding="utf-8"
        )
        self.assertIn("process.env.BACKEND_PORT", vite_config)
        self.assertIn("18000", vite_config)
        self.assertIn("15173", vite_config)
        self.assertIn("14173", vite_config)
        self.assertIn("preview:", vite_config)


if __name__ == "__main__":
    unittest.main()