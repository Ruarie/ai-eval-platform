"""API 侧 LLM 调用辅助：Agent 协议档解析与统一调用（AI 生成类端点共用）。

数据集的 AI 合成 / 用例的 AI 生成与补全都复用同一解析链：
``Setting.agent_profile_id`` -> ``ProtocolProfile`` -> 环境文件连接 -> ``call_protocol``。
"""

import json
import logging
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from copy import deepcopy

from shared.dispatch_config import max_inflight_model_calls
from sqlalchemy.orm import Session

from .adapters import AdapterResult, call_protocol
from .config import settings
from .errors import AppError, ErrorCode, log_exception_safely
from .models import ProtocolProfile, Setting
from .routers.profiles import _profile_connection

logger = logging.getLogger("ai-eval.llm_client")

# AI 生成默认超时与 token 上限（生成内容较长，给予充足余量）
DEFAULT_TIMEOUT_S = 120.0
DEFAULT_MAX_TOKENS = 8192
# 截断重试：抬到两倍预算，但不能无限加码（多数供应商单次输出上限 16k–32k）。
TRUNCATION_RETRY_CEILING = 32768

# 同步模型调用并发闸门。
#
# 覆盖检查、AI 补全、数据集合成、黄金 QA 生成都是同步路由，在 Starlette 的共享
# 线程池（默认 40 个线程）里等待模型 120–240 秒。登录、列表、鉴权依赖等所有同步
# 接口也用这同一个池：并发的模型请求一多，整站请求都会排队到超时。这里限制同时
# 等待模型的线程数，超出时立即返回 RATE_LIMITED，让用户稍后重试，而不是让整站卡住。
# 上限在每次占用时读取管理设置 max_inflight_model_calls，不使用进程启动时固化的信号量。
_sync_slot_changed = threading.Condition()
_sync_inflight = 0
# 拿不到名额时最多等这么久：短暂的并发峰值可以排上，持续占满则快速失败。
_SYNC_MODEL_WAIT_S = 2.0


def inflight_model_call_limit() -> int:
    """执行时读取管理设置 max_inflight_model_calls。

    行缺失或值非法时回退 ``sync_model_concurrency``（默认 8）。读库失败同样回退，
    且不把连接串或异常原文写进日志。
    """
    fallback = settings.sync_model_concurrency
    raw = None
    try:
        from .db import SessionLocal

        db = SessionLocal()
        try:
            row = db.query(Setting).filter(Setting.key == "max_inflight_model_calls").first()
            raw = row.value if row is not None else None
        finally:
            db.close()
    except Exception:
        logger.warning("读取 max_inflight_model_calls 失败，回退 sync_model_concurrency=%s", fallback)
        return max_inflight_model_calls(None, fallback=fallback)
    return max_inflight_model_calls(raw, fallback=fallback)


@contextmanager
def sync_model_slot() -> Iterator[None]:
    """同步路由占用一个模型调用名额；名额耗尽时抛 RATE_LIMITED（HTTP 429）。

    只给在请求线程里等待模型的同步路由使用。后台任务（会话标题）与 Worker 不占用：
    它们不在请求线程池里，也不该因为页面请求多而被拒。名额按当前管理设置计算。
    """
    global _sync_inflight
    deadline = time.monotonic() + _SYNC_MODEL_WAIT_S
    while True:
        limit = inflight_model_call_limit()
        with _sync_slot_changed:
            if _sync_inflight < limit:
                _sync_inflight += 1
                break
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                logger.warning("同步模型调用名额耗尽 limit=%s", limit)
                raise AppError(ErrorCode.RATE_LIMITED, "当前 AI 请求较多，请稍后再试")
            _sync_slot_changed.wait(timeout=remaining)
    try:
        yield
    finally:
        with _sync_slot_changed:
            _sync_inflight -= 1
            _sync_slot_changed.notify_all()


def resolve_agent_profile(db: Session) -> ProtocolProfile:
    """按 Agent 设置解析协议档；未配置/未启用 agent 用途时抛 VALIDATION。"""
    setting = db.query(Setting).filter(Setting.key == "agent_profile_id").first()
    profile_id = setting.value if setting else None
    if not isinstance(profile_id, str) or not profile_id:
        raise AppError(ErrorCode.VALIDATION, "尚未配置 Agent 协议档，无法调用 AI 生成")
    profile = db.query(ProtocolProfile).filter(ProtocolProfile.id == profile_id).first()
    if not profile:
        raise AppError(ErrorCode.VALIDATION, "Agent 协议档不存在")
    if "agent" not in (profile.usages or []):
        raise AppError(ErrorCode.VALIDATION, "协议档未启用 agent 用途")
    if getattr(profile, "visibility", "platform") != "platform":
        raise AppError(ErrorCode.VALIDATION, "平台默认模型不能使用个人模型")
    return profile


def _truncated(result: AdapterResult) -> bool:
    """输出是否被 max_tokens 截断（两类协议的终止原因已在适配层归一）。"""
    return getattr(result, "finish_reason", None) == "length"


def call_agent_model(
    db: Session,
    system: str,
    user: str,
    *,
    temperature: float = 0.3,
    max_tokens: int = DEFAULT_MAX_TOKENS,
    timeout_s: float = DEFAULT_TIMEOUT_S,
) -> AdapterResult:
    """按当前 Agent 协议档调用模型。双模型对比改走 ``call_profile_model``。"""
    return call_profile_model(
        resolve_agent_profile(db),
        system,
        user,
        temperature=temperature,
        max_tokens=max_tokens,
        timeout_s=timeout_s,
    )


def call_profile_model(
    profile: ProtocolProfile,
    system: str,
    user: str,
    *,
    temperature: float = 0.3,
    max_tokens: int = DEFAULT_MAX_TOKENS,
    timeout_s: float = DEFAULT_TIMEOUT_S,
) -> AdapterResult:
    """按指定协议档调用模型。连接在进入函数时读完，调用本身不再碰数据库会话。

    被 ``max_tokens`` 截断时先抬预算重试一次：截断只会产出半截 JSON，直接
    报「无法解析」既误导用户（看起来像模型乱写），也浪费一次完整调用的成本。
    重试仍截断才以 BUDGET_EXCEEDED 明确告知「减少条数重试」。
    """
    # 个人协议档仅使用自身凭据，跨线程快照也必须保留这个归属边界。
    allow_alias = getattr(profile, "visibility", None) != "personal"
    base_url, model, api_key = _profile_connection(profile, allow_global_alias=allow_alias)
    if not base_url or not model or not api_key:
        missing = "、".join(
            name for name, value in (("URL", base_url), ("模型", model), ("API Key", api_key)) if not value
        )
        raise AppError(ErrorCode.VALIDATION, f"Agent 协议档「{profile.name}」未配置完整（缺 {missing}）")

    from .profile_env import read_profile_env

    profile_env_values = read_profile_env(profile.id)
    full_url = profile_env_values.full_url
    # 进入模型调用前固化 ORM 元数据，后台与同步入口遵守同一模板探测门禁。
    reasoning_template_id = getattr(profile, "reasoning_template_id", None)
    reasoning_probe = deepcopy(getattr(profile, "reasoning_probe", None))

    def invoke(budget: int) -> AdapterResult:
        """用同一模板及探测快照调用，截断重试只改变输出预算。"""
        return call_protocol(
            full_url=full_url,
            protocol=profile.protocol,
            base_url=base_url,
            model=model,
            api_key=api_key,
            messages=[{"role": "user", "content": user}],
            system=system,
            temperature=temperature,
            max_tokens=budget,
            anthropic_version=profile.anthropic_version,
            timeout_s=timeout_s,
            reasoning_template_id=reasoning_template_id,
            reasoning_probe=reasoning_probe,
            custom_headers=getattr(profile_env_values, "custom_headers", {}) or {},
        )

    try:
        result = invoke(max_tokens)
        if _truncated(result):
            retry_budget = min(TRUNCATION_RETRY_CEILING, max_tokens * 2)
            if retry_budget > max_tokens:
                logger.warning(
                    "AI 生成输出被截断（max_tokens=%s，已用 %s），抬预算重试",
                    max_tokens,
                    (result.usage or {}).get("completion_tokens"),
                )
                result = invoke(retry_budget)
                max_tokens = retry_budget
        if _truncated(result):
            raise AppError(
                ErrorCode.BUDGET_EXCEEDED,
                f"模型输出被长度上限截断（max_tokens={max_tokens}），请减少生成条数或拆分需求后重试",
            )
        return result
    except AppError:
        # 上游 4xx/5xx / 超时 / 协议不支持已归一为 AppError，直接透传
        raise
    except Exception as exc:
        log_exception_safely(logger, logging.ERROR, "AI 生成调用未预期异常", exc=exc)
        raise AppError(ErrorCode.INTERNAL, "AI 生成调用失败，请稍后重试") from exc


def extract_json_array(text: str) -> list[dict]:
    """容错提取 JSON 数组；解析实现与用例生成共用 ``shared.casegen``。"""
    from shared.casegen import extract_json_array as _extract

    try:
        return _extract(text)
    except ValueError as exc:
        # 保持既有错误码与文案：调用方按 UPSTREAM 展示「模型输出不可解析」。
        raise AppError(ErrorCode.UPSTREAM, str(exc)) from exc
    except json.JSONDecodeError as exc:
        raise AppError(ErrorCode.UPSTREAM, "模型输出无法解析为 JSON 数组") from exc
