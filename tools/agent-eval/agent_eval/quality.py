"""通过正常异步链路评测固定题库；执行状态与启发式质量分独立记录。"""

from __future__ import annotations

from collections.abc import Callable
from hashlib import sha256
from typing import Any

from .branch_gold import review_packet
from .core import Api, Recorder, expect
from .fixtures import FIXTURES
from .grader import REQUIRED_FIELDS, grade
from .jobs import JOB_WAIT_S, CaseJobError, error_code, run_case_job

PASS_SCORE = 70.0
DEFAULT_WEIGHTS = {"positive": 40, "negative": 25, "boundary": 15,
                   "equivalence": 10, "state": 5, "scenario": 5}


def _partial(result: dict) -> bool:
    """部分批次或来源裁剪不作完整评测通过，不清空仍可复核的候选。"""
    scope = result.get("generation_scope")
    batches = scope.get("batches", []) if isinstance(scope, dict) else []
    checks = result.get("checks")
    return bool(
        result.get("source_truncated")
        or any(isinstance(item, dict) and item.get("code") == "partial_generation"
               for item in (checks if isinstance(checks, list) else []))
        or any(not isinstance(item, dict) or item.get("status") != "completed"
               for item in (batches if isinstance(batches, list) else []))
    )


def _record_result(base: dict, fixture: dict, result: dict, *, truncated: bool) -> dict:
    """仅评价格式有效且确有输出的结果；失败侧保留错误码，不用零分代替。"""
    items = result.get("items")
    if not isinstance(items, list) or not items or any(not isinstance(item, dict) for item in items):
        return {**base, "execution": "invalid_result", "score": None}
    if any(item.get(key) is not None and not isinstance(item[key], str)
           for item in items for key in REQUIRED_FIELDS):
        return {**base, "execution": "invalid_result", "score": None}
    if not all(isinstance(item.get("name"), str) and item["name"].strip() for item in items):
        return {**base, "execution": "invalid_result", "score": None}
    # 去掉服务端标记；不能把它当成模型写出了内部字段。
    graded = [{key: value for key, value in item.items() if key != "pending_complete"} for item in items]
    report = grade(graded, source_text=fixture["text"], expected_points=fixture["expected_points"],
                   weights=base["strategy_weights"], max_count=fixture["max_count"],
                   ambiguity=bool(fixture.get("ambiguity")), fixture_id=fixture["id"])
    return {**base, **report.as_dict(), "execution": "partial" if truncated or _partial(result) else "complete",
            "manual_review": review_packet(fixture, graded, report.stats.get("untraced_case_numbers", []))}


def run_quality(
    rec: Recorder,
    api: Api,
    *,
    fixtures: list[dict] | None = None,
    weights: dict[str, int] | None = None,
    profile_ids: list[str] | None = None,
    wait_s: float = JOB_WAIT_S,
    on_report: Callable[[dict[str, Any]], None] | None = None,
) -> list[dict]:
    """每篇只提交一个作业；双模型通过平台已有对比链路共享原文、策略和规模。"""
    if profile_ids is not None and (len(profile_ids) != 2 or len(set(profile_ids)) != 2
                                    or any(not item.strip() or len(item) > 64 for item in profile_ids)):
        raise ValueError("需要两个不同的协议档 ID")
    reports: list[dict] = []
    strategy = dict(DEFAULT_WEIGHTS if weights is None else weights)
    for fixture in FIXTURES if fixtures is None else fixtures:
        sides = list(zip(("A", "B"), profile_ids, strict=True)) if profile_ids else [("默认", None)]
        source = fixture["text"]
        basis = {"fixture_id": fixture["id"], "source_sha256": sha256(source.encode()).hexdigest(),
                 "strategy_weights": strategy, "max_count": fixture["max_count"]}
        rows: list[dict] = []

        def execute() -> str:
            """执行错误、部分成功和两侧齐全在报告中区分统计。"""
            payload = {"source_text": source, "strategy_weights": strategy, "max_count": fixture["max_count"]}
            if profile_ids:
                payload.update({"profile_ids": profile_ids, "source_sha256": basis["source_sha256"]})
            try:
                job_id, result = run_case_job(api, "compare" if profile_ids else "generate", payload, wait_s=wait_s)
            except CaseJobError as exc:
                rows.extend({**basis, "side": side, "profile_id": profile, "execution": exc.evidence["phase"],
                             "job_id": exc.evidence["job_id"], "error_code": exc.evidence["code"], "score": None}
                            for side, profile in sides)
                raise
            for side, profile in sides:
                base = {**basis, "side": side, "profile_id": profile, "job_id": job_id}
                if profile:
                    runs = result.get("runs")
                    matching = [run for run in runs if isinstance(run, dict) and run.get("profile_id") == profile
                                ] if isinstance(runs, list) else []
                    if len(matching) != 1 or type(matching[0].get("ok")) is not bool:
                        rows.append({**base, "execution": "invalid_result", "score": None})
                        continue
                    run = matching[0]
                    model, elapsed = run.get("model"), run.get("elapsed_ms")
                    base["model"] = model if isinstance(model, str) else None
                    base["elapsed_ms"] = elapsed if type(elapsed) is int and elapsed >= 0 else None
                    if not run["ok"]:
                        rows.append({**base, "execution": "execute", "score": None,
                                     "error_code": error_code(run.get("error"))})
                        continue
                else:
                    run = result
                rows.append(_record_result(base, fixture, run, truncated=bool(result.get("source_truncated"))))
            incomplete = [{"side": row["side"], "execution": row["execution"]}
                          for row in rows if row["execution"] != "complete"]
            expect(not incomplete, "作业输出不完整；部分候选仅供复核，失败侧不评分", job_id=job_id, sides=incomplete)
            return f"已取得 {len(rows)} 组候选（作业 {job_id}）"

        rec.run("quality_execution", fixture["title"], execute, severity="P1")
        for row in rows:
            reports.append(row)
            if on_report:
                on_report(row)
            if row["execution"] != "complete":
                continue

            def score(item: dict = row) -> str:
                """沿用原规则阈值，绝不当作人工覆盖或线上入库通过。"""
                expect(item["score"] >= PASS_SCORE, f"规则分 {item['score']:.1f} 低于 {PASS_SCORE}",
                       job_id=item["job_id"], issues=item["issues"][:4])
                return f"规则分 {item['score']:.1f} / {item['grade']}，{item['total']} 条候选"

            rec.run("quality_rules", f"{fixture['title']} · {row['side']}", score, severity="P1")
    return reports
