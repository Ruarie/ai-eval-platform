"""外部试点反馈契约：成员提交、本人读取与管理员聚合。"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import Field, field_validator

from .accounts import ApiModel

PilotValue = Literal["generation", "review", "traceability", "export", "setup", "other"]


class PilotFeedbackIn(ApiModel):
    """成员提交的试点反馈；范围与数据库约束保持一致。"""

    overall_rating: int = Field(ge=1, le=5)
    completed_without_help: bool
    minutes_spent: int = Field(ge=1, le=480)
    most_valuable: PilotValue
    would_recommend: bool
    pain_point: str = Field(default="", max_length=2000)
    allow_follow_up: bool = False
    case_set_id: str | None = Field(default=None, max_length=64)

    @field_validator("pain_point", mode="before")
    @classmethod
    def trim_pain_point(cls, value: str) -> str:
        """痛点正文只去首尾空白，保留成员原始换行与措辞。"""
        return value.strip() if isinstance(value, str) else value

    @field_validator("case_set_id")
    @classmethod
    def normalize_case_set_id(cls, value: str | None) -> str | None:
        """空字符串按未关联集合处理，避免把空键当作外键查询。"""
        normalized = (value or "").strip()
        return normalized or None


class PilotFeedbackOut(ApiModel):
    """反馈响应；账号名由服务端回填，不携带凭据。"""

    id: str
    user_id: str
    username: str
    overall_rating: int
    completed_without_help: bool
    minutes_spent: int
    most_valuable: PilotValue
    would_recommend: bool
    pain_point: str
    allow_follow_up: bool
    case_set_id: str | None
    created_at: datetime
    updated_at: datetime


class PilotValueCountOut(ApiModel):
    """最有价值环节的单桶计数。"""

    value: PilotValue
    count: int


class PilotFeedbackSummaryOut(ApiModel):
    """管理员聚合；无有效分母时比率保持 null，不用零冒充未知。"""

    total: int
    average_rating: float | None
    independent_completion_rate: float | None
    recommend_rate: float | None
    average_minutes: float | None
    by_valuable: list[PilotValueCountOut]
    recent: list[PilotFeedbackOut]
