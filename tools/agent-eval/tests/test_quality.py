"""在纯内存响应中验证异步契约、双侧评测和人工核对；不连接供应商。"""

from hashlib import sha256
from unittest import TestCase, mock

from agent_eval.branch_gold import BRANCHES, review_packet
from agent_eval.core import Recorder, Response
from agent_eval.fixtures import FIXTURES, by_id
from agent_eval.quality import run_quality
from agent_eval.report import render_markdown
from agent_eval.review import summarize_review


def response(body: dict, status: int = 200) -> Response:
    """构造不含真实账号、凭据或网络 I/O 的评测输入。"""
    return Response(status, body, 0)


def candidate() -> dict:
    """标题里的字样不作为分支证据，过期分支要求条件、预期同时命中。"""
    return {"name": "验证码过期和错误五次", "strategy": "边界", "priority": "BJ",
            "module": "登录", "submodule": "短信验证", "feature_point": "验证码有效期",
            "steps": "1. 等待验证码过期\n2. 提交验证码", "precondition": "先获取验证码",
            "expected": "提示验证码已过期，请重新获取", "pending_complete": False}


class QualitySuite(TestCase):
    """使用真实评分函数和模拟 HTTP 作业状态，不要误用同步响应。"""

    def setUp(self):
        """每个用例固定一个明确的入队回执和离线时间。"""
        self.api = mock.Mock()
        self.api.post.return_value = response({"job_id": "job-abc", "status": "queued"}, 202)
        self.recorder = Recorder()
        self.fixture = by_id("login-sms")

    @mock.patch("agent_eval.jobs.time.sleep")
    def test_waits_for_real_result_then_scores(self, sleep):
        """正常 202 不判失败，只有 queued、running 之后的 result 才是候选。"""
        self.api.get.side_effect = [
            response({"job_id": "job-abc", "kind": "generate", "status": status})
            for status in ("queued", "running")
        ] + [response({"job_id": "job-abc", "kind": "generate", "status": "succeeded",
                       "result": {"items": [candidate()]}})]
        report, = run_quality(self.recorder, self.api, fixtures=[self.fixture])
        self.api.post.assert_called_once()
        self.assertEqual(self.api.get.call_count, 3)
        self.assertEqual(sleep.call_count, 2)
        self.assertEqual((report["execution"], report["total"]), ("complete", 1))
        self.assertEqual([branch["candidate_hints"] for branch in report["manual_review"]["branches"]], [[1], []])
        self.assertIsNone(report["manual_review"]["added_cases"])
        self.assertIsNone(summarize_review(report)["missed_key_branches"])
        self.assertEqual([check.suite for check in self.recorder.checks], ["quality_execution", "quality_rules"])

    def test_same_input_for_both_profiles_failed_side_does_not_score(self):
        """只发一份来源和策略；服务端倒序返回 A/B 时仍按请求归因。"""
        self.api.get.return_value = response({"job_id": "job-abc", "kind": "compare", "status": "succeeded", "result": {
            "runs": [{"profile_id": "right", "ok": False, "error": {"code": "UPSTREAM", "message": "不回显"}},
                     {"profile_id": "left", "ok": True, "model": "demo-a", "elapsed_ms": 123, "items": [candidate()]}],
        }})
        lhs, rhs = run_quality(self.recorder, self.api, fixtures=[self.fixture], profile_ids=["left", "right"])
        path, payload = self.api.post.call_args.args
        self.assertTrue(path.endswith("/ai-compare"))
        self.assertEqual(payload["profile_ids"], ["left", "right"])
        self.assertEqual(payload["source_text"], self.fixture["text"])
        self.assertEqual(payload["source_sha256"], sha256(self.fixture["text"].encode()).hexdigest())
        self.assertEqual(lhs["strategy_weights"], rhs["strategy_weights"])
        self.assertEqual((lhs["side"], lhs["model"], lhs["elapsed_ms"]), ("A", "demo-a", 123))
        self.assertEqual((rhs["side"], rhs["error_code"], rhs["score"]), ("B", "UPSTREAM", None))
        self.assertEqual(self.recorder.checks[0].status, "fail")

    def test_partial_result_never_passes_full_quality_gate(self):
        """截断抢救候选仍可核对，但不作为评测通过。"""
        self.api.get.return_value = response({"job_id": "job-abc", "kind": "generate", "status": "succeeded", "result": {
            "items": [candidate()], "generation_scope": {"batches": [{"status": "partial"}]},
        }})
        report, = run_quality(self.recorder, self.api, fixtures=[self.fixture])
        self.assertEqual(report["execution"], "partial")
        self.assertEqual(report["total"], 1)
        self.assertEqual(self.recorder.counts()["fail"], 1)
        self.assertEqual(len(self.recorder.checks), 1)

    def test_enqueue_and_terminal_failures_remain_unscored(self):
        """报告区分入队失败和 Worker 执行失败，均不写入上游原文或零分。"""
        self.api.post.return_value = response({"code": "VALIDATION", "message": "不可回显"}, 400)
        enqueued, = run_quality(self.recorder, self.api, fixtures=[self.fixture])
        self.api.get.assert_not_called()
        self.assertEqual((enqueued["execution"], enqueued["error_code"], enqueued["score"]),
                         ("enqueue", "VALIDATION", None))
        self.api.post.return_value = response({"job_id": "job-abc", "status": "queued"}, 202)
        self.api.get.return_value = response({"job_id": "job-abc", "kind": "generate", "status": "failed",
                                             "error": {"code": "UPSTREAM", "message": "不可回显"}})
        failed, = run_quality(self.recorder, self.api, fixtures=[self.fixture])
        self.assertEqual((failed["execution"], failed["job_id"], failed["score"]),
                         ("execute", "job-abc", None))
        report = render_markdown(self.recorder.checks, meta={}, quality=[enqueued, failed])
        self.assertIn("入队未确认 / VALIDATION | —", report)
        self.assertIn("生成失败 / UPSTREAM | —", report)
        self.assertNotIn("不可回显", report)

    @mock.patch("agent_eval.jobs.time.sleep")
    @mock.patch("agent_eval.jobs.time.monotonic", side_effect=[0, 0, 0, 3])
    def test_timeout_never_reposts_or_creates_quality_score(self, _clock, _sleep):
        """客户端等不到结果只留下 ID，不能把在途作业当失败质量或重发。"""
        self.api.get.return_value = response({"job_id": "job-abc", "kind": "generate", "status": "running"})
        report, = run_quality(self.recorder, self.api, fixtures=[self.fixture], wait_s=2)
        self.api.post.assert_called_once()
        self.assertEqual((report["execution"], report["job_id"], report["score"]), ("wait_timeout", "job-abc", None))

    def test_fixture_quotes_and_manual_counts(self):
        """人工记录方可统计关键分支缺口、无依据和改写量；未知不算作零。"""
        self.assertEqual(len(BRANCHES), 6)
        for fixture in FIXTURES:
            review_packet(fixture, [candidate()], [])
        review = review_packet(self.fixture, [candidate()], [])
        for branch, covered in zip(review["branches"], (True, False), strict=True):
            branch["covered"] = covered
        review["candidates"][0].update({"source_supported": False, "decision": "edited"})
        review["added_cases"] = 0
        summarized = summarize_review({"execution": "complete", "manual_review": review})
        self.assertEqual([summarized[key] for key in ("missed_key_branches", "unsupported_cases", "edited_cases", "added_cases")], [1, 1, 1, 0])
