"""用例 AI 作业的短请求轮询；入队不是生成成功，也不是模型质量失败。"""

from __future__ import annotations

import re
import time
from typing import Any

import requests

from .core import Api, CheckFailed

JOB_WAIT_S = 360.0
POLL_S = 1.0
# 与 API 错误契约同口径；不把形似错误码的任意上游值写入报告。
PUBLIC_ERROR_CODES = frozenset({
    "UNAUTHORIZED", "VALIDATION", "NOT_FOUND", "BUDGET_EXCEEDED", "CONCURRENCY",
    "WHITELIST", "NEED_APPROVAL", "UPSTREAM", "TIMEOUT", "INTERNAL", "DENIED", "RATE_LIMITED",
})


class CaseJobError(CheckFailed):
    """保留作业 ID 与执行阶段，不输出上游正文、请求参数或连接信息。"""

    def __init__(self, message: str, *, phase: str, job_id: str | None = None,
                 code: str | None = None, status: int | None = None):
        super().__init__(message, {"phase": phase, "job_id": job_id, "code": code, "http_status": status})


def error_code(error: Any) -> str | None:
    """只透出规范错误码，不把未经检查的上游字符串写进报告。"""
    code = error.get("code") if isinstance(error, dict) else None
    return code if isinstance(code, str) and code in PUBLIC_ERROR_CODES else None


def run_case_job(
    api: Api, kind: str, payload: dict, *, wait_s: float = JOB_WAIT_S,
) -> tuple[str, dict]:
    """只提交一次；限定单次查询时间和总等待时间，成功才读取结果。"""
    if kind not in {"generate", "compare"}:
        raise ValueError("不支持的用例生成作业类型")
    deadline = time.monotonic() + wait_s
    try:
        response = api.post(f"/api/case-sets/ai-{kind}", payload, timeout=min(20.0, wait_s))
    except requests.RequestException as exc:
        raise CaseJobError("入队请求未确认，请核对生成记录；未自动重试", phase="enqueue") from exc
    if response.status != 202:
        raise CaseJobError(f"入队失败（HTTP {response.status}）", phase="enqueue",
                           status=response.status, code=error_code(response.body))
    job_id = response.body.get("job_id") if isinstance(response.body, dict) else None
    if not isinstance(job_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", job_id):
        raise CaseJobError("入队响应缺少有效作业 ID", phase="enqueue")

    while (remaining := deadline - time.monotonic()) > 0:
        try:
            response = api.get(f"/api/case-sets/ai-jobs/{job_id}", timeout=min(20.0, remaining))
        except requests.Timeout:
            # 查询为只读；单次超时允许在总预算内继续取同一作业，不重复入队。
            time.sleep(min(POLL_S, max(0, deadline - time.monotonic())))
            continue
        except requests.RequestException as exc:
            raise CaseJobError("查询作业失败；请在生成记录查看该作业", phase="poll", job_id=job_id) from exc
        if response.status != 200:
            raise CaseJobError(f"查询作业失败（HTTP {response.status}）", phase="poll", job_id=job_id,
                               status=response.status, code=error_code(response.body))
        body = response.body
        if not isinstance(body, dict) or body.get("job_id") != job_id or body.get("kind") != kind:
            raise CaseJobError("作业状态与请求不匹配", phase="poll", job_id=job_id)
        status = body.get("status")
        if status == "succeeded" and isinstance(body.get("result"), dict):
            return job_id, body["result"]
        if status == "failed":
            code = error_code(body.get("error"))
            raise CaseJobError(f"后台生成失败（{code or '未提供错误码'}）", phase="execute", job_id=job_id, code=code)
        if status not in ("queued", "running"):
            raise CaseJobError("作业状态或结果不完整", phase="poll", job_id=job_id)
        time.sleep(min(POLL_S, max(0, deadline - time.monotonic())))
    raise CaseJobError("本地等待超时；后台作业可能仍在执行", phase="wait_timeout", job_id=job_id)
