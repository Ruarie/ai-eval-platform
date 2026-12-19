"""成功的空工作流不应充当实际完成部署的基准。"""

import json
from pathlib import Path
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[2]
VERIFIED = [{"name": "Deploy verified target", "status": "completed", "conclusion": "success"}]


class DeployedBaselineTest(unittest.TestCase):
    def call(self, runs, jobs, forbidden=()):
        code = r"""
const find = require(process.argv[1]).findLastDeployment;
const data = JSON.parse(process.argv[2]);
const github = {rest: {actions: {
  listWorkflowRuns: async (args) => {
    if (args.workflow_id !== 'deploy.yml' || args.branch !== 'main' || args.per_page !== 20) {
      throw Error('wrong query');
    }
    return {data: {workflow_runs: data.runs.filter(run =>
      !run.conclusion || args.status === 'completed' || run.conclusion === args.status)}};
  },
  listJobsForWorkflowRun: async (args) => {
    if (data.forbidden.includes(String(args.run_id))) throw Error('unexpected jobs query');
    return {data: {jobs: data.jobs[args.run_id] || []}};
  },
}}};
find(github, 'owner', 'repo').then(result => console.log(JSON.stringify(result))).catch(() => process.exit(1));
"""
        result = subprocess.run(["node", "-e", code, str(ROOT / "deploy/last_deployment.cjs"),
                                 json.dumps({"runs": runs, "jobs": jobs, "forbidden": list(forbidden)})],
                                capture_output=True, text=True, check=True)
        return json.loads(result.stdout)

    def test_workflow_level_skipped_runs_do_not_query_jobs(self):
        actual = "a" * 40
        result = self.call([
            {"id": 3, "conclusion": "skipped"},
            {"id": 2, "conclusion": "skipped"},
            {"id": 1, "conclusion": "success"},
        ], {
            "1": [{"name": f"Deploy {actual}", "status": "completed", "conclusion": "success",
                   "completed_at": "2026-12-07T10:00:00Z", "steps": VERIFIED}],
        }, forbidden=("3", "2"))
        self.assertEqual(result, actual)

    def test_recent_window_with_only_skipped_runs_falls_back_to_full_build(self):
        result = self.call([
            {"id": 2, "conclusion": "skipped"},
            {"id": 1, "conclusion": "skipped"},
        ], {}, forbidden=("2", "1"))
        self.assertEqual(result, "")

    def test_ignores_skipped_deploy_jobs_and_uses_actual_target(self):
        actual = "a" * 40
        result = self.call([{"id": 3, "head_sha": "f" * 40}, {"id": 2}, {"id": 1}], {
            "3": [{"name": f"Deploy {'f' * 40}", "status": "completed", "conclusion": "skipped"}],
            "2": [{"name": f"Deploy {'e' * 40}", "status": "completed", "conclusion": "skipped"}],
            "1": [{"name": f"Deploy {actual}", "status": "completed", "conclusion": "success",
                   "completed_at": "2026-12-07T10:00:00Z", "steps": VERIFIED}],
        })
        self.assertEqual(result, actual)

    def test_old_unknown_or_unfinished_jobs_fall_back_to_full_build(self):
        result = self.call([{"id": 1}, {"id": 2}, {"id": 3}], {
            "1": [{"name": "deploy", "status": "completed", "conclusion": "success"}],
            "2": [{"name": "Deploy not-a-sha", "status": "completed", "conclusion": "success"}],
            "3": [{"name": f"Deploy {'a' * 40}", "status": "in_progress", "conclusion": None}],
        })
        self.assertEqual(result, "")

    def test_completion_order_wins_over_workflow_creation_order(self):
        earlier, later = "a" * 40, "b" * 40
        result = self.call([{"id": 2}, {"id": 1}], {
            "2": [{"name": f"Deploy {earlier}", "status": "completed", "conclusion": "success",
                   "completed_at": "2026-12-07T10:00:00Z", "steps": VERIFIED}],
            "1": [{"name": f"Deploy {later}", "status": "completed", "conclusion": "success",
                   "completed_at": "2026-12-07T10:01:00Z", "steps": VERIFIED}],
        })
        self.assertEqual(result, later)

    def test_ambiguous_completion_times_fall_back_to_full_build(self):
        result = self.call([{"id": 1}, {"id": 2}], {
            str(index): [{"name": f"Deploy {sha * 40}", "status": "completed", "conclusion": "success",
                          "completed_at": "2026-12-07T10:00:00Z", "steps": VERIFIED}]
            for index, sha in ((1, "a"), (2, "b"))
        })
        self.assertEqual(result, "")

    def test_old_success_without_verified_step_is_not_a_baseline(self):
        result = self.call([{"id": 1}], {
            "1": [{"name": f"Deploy {'a' * 40}", "status": "completed", "conclusion": "success",
                   "completed_at": "2026-12-07T10:00:00Z",
                   "steps": [{"name": "Deploy to server", "status": "completed", "conclusion": "success"}]}],
        })
        self.assertEqual(result, "")

    def test_newer_unverified_success_invalidates_an_older_verified_baseline(self):
        result = self.call([{"id": 2}, {"id": 1}], {
            "2": [{"name": f"Deploy {'b' * 40}", "status": "completed", "conclusion": "success",
                   "completed_at": "2026-12-07T10:01:00Z"}],
            "1": [{"name": f"Deploy {'a' * 40}", "status": "completed", "conclusion": "success",
                   "completed_at": "2026-12-07T10:00:00Z", "steps": VERIFIED}],
        })
        self.assertEqual(result, "")

    def test_newer_failed_or_cancelled_deploy_invalidates_older_success(self):
        for conclusion in ("failure", "cancelled"):
            with self.subTest(conclusion=conclusion):
                result = self.call([{"id": 2, "conclusion": conclusion},
                                    {"id": 1, "conclusion": "success"}], {
                    "2": [{"name": f"Deploy {'b' * 40}", "status": "completed",
                           "conclusion": conclusion, "completed_at": "2026-12-07T10:01:00Z"}],
                    "1": [{"name": f"Deploy {'a' * 40}", "status": "completed",
                           "conclusion": "success", "completed_at": "2026-12-07T10:00:00Z",
                           "steps": VERIFIED}],
                })
                self.assertEqual(result, "")

    def test_newer_verified_success_restores_baseline_after_failure(self):
        result = self.call([{"id": 2, "conclusion": "success"},
                            {"id": 1, "conclusion": "failure"}], {
            "2": [{"name": f"Deploy {'b' * 40}", "status": "completed", "conclusion": "success",
                   "completed_at": "2026-12-07T10:01:00Z", "steps": VERIFIED}],
            "1": [{"name": f"Deploy {'a' * 40}", "status": "completed", "conclusion": "failure",
                   "completed_at": "2026-12-07T10:00:00Z"}],
        })
        self.assertEqual(result, "b" * 40)

    def test_incomplete_deploy_job_in_completed_run_is_not_trusted(self):
        result = self.call([{"id": 2}, {"id": 1}], {
            "2": [{"name": f"Deploy {'b' * 40}", "status": "in_progress", "conclusion": None}],
            "1": [{"name": f"Deploy {'a' * 40}", "status": "completed", "conclusion": "success",
                   "completed_at": "2026-12-07T10:00:00Z", "steps": VERIFIED}],
        })
        self.assertEqual(result, "")

    def test_failed_or_skipped_verified_step_is_not_a_baseline(self):
        for conclusion in ("failure", "skipped", None):
            with self.subTest(conclusion=conclusion):
                result = self.call([{"id": 1}], {
                    "1": [{"name": f"Deploy {'a' * 40}", "status": "completed", "conclusion": "success",
                           "completed_at": "2026-12-07T10:00:00Z",
                           "steps": [{"name": "Deploy verified target", "status": "completed",
                                      "conclusion": conclusion}]}],
                })
                self.assertEqual(result, "")

    def test_workflow_records_precise_target_in_deploy_job_name(self):
        workflow = (ROOT / ".github/workflows/deploy.yml").read_text(encoding="utf-8")
        self.assertIn("name: Deploy ${{ github.event.workflow_run.head_sha || github.sha }}", workflow)
        self.assertIn("deploy/last_deployment.cjs", workflow)
        self.assertIn("name: Deploy verified target", workflow)
        self.assertIn("hasDeploymentSafetyContract", workflow)

    def test_target_script_must_advertise_compatible_deployment_safety_contract(self):
        code = r"""
const m = require(process.argv[1]);
const supports = typeof m.hasDeploymentSafetyContract === 'function' && m.hasDeploymentSafetyContract(process.argv[2]);
process.exit(supports ? 0 : 1);
"""
        script = (ROOT / "deploy/deploy.sh").read_text(encoding="utf-8")
        module = str(ROOT / "deploy/last_deployment.cjs")
        for text, expected in ((script, 0), (script.replace("# DEPLOY_SAFETY_CONTRACT=1", ""), 1)):
            with self.subTest(expected=expected):
                result = subprocess.run(["node", "-e", code, module, text], capture_output=True)
                self.assertEqual(result.returncode, expected)
