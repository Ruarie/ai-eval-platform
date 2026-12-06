"""少量人工标注的关键分支：原文、触发条件和可判定结果分列。"""

from __future__ import annotations

# 匹配词用于定位可复核候选，不代替人工核对；每一组词在对应字段命中其一。
BRANCHES = {
    "login-sms": (
        ("sms-expired", "验证码到期后提交", "验证码过期后再提交，提示「验证码已过期，请重新获取」",
         ("过期", "5 分钟", "5分钟"), ("验证码已过期", "重新获取")),
        ("sms-lock", "连续错误五次锁定", "连续错误 5 次锁定账号 30 分钟",
         ("5 次", "5次", "五次"), ("锁定",)),
    ),
    "order-refund": (
        ("refund-review-timeout", "超时未审批自动通过", "运营 48 小时内审批；超时未审批自动通过",
         ("超时", "48 小时", "48小时"), ("自动通过", "自动审核通过")),
        ("refund-channel-failure", "渠道失败时状态和重试", "失败则置「退款失败」并允许重试 3 次",
         ("回调失败", "渠道失败", "失败回调"), ("退款失败",)),
    ),
    "coupon-stack": (
        ("coupon-expiry", "过期起点 00:00:00", "00:00:00 起失效；过期券展示「已过期」",
         ("00:00:00", "零点", "次日"), ("已过期", "不可用", "失效")),
        ("coupon-partial-refund", "部分退款不退券", "部分退款不退券",
         ("部分退款",), ("不退券", "不退回", "不返还")),
    ),
    "perm-rbac": (
        ("rbac-direct-interface", "直接访问无权限接口", "直接调用接口必须返回 403",
         ("直接调用", "直接访问", "绕过菜单"), ("403",)),
        ("rbac-disable-session", "禁用后原登录态即时失效", "用户被禁用后已登录会话立即失效",
         ("禁用",), ("失效", "无法访问", "拒绝")),
    ),
    "upload-openapi": (
        ("upload-limit", "超过 20MB 拒绝", "超过 20MB 返回 413",
         ("超过", "21MB", "20.1MB"), ("413",)),
        ("upload-no-overwrite", "同名文件独立保存", "同名文件不覆盖",
         ("同名", "相同文件名"), ("不覆盖", "不同", "独立")),
    ),
    "complex-batch": (
        ("import-idempotent", "重复编码只更新", "相同商品编码重复导入时更新而非新增",
         ("重复", "相同商品编码", "同一编码"), ("更新", "不新增")),
        ("import-cancel", "取消后保留已写数据", "取消后已写入数据保留，未处理行不再继续",
         ("取消",), ("保留", "不回滚")),
    ),
}


def review_packet(fixture: dict, cases: list[dict], untraced: list[int] | None) -> dict:
    """给出同份原文的核对清单；人工判断和返工量未经记录时一律为未知。"""
    branches = []
    for key, title, quote, actions, outcomes in BRANCHES.get(fixture["id"], ()):
        if quote not in fixture["text"]:
            raise ValueError(f"分支 {key} 的证据与题库正文不符")
        hits = []
        for index, item in enumerate(cases, start=1):
            setup = f"{item.get('precondition') or ''} {item.get('steps') or ''}".casefold()
            expected = str(item.get("expected") or "").casefold()
            if (any(token.casefold() in setup for token in actions)
                    and any(token.casefold() in expected for token in outcomes)):
                hits.append(index)
        branches.append({"id": key, "branch": title, "source_quote": quote,
                         "candidate_hints": hits, "covered": None})
    fields = ("module", "submodule", "feature_point", "name", "precondition", "steps", "expected", "priority", "strategy")
    return {"branches": branches, "candidates": [
        {"number": index, **{field: item.get(field) for field in fields},
         "check_source": index in untraced if untraced is not None else None, "source_supported": None, "decision": None}
        for index, item in enumerate(cases, start=1)
    ], "added_cases": None}
