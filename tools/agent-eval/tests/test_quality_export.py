"""质量评测的落盘证据：不使用真实账号、网络或模型。"""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, mock

import requests
from agent_eval.core import Recorder, Response
from agent_eval.fixtures import by_id
from agent_eval.quality import run_quality
from agent_eval.review import summarize_review
from run import write_reports


class QualityExportTest(TestCase):
    def setUp(self):
        self.api = mock.Mock()
        self.api.post.return_value = Response(202, {"job_id": "job-safe"}, 0)
        self.fixture = by_id("login-sms")
        self.recorder = Recorder()

    def _reports(self, reports: list[dict]) -> str:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            markdown = write_reports(root, self.recorder.checks, meta={}, quality=reports)
            return markdown.read_text(encoding="utf-8") + (root / "results.json").read_text(encoding="utf-8")

    def test_poll_failure_saves_phase_and_id_without_raw_transport(self):
        """读失败不能重发入队，异常里的账号信息不写进两种报告。"""
        self.api.get.side_effect = requests.ConnectionError("https://local:SYNTH_AUTH_MARKER@example.invalid")
        rows = run_quality(self.recorder, self.api, fixtures=[self.fixture])
        self.api.post.assert_called_once()
        self.assertEqual((rows[0]["execution"], rows[0]["job_id"], rows[0]["score"]), ("poll", "job-safe", None))
        artifacts = self._reports(rows)
        self.assertIn("查询失败", artifacts)
        self.assertNotIn("SYNTH_AUTH_MARKER", artifacts)
        self.assertNotIn("example.invalid", artifacts)

    def test_non_contract_error_codes_are_not_exported(self):
        """看起来像全大写错误码的上游任意值也不应写进报告。"""
        self.api.get.return_value = Response(200, {
            "job_id": "job-safe", "kind": "generate", "status": "failed",
            "error": {"code": "SYNTH_NON_CONTRACT_MARKER", "message": "SYNTH_RAW_ERROR"},
        }, 0)
        rows = run_quality(self.recorder, self.api, fixtures=[self.fixture])
        self.assertEqual(rows[0]["execution"], "execute")
        self.assertIsNone(rows[0]["error_code"])
        artifacts = self._reports(rows)
        self.assertNotIn("SYNTH_NON_CONTRACT_MARKER", artifacts)
        self.assertNotIn("SYNTH_RAW_ERROR", artifacts)

    def test_malformed_candidate_is_not_copied_to_artifacts(self):
        """用例业务字段应为文本；意外出现的对象不作为正文或质量证据。"""
        self.api.get.return_value = Response(200, {
            "job_id": "job-safe", "kind": "generate", "status": "succeeded",
            "result": {"items": [{"name": "短信验证码过期", "expected": {"api_key": "SYNTH_OBJECT_MARKER"}}]},
        }, 0)
        rows = run_quality(self.recorder, self.api, fixtures=[self.fixture])
        self.assertEqual(rows[0]["execution"], "invalid_result")
        self.assertIsNone(rows[0]["score"])
        self.assertNotIn("SYNTH_OBJECT_MARKER", self._reports(rows))

    def test_malformed_model_metadata_is_not_copied_to_artifacts(self):
        """非契约类型的模型与耗时元数据保留为未知，不复制嵌套内容。"""
        self.api.get.return_value = Response(200, {
            "job_id": "job-safe", "kind": "compare", "status": "succeeded",
            "result": {"runs": [
                {"profile_id": "left", "ok": True,
                 "model": {"secret": "SYNTH_MODEL_MARKER"},
                 "elapsed_ms": {"secret": "SYNTH_TIME_MARKER"},
                 "items": [{"name": "短信验证码过期", "expected": "提示过期"}]},
                {"profile_id": "right", "ok": False, "error": {"code": "UPSTREAM"}},
            ]},
        }, 0)
        left, _ = run_quality(self.recorder, self.api, fixtures=[self.fixture], profile_ids=["left", "right"])
        self.assertEqual(left["execution"], "complete")
        self.assertIsNone(left["model"])
        self.assertIsNone(left["elapsed_ms"])
        artifacts = self._reports([left])
        self.assertNotIn("SYNTH_MODEL_MARKER", artifacts)
        self.assertNotIn("SYNTH_TIME_MARKER", artifacts)

    def test_incomplete_human_review_preserves_unknown_for_its_own_metric(self):
        """已完整填写的指标与仍未知的指标分开，零只表示真实零。"""
        report = summarize_review({"execution": "complete", "manual_review": {
            "branches": [{"covered": True}, {"covered": None}],
            "candidates": [{"source_supported": True, "decision": "kept"},
                           {"source_supported": True, "decision": None}],
            "added_cases": 0,
        }})
        self.assertIsNone(report["missed_key_branches"])
        self.assertIsNone(report["edited_cases"])
        self.assertEqual(report["unsupported_cases"], 0)
        self.assertEqual(report["added_cases"], 0)
