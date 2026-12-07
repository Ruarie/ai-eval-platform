#!/usr/bin/env python3
"""用固定合成候选演练质量报告与复核；不连接平台或供应商。"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from unittest.mock import Mock

from agent_eval.core import Api, Recorder, Response
from agent_eval.fixtures import by_id
from agent_eval.quality import run_quality
from agent_eval.review import summarize_reviews
from run import write_reports


def _case(module: str, title: str, steps: str, expected: str) -> dict[str, str]:
    """仅构造评测器消费的业务字段，不混入真实用户数据。"""
    return {
        "module": module, "submodule": module, "feature_point": title, "name": title,
        "precondition": "已准备本地合成测试数据", "steps": steps, "expected": expected,
        "strategy": "边界", "priority": "BJ", "test_type": "功能测试",
    }


def _completed_job(job_id: str, left: list[dict], right: list[dict], *, partial: bool = False) -> Response:
    """模拟一次异步双侧 Worker 的终态；其中一侧可保留部分候选。"""
    return Response(200, {
        "job_id": job_id, "kind": "compare", "status": "succeeded", "result": {"runs": [
            {"profile_id": "synthetic-a", "ok": True, "items": left, "generation_scope": {
                "batches": [{"status": "partial" if partial else "completed"}],
            }},
            {"profile_id": "synthetic-b", "ok": True, "items": right},
        ]},
    }, 0)


def _review_copy(output: Path, rows: list[dict]) -> None:
    """只在复核副本写预制结论；部分对照可展示单侧事实，但不计入配对。"""
    path = output / "results.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    if len(rows) != 4 or [row.get("execution") for row in rows] != [
        "complete", "complete", "partial", "complete",
    ]:
        raise RuntimeError("合成作业输出与演练预期不符")
    for row, covered, decisions, added in (
        (data["quality"][0], (True, False), ("edited",), 1),
        (data["quality"][1], (True, True), ("kept", "kept"), 0),
        (data["quality"][3], (True, False), ("edited",), 1),
    ):
        review = row["manual_review"]
        for branch, value in zip(review["branches"], covered, strict=True):
            branch["covered"] = value
        for item, decision in zip(review["candidates"], decisions, strict=True):
            item.update(source_supported=True, decision=decision)
        review["added_cases"] = added
    for name, payload in (
        ("reviewed.json", data),
        ("review-summary.json", summarize_reviews(data["quality"])),
    ):
        (output / name).write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def run_demo(output: Path) -> Path:
    """演练一个可比较的配对及一个单侧部分返回的配对。"""
    output.mkdir(parents=True, exist_ok=False)
    expiry = _case("短信登录", "验证码过期后提交", "1. 等待验证码过期\n2. 提交登录",
                   "提示验证码已过期，请重新获取")
    lockout = _case("短信登录", "连续错误锁定", "1. 连续输入错误验证码 5 次\n2. 再次登录",
                     "锁定账号 30 分钟，提示剩余解锁时间")
    refund = _case("订单退款", "超时未审批自动通过", "1. 发起退款\n2. 等待 48 小时不审批",
                   "退款申请自动通过")
    api = Mock(spec=Api)
    jobs = ("synthetic-sms", "synthetic-refund")
    api.post.side_effect = [Response(202, {"status": "queued", "job_id": job_id}, 0) for job_id in jobs]
    api.get.side_effect = [
        _completed_job(jobs[0], [expiry], [expiry, lockout]),
        _completed_job(jobs[1], [refund], [refund], partial=True),
    ]
    rec = Recorder()
    rows = run_quality(rec, api, fixtures=[by_id("login-sms"), by_id("order-refund")],
                       profile_ids=["synthetic-a", "synthetic-b"])
    report = write_reports(output, rec.checks, meta={
        "base": "无（内存模拟）", "user": "合成样例", "commit": "—", "version": "—",
        "model_mode": "离线合成演练",
        "notes": ["本文、规则分和预制复核结论仅供流程演练，不代表真实模型质量。"],
    }, quality=rows)
    _review_copy(output, rows)
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True, help="新的本地目录，不覆盖旧结果")
    args = parser.parse_args()
    try:
        path = run_demo(args.output_dir)
    except FileExistsError:
        parser.error("输出目录已存在，请选择新目录")
    print(f"离线合成演练已完成：{path}")


if __name__ == "__main__":
    main()
