"""在真实隔离 Git 历史验证手动发布的 CI 基准与允许路径。"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


class ManualCiGateTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="manual-ci-gate-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.git("init", "-q")
        self.git("config", "user.email", "ci-gate@example.invalid")
        self.git("config", "user.name", "CI Gate Test")
        self.write("backend/api/main.py", "tested")
        self.base = self.commit()

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.root, stderr=subprocess.PIPE).decode().strip()

    def write(self, name, content):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")

    def commit(self):
        self.git("add", ".")
        self.git("commit", "-qm", "fixture")
        return self.git("rev-parse", "HEAD")

    def run_gate(self, runs, target=None):
        return subprocess.run([sys.executable, "-B", str(ROOT / "deploy/manual_ci_gate.py"),
                               target or self.git("rev-parse", "HEAD"), "owner/repo"],
                              input=json.dumps(runs), capture_output=True, text=True, cwd=self.root)

    def successful(self, sha=None):
        return {"head_sha": sha or self.base, "head_branch": "main", "event": "push",
                "conclusion": "success", "head_repository": {"full_name": "owner/repo"}}

    def test_exact_success_and_tool_or_document_only_descendants_pass(self):
        self.assertEqual(self.run_gate([self.successful()]).returncode, 0)
        for name in ("tools/agent-eval/agent_eval/review.py", "docs/guide.md", "AGENTS.md",
                     "backend/api/README.md", ".github/workflows/agent-eval.yml"):
            self.write(name, "updated")
        self.commit()
        result = self.run_gate([self.successful()])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), self.base)

    def test_runtime_and_workflow_changes_and_reverted_runtime_are_rejected(self):
        self.write("backend/api/main.py", "not tested")
        self.commit()
        self.write("backend/api/main.py", "tested")
        self.commit()
        self.assertNotEqual(self.run_gate([self.successful()]).returncode, 0)
        current = self.git("rev-parse", "HEAD")
        self.write(".github/workflows/deploy.yml", "not tested")
        self.commit()
        self.assertNotEqual(self.run_gate([self.successful(current)]).returncode, 0)
        self.write("backend/media_mcp/app/SKILL.md", "runtime prompt")
        self.commit()
        self.assertNotEqual(self.run_gate([self.successful(current)]).returncode, 0)

    def test_wrong_source_status_and_nonancestor_are_rejected(self):
        for update in ({"event": "pull_request"}, {"head_branch": "other"},
                       {"conclusion": "failure"}, {"head_repository": {"full_name": "other/repo"}},
                       {"head_sha": "f" * 40}):
            with self.subTest(update=update):
                run = self.successful() | update
                self.assertNotEqual(self.run_gate([run]).returncode, 0)
        self.assertNotEqual(self.run_gate([]).returncode, 0)

    def test_unrelated_branch_success_is_not_a_main_ancestor(self):
        self.git("checkout", "-qb", "other")
        self.write("docs/other.md", "other branch")
        other = self.commit()
        self.git("checkout", "-q", "-")
        self.write("docs/main.md", "main branch")
        self.commit()
        self.assertNotEqual(self.run_gate([self.successful(other)]).returncode, 0)

    def test_target_must_equal_checked_out_commit(self):
        self.write("docs/guide.md", "new")
        self.commit()
        self.assertNotEqual(self.run_gate([self.successful()], target=self.base).returncode, 0)
