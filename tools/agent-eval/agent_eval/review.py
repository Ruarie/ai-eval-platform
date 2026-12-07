"""从经人工填写的评测 JSON 汇总结果，不联系平台或再次调用模型。"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .branch_gold import BRANCHES


def _branches_complete(report: dict, branches: list) -> bool:
    """已知题库不能因为删除未完成的分支行而误报完整。"""
    fixture_id = report.get("fixture_id")
    if fixture_id is None:
        return True
    expected = [(key, quote) for key, _title, quote, _actions, _outcomes
                in BRANCHES.get(fixture_id, ())]
    return bool(expected) and [(row.get("id"), row.get("source_quote")) for row in branches] == expected


def _candidates_complete(report: dict, cases: list) -> bool:
    """带总数的报告必须包含按原顺序编号的每一条候选。"""
    if "total" not in report:
        return True
    total = report["total"]
    return (type(total) is int and total > 0 and all(type(row.get("number")) is int for row in cases)
            and [row["number"] for row in cases] == list(range(1, total + 1)))


def summarize_review(report: dict) -> dict:
    """只在本侧完成且对应列已人工核对时做计数；不把未核对当零。"""
    review = report.get("manual_review") or {}
    branches = review.get("branches") or []
    cases = review.get("candidates") or []
    complete = report.get("execution") == "complete"
    branch_values = [row.get("covered") for row in branches]
    source_values = [row.get("source_supported") for row in cases]
    decisions = [row.get("decision") for row in cases]
    added = review.get("added_cases")
    return {key: report.get(key) for key in ("fixture_id", "side", "profile_id", "execution")} | {
        "missed_key_branches": branch_values.count(False) if complete and branch_values and _branches_complete(report, branches)
        and all(type(value) is bool for value in branch_values) else None,
        "unsupported_cases": source_values.count(False) if complete and source_values and _candidates_complete(report, cases)
        and all(type(value) is bool for value in source_values) else None,
        "edited_cases": decisions.count("edited") if complete and decisions and _candidates_complete(report, cases)
        and all(value in ("kept", "edited", "rejected") for value in decisions) else None,
        "added_cases": added if complete and type(added) is int and added >= 0 else None,
    }


METRICS = ("missed_key_branches", "unsupported_cases", "edited_cases", "added_cases")


def summarize_reviews(reports: list[dict]) -> list[dict]:
    """保留单侧事实，仅对同作业、同条件且双侧已核对的指标给出配对计数。"""
    summaries = [summarize_review(report) for report in reports]
    groups: dict[str, list[int]] = {}
    for index, report in enumerate(reports):
        job_id = report.get("job_id")
        if isinstance(job_id, str) and job_id:
            groups.setdefault(job_id, []).append(index)

    for index, report in enumerate(reports):
        job_id = report.get("job_id")
        indexes = groups.get(job_id, []) if isinstance(job_id, str) else []
        pair = [reports[pos] for pos in indexes]
        status = "invalid_pair"
        if report.get("side") == "默认":
            status = "single"
        elif len(pair) == 2 and {row.get("side") for row in pair} == {"A", "B"}:
            first, second = pair
            identity = ("fixture_id", "source_sha256", "strategy_weights", "max_count")
            profiles = [row.get("profile_id") for row in pair]
            same_basis = all(first.get(key) is not None and first.get(key) == second.get(key)
                             for key in identity) and isinstance(first.get("fixture_id"), str) \
                and bool(first["fixture_id"]) and isinstance(first.get("source_sha256"), str) \
                and len(first["source_sha256"]) == 64 and isinstance(first.get("strategy_weights"), dict) \
                and bool(first["strategy_weights"]) and type(first.get("max_count")) is int and first["max_count"] > 0
            valid_profiles = all(isinstance(profile, str) and profile for profile in profiles) \
                and profiles[0] != profiles[1]
            if same_basis and valid_profiles:
                status = "comparable" if all(row.get("execution") == "complete" for row in pair) else "incomplete"
        comparison = {"status": status, **dict.fromkeys(METRICS)}
        if status == "comparable":
            # 两侧必须对应同一组关键分支；候选编号须覆盖原始总条数，避免删除未复核行后伪造完整。
            reviews = [row.get("manual_review") or {} for row in pair]
            same_branches = all(_branches_complete(row, review.get("branches", []))
                                for row, review in zip(pair, reviews, strict=True))
            complete_candidates = all(
                "total" in row and _candidates_complete(row, review.get("candidates", []))
                for row, review in zip(pair, reviews, strict=True)
            )
            for metric in METRICS:
                valid_rows = same_branches if metric == "missed_key_branches" else complete_candidates
                if valid_rows and all(summaries[pos][metric] is not None for pos in indexes):
                    comparison[metric] = summaries[index][metric]
        summaries[index]["job_id"] = job_id
        summaries[index]["comparison"] = comparison
    return summaries


def main() -> None:
    """读取本地评测产物并打印人工计数，不改原始评测文件。"""
    parser = argparse.ArgumentParser(description="汇总人工核对后的用例质量报告")
    parser.add_argument("report", type=Path, help="填写过 manual_review 的 results.json 副本")
    args = parser.parse_args()
    data = json.loads(args.report.read_text(encoding="utf-8"))
    print(json.dumps(summarize_reviews(data["quality"]), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
