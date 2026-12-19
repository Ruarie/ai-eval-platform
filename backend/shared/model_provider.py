"""API 与 Worker 共用的端点供应商识别，型号只作未知端点的兼容回退。"""

from urllib.parse import urlparse

_ALIYUN_MAAS_SUFFIXES = (
    ".maas.aliyuncs.com",
    ".maas.qianwenaiapi.com",
    ".maas.qwencloudapi.com",
)


def is_aliyun_maas_url(base_url: str) -> bool:
    """是否为阿里云 MaaS / 千问AI平台 / QwenCloud 的 MaaS 模型网关。"""
    host = (urlparse(base_url).hostname or "").lower()
    return any(host == suffix[1:] or host.endswith(suffix) for suffix in _ALIYUN_MAAS_SUFFIXES)


def detect_provider(base_url: str, model: str, protocol: str) -> str:
    """先匹配真实主机边界，避免路径、伪后缀或托管模型品牌覆盖网关方言。"""
    host = (urlparse(base_url).hostname or "").lower()
    domains = {
        "nvidia.com": "nvidia", "volces.com": "volcengine",
        "aliyuncs.com": "qwen", "qianwenaiapi.com": "qwen", "qwencloudapi.com": "qwen",
        "qianwenai.com": "qwen", "qwencloud.com": "qwen",
        "bigmodel.cn": "zhipu", "z.ai": "zhipu",
        "moonshot.cn": "moonshot", "moonshot.ai": "moonshot", "kimi.com": "moonshot",
        "minimaxi.com": "minimax", "minimax.cn": "minimax", "minimax.io": "minimax", "minimax.chat": "minimax",
        "deepseek.com": "deepseek", "anthropic.com": "anthropic",
        "googleapis.com": "google", "openai.com": "openai", "xiaomimimo.com": "mimo",
    }
    for domain, provider in domains.items():
        if host == domain or host.endswith("." + domain):
            return provider
    name = model.lower().split("/")[-1]
    for prefixes, provider in (
        (("deepseek",), "deepseek"), (("qwen", "qwq"), "qwen"),
        (("glm",), "zhipu"), (("kimi", "moonshot"), "moonshot"),
        (("minimax",), "minimax"), (("gemini",), "google"),
        (("doubao",), "volcengine"), (("claude",), "anthropic"), (("mimo",), "mimo"),
    ):
        if name.startswith(prefixes):
            return provider
    return "anthropic" if protocol == "anthropic_messages" else "openai"
