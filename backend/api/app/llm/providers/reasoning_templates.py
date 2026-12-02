"""共享思考模板的 API 兼容入口，保持循环调用方的原有安全错误类型。"""

from shared import reasoning_templates as shared_templates
from shared.reasoning_templates import (  # noqa: F401  保留目录公开入口
    TEMPLATES,
    ReasoningTemplate,
    TemplateMode,
    is_newapi_template,
    list_templates,
)

from ..loop_contracts import LlmRequest, LlmRequestError, UnsupportedReasoningEffortError


def _bridge_error(error: shared_templates.TemplateConfigError) -> LlmRequestError:
    """共享纯函数失败映射回既有模型配置分类，调用方无需改变重试逻辑。"""
    if isinstance(error, shared_templates.UnsupportedTemplateEffortError):
        return UnsupportedReasoningEffortError(error.provider, error.effort)
    return LlmRequestError(str(error), code="model_config")


def get_template(template_id: str) -> ReasoningTemplate:
    """按稳定 ID 读取唯一共享目录，并桥接原有错误契约。"""
    try:
        return shared_templates.get_template(template_id)
    except shared_templates.TemplateConfigError as exc:
        raise _bridge_error(exc) from exc


def ensure_template_compatible(
    template_id: str, provider: str, protocol: str, model: str,
) -> ReasoningTemplate:
    """复用供应商和协议硬边界，不把型号名称当作验证证据。"""
    try:
        return shared_templates.ensure_template_compatible(template_id, provider, protocol, model)
    except shared_templates.TemplateConfigError as exc:
        raise _bridge_error(exc) from exc


def resolve_template_options(request: LlmRequest, provider: str, protocol: str) -> dict:
    """Agent 与后台使用同一参数映射，API 仅负责错误兼容。"""
    try:
        return shared_templates.resolve_template_options(request, provider, protocol)
    except shared_templates.TemplateConfigError as exc:
        raise _bridge_error(exc) from exc
