"""模型能力登记表：已人工核对型号的精确能力，不做前缀猜测。

未知型号返回 ``None``，由外部目录（models.dev）或真实探测决定；本表只保存
可以核对的上下文、输出上限、思考档位、模态与用途分类，不包含任何价格。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

ModelKind = Literal["chat", "image", "video", "audio", "embedding", "rerank"]


@dataclass(frozen=True, slots=True)
class ModelCapability:
    """一条已核对的模型能力记录。"""

    model_id: str
    display_name: str | None = None
    kind: ModelKind = "chat"
    provider: str | None = None
    context_window: int | None = None
    max_output_tokens: int | None = None
    reasoning: bool | None = None
    reasoning_levels: tuple[str, ...] = ()
    default_reasoning_level: str | None = None
    input_modalities: tuple[str, ...] = ("text",)
    output_modalities: tuple[str, ...] = ("text",)
    supports_tool_call: bool | None = None
    supports_parallel_tool_calls: bool | None = None

    def public_dict(self) -> dict[str, object]:
        """转换为 API 元数据字段；只输出已知的非空字段。"""
        result: dict[str, object] = {
            "display_name": self.display_name or self.model_id,
            "kind": self.kind,
            "source": "capability_registry",
        }
        if self.context_window is not None:
            result["context_window"] = self.context_window
        if self.max_output_tokens is not None:
            result["max_output_tokens"] = self.max_output_tokens
        if self.reasoning is not None:
            result["reasoning"] = self.reasoning
        if self.reasoning_levels:
            result["reasoning_levels"] = list(self.reasoning_levels)
        if self.default_reasoning_level:
            result["default_reasoning_level"] = self.default_reasoning_level
        result["input_modalities"] = list(self.input_modalities)
        result["output_modalities"] = list(self.output_modalities)
        if self.supports_tool_call is not None:
            result["supports_tool_call"] = self.supports_tool_call
        if self.supports_parallel_tool_calls is not None:
            result["supports_parallel_tool_calls"] = self.supports_parallel_tool_calls
        return result


def normalize_capability_model_id(model_id: str) -> str:
    """与前端预设解析一致的模型 ID 归一化：去命名空间、参数后缀和变体。"""
    text = model_id.strip().split("[", 1)[0].strip()
    after_slash = text.rsplit("/", 1)[-1]
    before_colon = after_slash.split(":", 1)[0]
    return before_colon.strip().replace("@", "-").lower()


def _cap(
    model_id: str,
    *,
    display_name: str | None = None,
    kind: ModelKind = "chat",
    context_window: int | None = None,
    max_output_tokens: int | None = None,
    reasoning: bool | None = None,
    reasoning_levels: tuple[str, ...] = (),
    default_reasoning_level: str | None = None,
    input_modalities: tuple[str, ...] = ("text",),
    output_modalities: tuple[str, ...] = ("text",),
    supports_tool_call: bool | None = None,
    supports_parallel_tool_calls: bool | None = None,
) -> ModelCapability:
    return ModelCapability(
        model_id=model_id,
        display_name=display_name or model_id,
        kind=kind,
        provider="qwen",
        context_window=context_window,
        max_output_tokens=max_output_tokens,
        reasoning=reasoning,
        reasoning_levels=reasoning_levels,
        default_reasoning_level=default_reasoning_level,
        input_modalities=input_modalities,
        output_modalities=output_modalities,
        supports_tool_call=supports_tool_call,
        supports_parallel_tool_calls=supports_parallel_tool_calls,
    )


_QWEN_REASONING = ("low", "medium", "xhigh")

# 与前端 QWEN_MODEL_CATALOG 保持同一批已核对事实（2026-12-19 核对）。
# 具体型号精确匹配；新增型号没有确认前不得按 qwen/glm 前缀继承窗口或能力。
_ENTRIES: tuple[tuple[str, ModelCapability], ...] = (
    ("qwen3.8-max", _cap("qwen3.8-max", display_name="Qwen3.8 Max", context_window=983616,
                          reasoning=True, reasoning_levels=_QWEN_REASONING,
                          default_reasoning_level="xhigh", supports_parallel_tool_calls=False)),
    ("qwen3.8-flash", _cap("qwen3.8-flash", display_name="Qwen3.8 Flash", context_window=983616,
                            reasoning=True, reasoning_levels=_QWEN_REASONING,
                            default_reasoning_level="xhigh", supports_parallel_tool_calls=False)),
    ("qwen3.8-2.4t-a95b", _cap("qwen3.8-2.4t-a95b", display_name="Qwen3.8 2.4T A95B",
                                context_window=983616, reasoning=True,
                                reasoning_levels=_QWEN_REASONING, default_reasoning_level="xhigh",
                                supports_parallel_tool_calls=False)),
    ("qwen3.8-27b", _cap("qwen3.8-27b", display_name="Qwen3.8 27B", context_window=983616,
                          reasoning=True, reasoning_levels=_QWEN_REASONING,
                          default_reasoning_level="xhigh", input_modalities=("text", "image"),
                          supports_parallel_tool_calls=False)),
    ("qwen3.7-max", _cap("qwen3.7-max", display_name="Qwen3.7 Max", context_window=1000000)),
    ("qwen3.7-plus", _cap("qwen3.7-plus", display_name="Qwen3.7 Plus", context_window=1000000)),
    ("qwen3.6-plus", _cap("qwen3.6-plus", display_name="Qwen3.6 Plus", context_window=1000000)),
    ("qwen3.6-flash", _cap("qwen3.6-flash", display_name="Qwen3.6 Flash")),
    ("qwen3-coder-plus", _cap("qwen3-coder-plus", display_name="Qwen3 Coder Plus", context_window=131072)),
    ("qwen4-max", _cap("qwen4-max", display_name="Qwen4 Max")),
    ("qwen4-max-preview", _cap("qwen4-max-preview", display_name="Qwen4 Max Preview")),
    ("auto", _cap("auto", display_name="Auto")),
    ("glm-5", _cap("glm-5", display_name="GLM-5")),
    ("glm-5.1", _cap("glm-5.1", display_name="GLM-5.1")),
    ("glm-5.2", _cap("glm-5.2", display_name="GLM-5.2")),
    ("glm-5.3", _cap("glm-5.3", display_name="GLM-5.3")),
    ("glm-5.4", _cap("glm-5.4", display_name="GLM-5.4")),
    ("minimax-m2.5", _cap("MiniMax-M2.5", display_name="MiniMax M2.5")),
    ("kimi-k2.5", _cap("kimi-k2.5", display_name="Kimi K2.5")),
    ("kimi-k2.6", _cap("kimi-k2.6", display_name="Kimi K2.6")),
    ("kimi-k2.7-code", _cap("kimi-k2.7-code", display_name="Kimi K2.7 Code")),
    ("kimi-k3.1-pro", _cap("kimi-k3.1-pro", display_name="Kimi K3.1 Pro")),
    ("deepseek-v4-pro", _cap("deepseek-v4-pro", display_name="DeepSeek V4 Pro")),
    ("deepseek-v4-pro-0813", _cap("deepseek-v4-pro-0813", display_name="DeepSeek V4 Pro 0813")),
    ("deepseek-v4-flash-0731", _cap("deepseek-v4-flash-0731", display_name="DeepSeek V4 Flash 0731")),
    ("deepseek-v4.1-flash", _cap("deepseek-v4.1-flash", display_name="DeepSeek V4.1 Flash")),
    ("deepseek-v4.1-flash-1017", _cap("deepseek-v4.1-flash-1017", display_name="DeepSeek V4.1 Flash 1017")),
    ("deepseek-v4.1-flash-1214", _cap("deepseek-v4.1-flash-1214", display_name="DeepSeek V4.1 Flash 1214")),
    ("qwen-image-2.0", _cap("qwen-image-2.0", display_name="Qwen Image 2.0", kind="image",
                            output_modalities=("image",))),
    ("qwen-image-2.0-pro", _cap("qwen-image-2.0-pro", display_name="Qwen Image 2.0 Pro", kind="image",
                                output_modalities=("image",))),
    ("qwen-image-3.0-pro", _cap("qwen-image-3.0-pro", display_name="Qwen Image 3.0 Pro", kind="image",
                                output_modalities=("image",))),
    ("wan2.7-image", _cap("wan2.7-image", display_name="Wan 2.7 Image", kind="image",
                          output_modalities=("image",))),
    ("wan2.7-image-pro", _cap("wan2.7-image-pro", display_name="Wan 2.7 Image Pro", kind="image",
                              output_modalities=("image",))),
    ("wan3.0-video", _cap("wan3.0-video", display_name="Wan 3.0 Video", kind="video",
                          output_modalities=("video",))),
    ("happywan", _cap("happywan", display_name="HappyWan", kind="video",
                      output_modalities=("video",))),
    ("qwen-audio-3.0-tts-plus", _cap("qwen-audio-3.0-tts-plus", display_name="Qwen Audio 3.0 TTS Plus",
                                     kind="audio", output_modalities=("audio",))),
    ("qwen-audio-3.0-asr-flash", _cap("qwen-audio-3.0-asr-flash", display_name="Qwen Audio 3.0 ASR Flash",
                                      kind="audio", input_modalities=("audio",))),
    ("qwen-audio-3.0-realtime-plus", _cap("qwen-audio-3.0-realtime-plus",
                                           display_name="Qwen Audio 3.0 Realtime Plus", kind="audio",
                                           input_modalities=("text", "audio"),
                                           output_modalities=("text", "audio"))),
)

REGISTRY: dict[str, ModelCapability] = {key: value for key, value in _ENTRIES}


def lookup_model_capability(model_id: str, provider: str | None = None) -> ModelCapability | None:
    """按精确型号查找能力；未知型号返回 None，不按前缀猜测。"""
    if not model_id:
        return None
    entry = REGISTRY.get(normalize_capability_model_id(model_id))
    if entry is None:
        return None
    if provider and entry.provider and provider != entry.provider:
        # 同一个模型挂在其它网关时不冒充原厂能力；交给端点目录或真实探测。
        return None
    return entry


def is_confirmed_text_only(model_id: str) -> bool:
    """只有明确登记为纯文本输入的对话模型才返回 True，未知型号 fail-open。"""
    entry = lookup_model_capability(model_id)
    return bool(
        entry
        and entry.kind == "chat"
        and entry.input_modalities == ("text",)
    )
