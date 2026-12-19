"""供应商余额/额度解析与固定端点转发测试。"""

from app import model_quota


def test_deepseek_balance_parses_and_filters_empty_wallet(monkeypatch):
    monkeypatch.setattr(
        model_quota,
        "_json_get",
        lambda url, key: (
            200,
            {
                "is_available": True,
                "balance_infos": [
                    {"currency": "CNY", "total_balance": "12.34", "granted_balance": "2.00", "topped_up_balance": "10.34"},
                    {"currency": "USD", "total_balance": "0.00"},
                ],
            },
        ),
    )
    result = model_quota.query_profile_quota("https://api.deepseek.com/v1", "sk-test")
    assert result["supported"] is True and result["ok"] is True
    assert result["provider"] == "deepseek" and result["kind"] == "balance"
    assert result["balances"] == [
        {"currency": "CNY", "total": 12.34, "granted": 2.0, "topped_up": 10.34}
    ]


def test_kimi_coding_quota_parses_limits_and_ratios(monkeypatch):
    monkeypatch.setattr(
        model_quota,
        "_json_get",
        lambda url, key: (
            200,
            {
                "limits": [{"detail": {"limit": 100, "remaining": 40, "resetTime": 1797676800000}}],
                "usages": {"limit_month_code": {"used_ratio": 0.25, "reset_time": 1797676800}},
            },
        ),
    )
    result = model_quota.query_profile_quota("https://api.kimi.com/coding/v1", "sk-test")
    assert result["ok"] is True and result["kind"] == "coding_plan"
    tiers = {item["name"]: item for item in result["tiers"]}
    assert tiers["five_hour"]["utilization_percent"] == 60.0
    assert tiers["month_code"]["utilization_percent"] == 25.0
    assert tiers["five_hour"]["resets_at"]


def test_unsupported_provider_returns_console_without_network(monkeypatch):
    def fail(*_args, **_kwargs):
        raise AssertionError("不支持的供应商不能发起额度请求")

    monkeypatch.setattr(model_quota, "_json_get", fail)
    result = model_quota.query_profile_quota("https://token-plan.maas.qianwenaiapi.com/compatible-mode/v1", "sk-test")
    assert result["supported"] is False and result["ok"] is False
    assert result["console_url"] == "https://platform.qianwenai.com/"


def test_quota_error_status_is_sanitized(monkeypatch):
    def unauthorized(url, key):
        return 401, {"message": "raw upstream body"}

    # _json_get 在 HTTP 错误时由 opener 抛出 HTTPError；这里直接模拟解析后无余额的安全错误。
    monkeypatch.setattr(model_quota, "_json_get", unauthorized)
    result = model_quota.query_profile_quota("https://api.deepseek.com/v1", "sk-test")
    assert result["ok"] is False and result["code"] == "UPSTREAM"
    assert "raw upstream body" not in result["message"]
