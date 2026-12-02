"""从服务器环境登记平台内置模型，仅持久化非敏感元数据。"""

import logging

from shared.profile_env import PLATFORM_MODEL_PROFILE_ID, platform_model_ready
from sqlalchemy.orm import Session

from .models import ProtocolProfile, Setting
from .profile_env import read_profile_env

logger = logging.getLogger("ai-eval.platform-model")


def bootstrap_platform_model(db: Session) -> bool:
    """幂等登记一个只读平台模型并设为默认；不写环境文件或数据库密钥。"""
    values = read_profile_env(PLATFORM_MODEL_PROFILE_ID)
    if not platform_model_ready(values):
        if any((values.base_url, values.model, values.api_key)):
            logger.warning("平台内置模型未登记：请检查 PLATFORM_MODEL 三项配置是否完整、地址是否合法")
        return False

    profile = db.get(ProtocolProfile, PLATFORM_MODEL_PROFILE_ID)
    if profile is None:
        profile = ProtocolProfile(
            id=PLATFORM_MODEL_PROFILE_ID,
            name="平台内置模型",
            protocol="openai_chat",
            base_url=values.base_url,
            model=values.model,
            encrypted_key=None,
            usages=["agent"],
            visibility="platform",
            owner_id=None,
            context_window=200000,
            max_output_tokens=8192,
            tool_call_mode="native",
        )
        db.add(profile)
    else:
        # 仅同步服务器元数据；任何调用凭据始终由 read_profile_env 只读解析。
        profile.base_url = values.base_url
        profile.model = values.model
        profile.encrypted_key = None

    default = db.get(Setting, "agent_profile_id")
    if default is None:
        db.add(Setting(key="agent_profile_id", value=PLATFORM_MODEL_PROFILE_ID))
    else:
        default.value = PLATFORM_MODEL_PROFILE_ID
    db.commit()
    return True
