"""在隔离 Git 仓库验证精确部署、分支保护与基准传递。"""

import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
BASH = shutil.which("bash") or "C:/Program Files/Git/bin/bash.exe"


@unittest.skipUnless(Path(BASH).exists(), "需要 Bash")
class DeployTargetGuardTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="deploy-target-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.git("init", "-b", "main")
        self.git("config", "user.name", "Deployment test")
        self.git("config", "user.email", "test@example.invalid")
        (self.root / "deploy").mkdir()
        (self.root / "bin").mkdir()
        python3 = self.root / "bin" / "python3"
        python3.write_text(
            '#!/usr/bin/env bash\nexec "' + sys.executable.replace("\\", "/") + '" "$@"\n',
            encoding="utf-8",
        )
        python3.chmod(0o755)
        (self.root / "deploy" / "plan_services.py").write_text(
            "import json, pathlib, sys\n"
            "pathlib.Path('.observed-base').write_text(sys.argv[sys.argv.index('--base') + 1])\n"
            "print(json.dumps({'build_services': [], 'deploy_services': []}))\n",
            encoding="utf-8",
        )
        shutil.copyfile(ROOT / "deploy/deploy.sh", self.root / "deploy" / "deploy.sh")
        (self.root / "example.txt").write_text("main\n", encoding="utf-8")
        self.git("add", "deploy", "example.txt")
        self.git("commit", "-m", "baseline")
        self.target = self.git("rev-parse", "HEAD")
        self.marker = self.root / ".deploy-success-sha"
        self.marker.write_text("previous-success\n", encoding="utf-8")

    def git(self, *args):
        return subprocess.run(
            ["git", *args], cwd=self.root, check=True, capture_output=True, text=True,
            encoding="utf-8",
        ).stdout.strip()

    def deploy(self, *, target=None, base=None, current_head=False, reload_script=False):
        env = {
            **os.environ,
            "APP_DIR": self.root.as_posix(),
            "DEPLOY_LOCK_ACQUIRED": "1",
            "FORCE_REDEPLOY": "0",
            "PYTHONIOENCODING": "utf-8",
            "PATH": str(self.root / "bin") + os.pathsep + os.environ["PATH"],
        }
        env.pop("DEPLOY_SCRIPT_RELOADED", None)
        env.pop("DEPLOY_COMMIT", None)
        env.pop("DEPLOY_BASE_COMMIT", None)
        env.pop("DEPLOY_CURRENT_HEAD", None)
        if not reload_script:
            env["DEPLOY_SCRIPT_RELOADED"] = "1"
        if target is not None:
            env["DEPLOY_COMMIT"] = target
        if base is not None:
            env["DEPLOY_BASE_COMMIT"] = base
        if current_head:
            env["DEPLOY_CURRENT_HEAD"] = "1"
        return subprocess.run(
            [BASH, (ROOT / "deploy/deploy.sh").as_posix()], env=env,
            capture_output=True, text=True, encoding="utf-8", timeout=20,
        )

    def test_exact_target_on_development_branch_fails_without_marking_success(self):
        self.git("switch", "-c", "feat/in-progress")
        (self.root / "example.txt").write_text("development\n", encoding="utf-8")
        self.git("commit", "-am", "development")
        development_head = self.git("rev-parse", "HEAD")
        lock = self.root / ".git" / "other-process.lock"
        lock.write_text("owned elsewhere", encoding="utf-8")

        result = self.deploy(target=self.target)

        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("精确目标", result.stderr, result.stdout + result.stderr)
        self.assertEqual(self.marker.read_text(encoding="utf-8"), "previous-success\n")
        self.assertEqual(self.git("branch", "--show-current"), "feat/in-progress")
        self.assertEqual(self.git("rev-parse", "HEAD"), development_head)
        self.assertTrue(lock.exists())

    def test_exact_target_does_not_overwrite_dirty_tracked_files(self):
        self.git("switch", "-c", "other")
        (self.root / "example.txt").write_text("target\n", encoding="utf-8")
        self.git("commit", "-am", "other target")
        target = self.git("rev-parse", "HEAD")
        self.git("switch", "main")
        (self.root / "example.txt").write_text("uncommitted\n", encoding="utf-8")

        result = self.deploy(target=target)

        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual((self.root / "example.txt").read_text(encoding="utf-8"), "uncommitted\n")
        self.assertEqual(self.git("rev-parse", "HEAD"), self.target)
        self.assertEqual(self.marker.read_text(encoding="utf-8"), "previous-success\n")

    def assert_untracked_file_is_preserved(self, ignored):
        self.git("switch", "-c", "other")
        (self.root / "collision.txt").write_text("target\n", encoding="utf-8")
        self.git("add", "collision.txt")
        self.git("commit", "-m", "target file")
        target = self.git("rev-parse", "HEAD")
        self.git("switch", "main")
        (self.root / "collision.txt").write_text("user data\n", encoding="utf-8")

        if ignored:
            (self.root / ".git" / "info" / "exclude").write_text("collision.txt\n", encoding="utf-8")
        result = self.deploy(target=target)
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual((self.root / "collision.txt").read_text(encoding="utf-8"), "user data\n")
        self.assertEqual(self.git("rev-parse", "HEAD"), self.target)
        self.assertEqual(self.marker.read_text(encoding="utf-8"), "previous-success\n")

    def test_exact_target_does_not_overwrite_untracked_files(self):
        self.assert_untracked_file_is_preserved(ignored=False)

    def test_exact_target_does_not_overwrite_ignored_files(self):
        self.assert_untracked_file_is_preserved(ignored=True)

    def test_exact_target_does_not_replace_untracked_parent_file(self):
        self.git("switch", "-c", "other")
        (self.root / "folder").mkdir()
        (self.root / "folder" / "target.txt").write_text("target\n", encoding="utf-8")
        self.git("add", "folder")
        self.git("commit", "-m", "target path")
        target = self.git("rev-parse", "HEAD")
        self.git("switch", "main")
        (self.root / "folder").write_text("user data\n", encoding="utf-8")

        result = self.deploy(target=target)

        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual((self.root / "folder").read_text(encoding="utf-8"), "user data\n")
        self.assertEqual(self.git("rev-parse", "HEAD"), self.target)
        self.assertEqual(self.marker.read_text(encoding="utf-8"), "previous-success\n")

    def test_exact_target_with_new_files_can_be_deployed(self):
        self.git("switch", "-c", "other")
        (self.root / "folder").mkdir()
        (self.root / "folder" / "target.txt").write_text("target\n", encoding="utf-8")
        self.git("add", "folder")
        self.git("commit", "-m", "target path")
        target = self.git("rev-parse", "HEAD")
        self.git("switch", "main")

        result = self.deploy(target=target)

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual((self.root / "folder" / "target.txt").read_text(encoding="utf-8"), "target\n")
        self.assertEqual(self.git("rev-parse", "HEAD"), target)

    def test_explicit_empty_base_does_not_fall_back_to_server_marker(self):
        result = self.deploy(target=self.target, base="")

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual((self.root / ".observed-base").read_text(encoding="utf-8"), "")
        self.assertEqual(self.marker.read_text(encoding="utf-8"), self.target + "\n")

    def test_missing_base_falls_back_to_server_marker(self):
        result = self.deploy(target=self.target)

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual((self.root / ".observed-base").read_text(encoding="utf-8"), "previous-success")

    def test_manual_development_branch_without_target_retains_existing_behavior(self):
        self.git("switch", "-c", "feat/manual")
        result = self.deploy()

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.git("branch", "--show-current"), "feat/manual")
        self.assertEqual(self.marker.read_text(encoding="utf-8"), self.target + "\n")

    def test_exact_target_accepts_detached_head_when_equal(self):
        self.git("switch", "--detach", self.target)
        result = self.deploy(target=self.target)

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.marker.read_text(encoding="utf-8"), self.target + "\n")

    def test_deploy_current_head_deploys_rollback_target_without_syncing_origin(self):
        """回滚到旧提交后显式部署 HEAD，不能被脚本重新同步回坏提交。"""
        (self.root / "example.txt").write_text("bad release\n", encoding="utf-8")
        self.git("commit", "-am", "bad release")
        self.git("reset", "--hard", self.target)
        self.marker.write_text(self.target + "\n", encoding="utf-8")
        # 把成功标记改成新坏提交，模拟回滚前已发布坏版本的场景。
        self.marker.write_text("bad-release-sha\n", encoding="utf-8")

        result = self.deploy(current_head=True)

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.git("rev-parse", "HEAD"), self.target)
        self.assertEqual(self.marker.read_text(encoding="utf-8"), self.target + "\n")

    def test_deploy_current_head_survives_script_reload(self):
        """手动回滚启用真实脚本重载时，已解析的 DEPLOY_COMMIT 不应触发冲突。"""
        (self.root / "example.txt").write_text("bad release\n", encoding="utf-8")
        self.git("commit", "-am", "bad release")
        self.git("reset", "--hard", self.target)
        self.marker.write_text("bad-release-sha\n", encoding="utf-8")

        result = self.deploy(current_head=True, reload_script=True)

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("重新加载当前提交的部署脚本", result.stdout)
        self.assertEqual(self.git("rev-parse", "HEAD"), self.target)
        self.assertEqual(self.marker.read_text(encoding="utf-8"), self.target + "\n")


if __name__ == "__main__":
    unittest.main()
