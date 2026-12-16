"""生产环境默认关闭 API 文档/OpenAPI，显式开关可覆盖。"""

from types import SimpleNamespace

from app.main import _docs_urls


def test_production_disables_docs_and_openapi_by_default():
    """生产/ prod 环境不暴露 Swagger、ReDoc 与 OpenAPI 路径清单。"""
    for env in ("production", "prod", " Production "):
        assert _docs_urls(SimpleNamespace(app_env=env, api_docs_enabled=None)) == {
            "docs_url": None,
            "redoc_url": None,
            "openapi_url": None,
        }


def test_development_and_explicit_override_enable_docs():
    """开发环境保持原入口；生产仅明确设置 API_DOCS_ENABLED 时才恢复。"""
    expected = {"docs_url": "/docs", "redoc_url": "/redoc", "openapi_url": "/openapi.json"}
    assert _docs_urls(SimpleNamespace(app_env="development", api_docs_enabled=None)) == expected
    assert _docs_urls(SimpleNamespace(app_env="production", api_docs_enabled=True)) == expected
    assert _docs_urls(SimpleNamespace(app_env="development", api_docs_enabled=False)) == {
        "docs_url": None,
        "redoc_url": None,
        "openapi_url": None,
    }
