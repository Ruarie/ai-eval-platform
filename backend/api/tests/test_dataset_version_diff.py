"""已发布数据集版本的行级对比。"""

from app.dataset_version_diff import diff_dataset_rows


def _row(question: str, reference: str, digest: str, context: str = "") -> dict:
    return {
        "question": question,
        "reference": reference,
        "context": context,
        "content_sha256": digest,
    }


def test_diff_marks_added_removed_and_changed_rows():
    left = [
        _row("登录", "进入首页", "a"),
        _row("退款", "三日内到账", "b"),
        _row("旧问题", "旧答案", "c"),
    ]
    right = [
        _row("登录", "进入首页", "a"),
        _row("退款", "五个工作日到账", "d"),
        _row("新问题", "新答案", "e"),
    ]
    result = diff_dataset_rows(left, right)
    assert result["counts"] == {"added": 1, "removed": 1, "changed": 1, "unchanged": 1}
    assert result["added"][0]["question"] == "新问题"
    assert result["removed"][0]["question"] == "旧问题"
    assert result["changed"][0]["left_reference"] == "三日内到账"
    assert result["changed"][0]["right_reference"] == "五个工作日到账"
    assert result["truncated"] is False


def test_empty_hash_matches_by_question_instead_of_digest():
    left = [_row("登录", "成功", ""), _row("退款", "原答案", "", context="说明")]
    right = [_row("登录", "成功", ""), _row("退款", "新答案", "", context="说明")]
    result = diff_dataset_rows(left, right)
    assert result["counts"] == {"added": 0, "removed": 0, "changed": 1, "unchanged": 1}
    assert result["changed"][0]["left_reference"] == "原答案"
    assert result["changed"][0]["right_reference"] == "新答案"


def test_same_reference_with_different_context_counts_as_changed():
    left = [_row("登录", "成功", "left-hash", context="旧上下文")]
    right = [_row("登录", "成功", "right-hash", context="新上下文")]
    result = diff_dataset_rows(left, right)
    assert result["counts"]["changed"] == 1
    assert result["changed"][0]["left_context"] == "旧上下文"
    assert result["changed"][0]["right_context"] == "新上下文"


def test_diff_truncates_lists_but_keeps_full_counts():
    left = [_row(f"问{index}", "旧", f"l{index}") for index in range(3)]
    right = [_row(f"问{index}", "新", f"r{index}") for index in range(3)]
    result = diff_dataset_rows(left, right, limit=1)
    assert result["counts"]["changed"] == 3
    assert len(result["changed"]) == 1
    assert result["truncated"] is True
