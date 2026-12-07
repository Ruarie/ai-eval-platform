"""成功的空工作流不应充当实际完成部署的基准。"""

import json
from pathlib import Path
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[2]


class DeployedBaselineTest(unittest.TestCase):
    def call(self, runs, jobs):
        code = r"""
const find = require(process.argv[1]).findLastDeployment;
const data = JSON.parse(process.argv[2]);
const github = {rest: {actions: {
  listWorkflowRuns: async (args) => {
    if (args.workflow_id !== 'deploy.yml' || args.branch !== 'main' || args.status !== 'success') throw Error('wrong query');
    return {data: {workflow_runs: data.runs}};
  },
  listJobsForWorkflowRun: async (args) => ({data: {jobs: data.jobs[args.run_id] || []}}),
}}};
find(github, 'owner', 'repo').then(result => console.log(JSON.stringify(result))).catch(() => process.exit(1));
"""
        result = subprocess.run(["node", "-e", code, str(ROOT / "deploy/last_deployment.cjs"),
                                 json.dumps({"runs": runs, "jobs": jobs})],
                                capture_output=True, text=True, check=True)
        return json.loads(result.stdout)

    def test_ignores_skipped_or_failed_deploy_jobs_and_uses_actual_target(self):
        actual = "a" * 40
        result = self.call([{"id": 3, "head_sha": "f" * 40}, {"id": 2}, {"id": 1}], {
            "3": [{"name": f"Deploy {'f' * 40}", "status": "completed", "conclusion": "skipped"}],
            "2": [{"name": f"Deploy {'e' * 40}", "status": "completed", "conclusion": "failure"}],
            "1": [{"name": f"Deploy {actual}", "status": "completed", "conclusion": "success",
                   "completed_at": "2026-12-07T10:00:00Z"}],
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
                   "completed_at": "2026-12-07T10:00:00Z"}],
            "1": [{"name": f"Deploy {later}", "status": "completed", "conclusion": "success",
                   "completed_at": "2026-12-07T10:01:00Z"}],
        })
        self.assertEqual(result, later)

    def test_ambiguous_completion_times_fall_back_to_full_build(self):
        result = self.call([{"id": 1}, {"id": 2}], {
            str(index): [{"name": f"Deploy {sha * 40}", "status": "completed", "conclusion": "success",
                          "completed_at": "2026-12-07T10:00:00Z"}]
            for index, sha in ((1, "a"), (2, "b"))
        })
        self.assertEqual(result, "")

    def test_workflow_records_precise_target_in_deploy_job_name(self):
        workflow = (ROOT / ".github/workflows/deploy.yml").read_text(encoding="utf-8")
        self.assertIn("name: Deploy ${{ github.event.workflow_run.head_sha || github.sha }}", workflow)
        self.assertIn("deploy/last_deployment.cjs", workflow)
