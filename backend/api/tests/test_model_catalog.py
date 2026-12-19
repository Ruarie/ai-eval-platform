"""模型能力登记表、models.dev 目录解析与参考费用估算单测。"""

import pytest

from app import model_catalog
from app.model_catalog import (
    _build_snapshot,
    estimate_cost_usd,
    normalize_catalog_endpoint,
    normalize_catalog_model_id,
    resolve_model_metadata,
    resolve_models_dev_pricing,
)


@pytest.fixture(autouse=True)
def _reset_catalog_cache():
    model_catalog.reset_catalog_cache_for_tests()
    yield
    model_catalog.reset_catalog_cache_for_tests()


def _raw_catalog() -> dict:
    return {
        "alibaba-token-plan-cn": {
            "api": "https://token-plan.maas.qianwenaiapi.com/compatible-mode/v1",
            "models": {
                "qwen3.8-max-preview": {
                    "name": "Qwen3.8 Max Preview",
                    "limit": {"context": 1000000, "output": 65536},
                    "reasoning": True,
                    "reasoning_options": [{"type": "effort", "values": ["low", "medium", "xhigh"]}],
                    "modalities": {"input": ["text"], "output": ["text"]},
                    "tool_call": True,
                    "cost": {"input": 2.0, "output": 8.0, "cache_read": 0.5},
                }
            },
        },
        "zhipuai": {
            "api": "https://open.bigmodel.cn/api/paas/v4",
            "models": {
                "glm-5": {
                    "name": "GLM-5",
                    "limit": {"context": 200000},
                    "cost": {"input": 1.0, "output": 4.0},
                }
            },
        },
        "reseller": {
            "api": "https://reseller.example/v1",
            "models": {
                "glm-5": {
                    "name": "Reseller GLM-5",
                    "canonical_model_id": "zhipuai/glm-5",
                    "cost": {"input": 9.0, "output": 18.0},
                }
            },
        },
    }


def test_normalize_catalog_endpoint_maps_aliyun_gateways():
    """阿里云兼容域名与 /apps/anthropic 路径映射到 models.dev 入口。"""
    assert normalize_catalog_endpoint(
        "https://token-plan.cn-beijing.maas.aliyuncs.com/apps/anthropic"
    ) == "token-plan.maas.qianwenaiapi.com/compatible-mode"
    assert normalize_catalog_endpoint(
        "https://token-plan.maas.qianwenaiapi.com/compatible-mode/v1"
    ) == "token-plan.maas.qianwenaiapi.com/compatible-mode"
    assert normalize_catalog_endpoint(
        "https://coding.dashscope.aliyuncs.com/apps/anthropic"
    ) == "coding.dashscope.aliyuncs.com"
    assert normalize_catalog_endpoint(
        "https://coding-intl.dashscope.aliyuncs.com/v1"
    ) == "coding-intl.dashscope.aliyuncs.com"
    assert normalize_catalog_endpoint(
        "https://maas.qianwenaiapi.com/apps/anthropic"
    ) == "dashscope.aliyuncs.com/compatible-mode"
    assert normalize_catalog_endpoint("https://api.example.com/v1/chat/completions") == "api.example.com"


def test_model_id_normalization_matches_registry_and_frontend():
    assert normalize_catalog_model_id("Qwen/Qwen3.8-Max") == "qwen3.8-max"
    assert normalize_catalog_model_id("qwen3.8-max[1m]") == "qwen3.8-max"
    assert normalize_catalog_model_id("grok-4.6[effort=High]") == "grok-4.6"


def test_capability_registry_wins_and_does_not_carry_price():
    """登记表命中返回本地核对能力，不把公共目录价格混入登记表。"""
    snapshot = _build_snapshot(_raw_catalog())
    meta = resolve_model_metadata(
        "Qwen/Qwen3.8-Max[1m]",
        "https://token-plan.cn-beijing.maas.aliyuncs.com/apps/anthropic",
        snapshot=snapshot,
        protocol="anthropic_messages",
    )
    assert meta is not None
    assert meta["source"] == "capability_registry"
    assert meta["context_window"] == 983616
    assert meta["reasoning_levels"] == ["low", "medium", "xhigh"]
    assert "cost" not in meta


def test_models_dev_endpoint_match_includes_cost_and_metadata():
    snapshot = _build_snapshot(_raw_catalog())
    meta = resolve_model_metadata(
        "qwen3.8-max-preview",
        "https://token-plan.cn-beijing.maas.aliyuncs.com/apps/anthropic",
        snapshot=snapshot,
        protocol="anthropic_messages",
    )
    assert meta is not None
    assert meta["source"] == "models.dev"
    assert meta["context_window"] == 1000000
    assert meta["max_output_tokens"] == 65536
    assert meta["reasoning_levels"] == ["low", "medium", "xhigh"]
    assert meta["cost"] == {"input": 2.0, "output": 8.0, "cache_read": 0.5}
    pricing = resolve_models_dev_pricing(
        "qwen3.8-max-preview",
        "https://token-plan.maas.qianwenaiapi.com/compatible-mode/v1",
        snapshot=snapshot,
    )
    assert pricing is not None and pricing["cost"]["input"] == 2.0


def test_reseller_vendor_fallback_never_uses_reseller_price():
    """未知端点仅按原厂条目兜底能力，且不带价格；同端点转售商才带价格。"""
    snapshot = _build_snapshot(_raw_catalog())
    unknown_gateway = resolve_model_metadata("glm-5", "https://unknown.example/v1", snapshot=snapshot)
    assert unknown_gateway is not None
    assert unknown_gateway["source"] == "models.dev"
    assert unknown_gateway["context_window"] == 200000
    assert "cost" not in unknown_gateway

    reseller = resolve_model_metadata("glm-5", "https://reseller.example/v1", snapshot=snapshot)
    assert reseller is not None and reseller["cost"]["input"] == 9.0
    assert resolve_models_dev_pricing("glm-5", "https://unknown.example/v1", snapshot=snapshot) is None


def test_estimate_cost_usd_rejects_missing_prices_and_handles_zero():
    assert estimate_cost_usd({"input": 2.0, "output": 8.0}, 1_000_000, 500_000) == 6.0
    assert estimate_cost_usd({"input": 0, "output": 0}, 1_000_000, 1_000_000) == 0.0
    assert estimate_cost_usd({"input": 2.0}, 100, 100) is None
    assert estimate_cost_usd(None, 100, 100) is None


def test_sync_catalog_cache_and_failure_fallback(monkeypatch):
    payload = _raw_catalog()
    calls = []

    def fetch():
        calls.append(1)
        return payload

    monkeypatch.setattr(model_catalog, "_fetch_models_dev_payload", fetch)
    snapshot = model_catalog.get_or_load_catalog()
    assert snapshot is not None and snapshot.model_count == 3
    assert model_catalog.get_cached_catalog() is snapshot
    assert len(calls) == 1
    # 已缓存时不再重复请求
    assert model_catalog.get_or_load_catalog() is snapshot
    assert len(calls) == 1

    # 强制刷新失败时保留旧快照
    monkeypatch.setattr(
        model_catalog,
        "_fetch_models_dev_payload",
        lambda: (_ for _ in ()).throw(model_catalog.ModelCatalogError("failed")),
    )
    assert model_catalog.sync_catalog(force=True) is snapshot

    # 无缓存时失败返回 None，不阻断元数据降级
    model_catalog.reset_catalog_cache_for_tests()
    assert model_catalog.get_or_load_catalog() is None


def test_model_metadata_route_degrades_to_capability_registry(monkeypatch):
    """models.dev 不可用时接口仍返回登记表能力，不阻断选模型。"""
    from types import SimpleNamespace

    from app.routers import profiles
    from app.schemas import ModelMetadataIn

    monkeypatch.setattr(profiles, "get_or_load_catalog", lambda: None)
    result = profiles.get_model_metadata(
        ModelMetadataIn(
            protocol="anthropic_messages",
            base_url="https://token-plan.cn-beijing.maas.aliyuncs.com/apps/anthropic",
            models=["qwen3.8-max", "unknown-model"],
        ),
        SimpleNamespace(),
    )
    assert result["pricing_available"] is False
    assert result["items"]["qwen3.8-max"]["source"] == "capability_registry"
    assert "unknown-model" not in result["items"]
