"""从经人工填写的评测 JSON 汇总结果，不联系平台或再次调用模型。"""

from __future__ import annotations

import argparse
import json
from pathlib import Path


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
        "missed_key_branches": branch_values.count(False) if complete and branch_values
        and all(type(value) is bool for value in branch_values) else None,
        "unsupported_cases": source_values.count(False) if complete and source_values
        and all(type(value) is bool for value in source_values) else None,
        "edited_cases": decisions.count("edited") if complete and decisions
        and all(value in ("kept", "edited", "rejected") for value in decisions) else None,
        "added_cases": added if complete and type(added) is int and added >= 0 else None,
    }


def main() -> None:
    """读取本地评测产物并打印人工计数，不改原始评测文件。"""
    parser = argparse.ArgumentParser(description="汇总人工核对后的用例质量报告")
    parser.add_argument("report", type=Path, help="填写过 manual_review 的 results.json 副本")
    args = parser.parse_args()
    data = json.loads(args.report.read_text(encoding="utf-8"))
    print(json.dumps([summarize_review(item) for item in data["quality"]], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
