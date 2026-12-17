"""智能体用例任务在确认和执行之间只绑定模型路由，不复制访问凭据。"""

import hashlib
import json

GENERATION_BINDING_KEY = "_generation_binding"


def generation_binding(
    profile_id: str, protocol: str, base_url: str, model: str, full_url: bool | None,
) -> str:
    """协议档原地改指其他模型时停止生成。密钥轮换不改变路由。"""
    route = [profile_id, protocol, base_url, model, bool(full_url)]
    return hashlib.sha256(json.dumps(route, ensure_ascii=False).encode()).hexdigest()


def public_task_config(config: dict) -> dict:
    """任务和报告只投影业务配置，不修改重跑所需的内部快照。"""
    return {key: value for key, value in config.items() if key != GENERATION_BINDING_KEY}
