"""已发布数据集版本的只读对比。不改版本、不回滚。"""

from __future__ import annotations


def _text(value: object) -> str:
    return " ".join(str(value or "").split())


def _brief(row: dict, field: str, limit: int = 180) -> str:
    text = _text(row.get(field))
    if len(text) <= limit:
        return text
    return text[: limit - 1] + "…"


def diff_dataset_rows(left_rows: list[dict], right_rows: list[dict], *, limit: int = 50) -> dict:
    """按内容指纹和问句对比两版正式行。

    指纹相同视为未改。问句相同但参考答案或上下文不同视为修改。
    其余左侧为删除、右侧为新增。返回条数有上限，计数是全量。
    """
    right_by_hash: dict[str, list[dict]] = {}
    for row in right_rows:
        right_by_hash.setdefault(str(row.get("content_sha256") or ""), []).append(row)
    used_right: set[int] = set()
    unmatched_left: list[dict] = []
    unchanged = 0
    for row in left_rows:
        digest = str(row.get("content_sha256") or "")
        bucket = right_by_hash.get(digest) or []
        match = next((item for item in bucket if id(item) not in used_right), None)
        if match is None or not digest:
            unmatched_left.append(row)
            continue
        used_right.add(id(match))
        unchanged += 1
    right_by_question: dict[str, list[dict]] = {}
    for row in right_rows:
        if id(row) in used_right:
            continue
        right_by_question.setdefault(_text(row.get("question")), []).append(row)
    changed: list[dict] = []
    removed: list[dict] = []
    for row in unmatched_left:
        question = _text(row.get("question"))
        bucket = right_by_question.get(question) or []
        match = next((item for item in bucket if id(item) not in used_right), None)
        if match is None or not question:
            removed.append(row)
            continue
        used_right.add(id(match))
        if _text(row.get("reference")) == _text(match.get("reference")) and _text(row.get("context")) == _text(match.get("context")):
            unchanged += 1
            continue
        changed.append({
            "question": _brief(row, "question"),
            "left_reference": _brief(row, "reference"),
            "right_reference": _brief(match, "reference"),
            "left_context": _brief(row, "context"),
            "right_context": _brief(match, "context"),
        })
    added = [row for row in right_rows if id(row) not in used_right]
    truncated = len(added) > limit or len(removed) > limit or len(changed) > limit
    return {
        "counts": {
            "added": len(added),
            "removed": len(removed),
            "changed": len(changed),
            "unchanged": unchanged,
        },
        "added": [{"question": _brief(row, "question"), "reference": _brief(row, "reference")} for row in added[:limit]],
        "removed": [{"question": _brief(row, "question"), "reference": _brief(row, "reference")} for row in removed[:limit]],
        "changed": changed[:limit],
        "truncated": truncated,
    }
