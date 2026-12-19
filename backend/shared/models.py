"""平台 M1 数据库模型（api / worker 共享的单一事实源）。

实体主键保持 UUID 字符串，以兼容首个骨架迁移；需要由前端扩展的
半结构化字段使用 PostgreSQL JSONB，其余可查询事实均使用独立列。
"""

import uuid
from datetime import UTC, datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import declarative_base
from sqlalchemy.types import UserDefinedType

Base = declarative_base()


class PgVectorType(UserDefinedType):
    """不引入额外 ORM 依赖的 pgvector 列类型；仅记忆层模型使用。"""

    cache_ok = True

    def __init__(self, dimensions: int = 1536) -> None:
        self.dimensions = dimensions

    def get_col_spec(self, **_kwargs: object) -> str:
        """生成 PostgreSQL pgvector 的确定维度列定义。"""
        return f"vector({self.dimensions})"

    def bind_processor(self, _dialect: object):
        """将 Python 浮点数组安全序列化为 PostgreSQL vector 文本。"""
        def process(value: list[float] | str | None) -> str | None:
            if value is None or isinstance(value, str):
                return value
            return "[" + ",".join(str(float(item)) for item in value) + "]"

        return process

    def result_processor(self, _dialect: object, _coltype: object):
        """将 pgvector 文本恢复为浮点数组，异常值只作为空向量处理。"""
        def process(value: str | list[float] | None) -> list[float] | None:
            if value is None or isinstance(value, list):
                return value
            try:
                return [float(item) for item in value.strip("[]").split(",") if item]
            except (TypeError, ValueError):
                return None

        return process


def utcnow() -> datetime:
    """返回数据库默认使用的 UTC 当前时间。"""
    return datetime.now(UTC)


def uuid_str() -> str:
    """生成与 API 契约一致的 UUID 字符串主键。"""
    return str(uuid.uuid4())


class User(Base):
    """单一成员账号及浏览器认证失效版本。"""

    __tablename__ = "users"

    id = Column(String, primary_key=True, default=uuid_str)
    username = Column(String, unique=True, nullable=False, index=True)
    display_name = Column(String, nullable=True)
    email = Column(String, unique=True, nullable=True, index=True)
    password_hash = Column(String, nullable=False)
    role = Column(String, nullable=False, default="member")
    # V1.83 起「首次登录强制改密」机制废除：列保留（兼容历史行与响应），默认不再置 True。
    must_change_password = Column(Boolean, nullable=False, default=False)
    disabled = Column(Boolean, nullable=False, default=False)
    auth_version = Column(Integer, nullable=False, default=1)
    last_login_at = Column(DateTime(timezone=True), nullable=True)
    last_login_ip = Column(String, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)


class Workspace(Base):
    """用户工作区（用户自管数据域，会话绑定的沙箱隔离单元；设计文档 F1/G1）。

    - ``id`` = uuid 稳定引用，同时是数据卷目录名（``data/workspaces/<id>``）；
    - 注销 = **软删**（``deleted_at`` 标记，行保留供审计与复活——legacy 导入即
      清标记；绑定会话 resolve 因行态校验 fail-closed）；
    - ``purge`` 才真删行 + 目录：事务内先显式解绑全部 ``sessions.workspace_id``
      引用（FK ``ON DELETE RESTRICT`` 兜底，**禁用 SET NULL**——静默回落违背
      fail-closed 承诺）；
    - ``name`` 每属主**活跃行**唯一（部分唯一索引；软删行占名不阻止复活与重建）。
    """

    __tablename__ = "workspaces"
    __table_args__ = (
        CheckConstraint("kind IN ('local', 'ssh')", name="ck_workspaces_kind"),
        Index(
            "uq_workspaces_owner_name_active",
            "owner_id",
            "name",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    id = Column(String, primary_key=True, default=uuid_str)
    # 创建者（owner）始终不变；跨用户共享写不在初版范围。
    owner_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    name = Column(String, nullable=False)
    # 注销标记（软删）；行态区分活跃/已注销是孤儿守卫与复活路径的前提。
    deleted_at = Column(DateTime(timezone=True), nullable=True, index=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)
    # ─── 远程（SSH）工作区 ──────────────────────────────────────────
    # local：沿用 data/workspaces/<id> 本地目录；ssh：通过 SFTP/SSH 访问远程主机目录。
    kind = Column(String(16), nullable=False, default="local", server_default="local")
    ssh_host = Column(String(200), nullable=True)
    ssh_port = Column(Integer, nullable=True)
    ssh_user = Column(String(100), nullable=True)
    # 认证方式：key_file（服务端预置私钥，默认）/ password（连接时临时提供，不落库）。
    auth_type = Column(String(16), nullable=False, default="key_file", server_default="key_file")
    # 私钥文件名（相对 WORKSPACE_SSH_KEY_DIR），平台不保存私钥内容本身。
    ssh_key_name = Column(String(200), nullable=True)
    # 远程根目录：允许绝对路径，但文件操作仍拒绝 .. 穿越与私钥目录。
    remote_root = Column(String(500), nullable=True)


class Session(Base):
    """Agent 对话会话，不承载浏览器登录 Cookie。"""

    __tablename__ = "sessions"
    __table_args__ = (
        CheckConstraint(
            "visibility IN ('private', 'team')", name="ck_sessions_visibility"
        ),
        Index("ix_sessions_visibility_deleted_at", "visibility", "deleted_at"),
        # 审批卡 TTL 扫描只关心「仍有待确认卡」的会话：部分索引把每轮全表扫描
        # 收敛为索引扫描，会话表增长后不会线性拖慢后台收尸循环。
        # 索引键用主键而非 JSONB 值本身：确认卡含完整 TaskSpec，可能远超 btree 单行 2704 字节上限。
        Index(
            "ix_sessions_pending_confirm",
            "id",
            postgresql_where=text("pending_confirm IS NOT NULL"),
        ),
    )

    id = Column(String, primary_key=True, default=uuid_str)
    # 创建者（owner）始终不变；团队共享不改变资产归属。
    user_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    title = Column(String, nullable=False, default="新会话")
    # 创建时固定执行协议；历史 legacy 会话保留原值，运行中禁止切换引擎。
    engine_version = Column(String, nullable=False, default="agent_loop_v2", server_default="agent_loop_v2")
    # private 仅 owner 可访问；team 对当前内部团队的正常成员开放协作。
    visibility = Column(
        String,
        nullable=False,
        default="private",
        server_default=text("'private'"),
    )
    # 软删除仅隐藏会话入口，消息、事件、任务和报告仍保留供审计回溯。
    deleted_at = Column(DateTime(timezone=True), nullable=True, index=True)
    # 当前未 ack 的确认卡（TaskSpec）；刷新回放优先读此列，禁止只靠进程内字典
    # none_as_null：ORM 置 None 写入 SQL NULL 而非 JSON null，IS NULL 判定与部分索引才正确。
    pending_confirm = Column(JSONB(none_as_null=True), nullable=True)
    # 确认卡属于提出该卡的成员，团队协作者不能替其确认、拒绝或覆盖。
    pending_confirm_author_id = Column(String, ForeignKey("users.id"), nullable=True)
    # 会话内 WS 事件号计数器：取号用 UPDATE ... RETURNING 一条语句完成，
    # 不再每次 SELECT MAX(event_id) 扫索引；迁移时按历史最大值回填。
    last_event_id = Column(
        BigInteger, nullable=False, default=0, server_default=text("0")
    )
    # dsh 借鉴 D7/F1：工作区绑定（数据域归属）。首条消息发送落库时固化、运行期
    # 不可变（换绑 = 新建会话）；null/null = legacy 临时工作区（现状兜底）。
    # FK ON DELETE RESTRICT——purge 需先显式解绑，绝不用 SET NULL（静默回落 legacy）。
    workspace_id = Column(
        String, ForeignKey("workspaces.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    scope_path = Column(String, nullable=True)
    # 三档权限等级（tier1/tier2/tier3）；null = 继承全局 settings.permission_tier_default。
    # 运行期由 loop_wiring.context_factory 解析进 ToolExecutionContext，不进入模型上下文。
    permission_tier = Column(String, nullable=True)
    # /compact 摘要与窗口游标（messages.id）；从未压缩时皆为空
    compact_summary = Column(Text, nullable=True)
    compact_keep_from = Column(String, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)


class Message(Base):
    """可通过 REST 回放的会话文本和已上传附件引用。"""

    __tablename__ = "messages"
    __table_args__ = (
        # 同一浏览器重连重发同一个 client_message_id 时只保留一条用户消息。
        UniqueConstraint(
            "session_id", "client_message_id", name="uq_messages_session_client_message"
        ),
        # 用量中心按时间窗口倒序取消息：单列 session_id 索引用不上。
        Index("ix_messages_created_at", "created_at"),
    )

    id = Column(String, primary_key=True, default=uuid_str)
    session_id = Column(String, ForeignKey("sessions.id"), nullable=False, index=True)
    role = Column(String, nullable=False)
    content = Column(Text, nullable=False)
    attachments = Column(JSONB, nullable=False, default=list)
    # user 消息记录实际发言人；assistant/system 由平台生成，保留为空。
    author_id = Column(String, ForeignKey("users.id"), nullable=True, index=True)
    # 浏览器生成的幂等键，仅 user 消息使用，供实时回显去重。
    client_message_id = Column(String(128), nullable=True)
    # assistant 交付句的回复生成耗时（毫秒）：从本轮 user_message 入 Harness 到交付的墙钟时长。
    # 仅 assistant 消息非空，user/system 保持 NULL；历史回放供前端气泡展示「耗时 x 秒」。
    latency_ms = Column(Integer, nullable=True)
    # turn 级观测指标快照（仅 assistant 消息）：模型轮数/token 用量/工具成败计数，
    # 由 react 收尾时随 assistant_message 事件写入，供前端气泡与性能归因展示。
    turn_stats = Column(JSONB, nullable=True)
    # 消息生成元数据快照（仅 assistant 消息记录实际生成该回答的模型与协议档快照，切换全局模型时不漂移）。
    model_name = Column(String(255), nullable=True)
    profile_id = Column(String(64), nullable=True)
    profile_name = Column(String(255), nullable=True)
    provider = Column(String(64), nullable=True)
    # 记忆层溯源：历史存量回填为 message:{id}，新消息由写入方一次性指定。
    source_id = Column(String, nullable=False, index=True)
    source_version = Column(Integer, nullable=False, default=1)
    origin_trace_id = Column(String, nullable=True, index=True)
    origin_span_id = Column(String, nullable=True)
    # forget/撤权后只禁止记忆召回，不删除 REST 审计消息。
    memory_revoked = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class KnowledgeMemory(Base):
    """同库 pgvector 知识记忆；ACL/撤权先过滤，再由 MemoryPort 提供给 Context。"""

    __tablename__ = "memory_knowledge"
    __table_args__ = (
        Index("ix_memory_knowledge_tenant_source", "tenant_id", "source_id"),
        Index("ix_memory_knowledge_revoked", "memory_revoked"),
    )

    id = Column(String, primary_key=True, default=uuid_str)
    tenant_id = Column(String, nullable=False, index=True)
    source_id = Column(String, nullable=False, index=True)
    source_version = Column(Integer, nullable=False, default=1)
    content = Column(Text, nullable=False)
    embedding = Column(PgVectorType(1536), nullable=True)
    # metadata 是 SQLAlchemy 保留属性名，模型属性使用 meta，数据库列仍为 metadata。
    meta = Column("metadata", JSONB, nullable=False, default=dict)
    acl = Column(String, nullable=False, default="tenant")
    acl_user_ids = Column(JSONB, nullable=False, default=list)
    origin_trace_id = Column(String, nullable=True, index=True)
    origin_span_id = Column(String, nullable=True)
    memory_revoked = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)


class WsEvent(Base):
    """按会话单调事件号持久化的 WebSocket 事件。"""

    __tablename__ = "ws_events"
    __table_args__ = (
        UniqueConstraint("session_id", "event_id", name="uq_ws_events_session_event"),
        Index("ix_ws_events_session_event", "session_id", "event_id"),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    session_id = Column(String, ForeignKey("sessions.id"), nullable=False, index=True)
    task_id = Column(String, nullable=True, index=True)
    event_id = Column(BigInteger, nullable=False)
    event = Column(String, nullable=False)
    payload = Column(JSONB, nullable=False, default=dict)
    ts = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class AgentRuntimeState(Base):
    """新循环的会话写者、回合占用和两个独立递增序号。"""

    __tablename__ = "agent_runtime_state"
    session_id = Column(String, ForeignKey("sessions.id"), primary_key=True)
    writer_id = Column(String, nullable=True)
    active_turn = Column(Integer, nullable=True)
    last_turn = Column(Integer, nullable=False, default=0)
    next_seq = Column(BigInteger, nullable=False, default=0)
    last_cursor = Column(BigInteger, nullable=False, default=0)
    worker_event_id = Column(BigInteger, nullable=False, default=0)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)


class AgentEvent(Base):
    """可重建模型历史的不可变事实；logical_key 防止重复结果与重复命令。"""

    __tablename__ = "agent_events"
    __table_args__ = (
        UniqueConstraint("session_id", "seq", name="uq_agent_events_session_seq"),
        UniqueConstraint("session_id", "logical_key", name="uq_agent_events_logical_key"),
        # 用量中心按时间窗口统计助手消息：没有该索引时扫描全部事实。
        Index("ix_agent_events_type_created_at", "type", "created_at"),
    )
    id = Column(String, primary_key=True, default=uuid_str)
    session_id = Column(String, ForeignKey("sessions.id"), nullable=False, index=True)
    seq = Column(BigInteger, nullable=False)
    type = Column(String, nullable=False)
    logical_key = Column(String, nullable=True)
    envelope = Column(JSONB, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class SessionStream(Base):
    """WS v2 提交顺序流；cursor 不复用源事实 seq 或 legacy event_id。"""

    __tablename__ = "session_stream"
    __table_args__ = (
        UniqueConstraint("session_id", "cursor", name="uq_session_stream_cursor"),
        UniqueConstraint("session_id", "source_kind", "source_id", "projection_kind",
                         name="uq_session_stream_source"),
    )
    id = Column(String, primary_key=True, default=uuid_str)
    session_id = Column(String, ForeignKey("sessions.id"), nullable=False, index=True)
    cursor = Column(BigInteger, nullable=False)
    source_kind = Column(String, nullable=False)
    source_id = Column(String, nullable=False)
    projection_kind = Column(String, nullable=False)
    envelope = Column(JSONB, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class WorkspaceExecutionGuard(Base):
    """跨会话持久执行隔离；未知远端副作用必须可信对账后才能解除。"""

    __tablename__ = "workspace_execution_guards"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'quarantined', 'released')", name="ck_workspace_guard_status"),
        Index("ix_workspace_guard_scope_status", "scope_path", "status"),
    )
    execution_id = Column(String, primary_key=True)
    session_id = Column(String, ForeignKey("sessions.id"), nullable=False, index=True)
    scope_path = Column(String, nullable=False)
    access = Column(String, nullable=False)
    status = Column(String, nullable=False, default="active")
    attempt_id = Column(String, nullable=False)
    call_id = Column(String, nullable=False)
    owner_id = Column(String, ForeignKey("users.id"), nullable=False)
    evidence = Column(JSONB, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)


class AgentCollaboration(Base):
    """主回合内一次前台专家协作；状态与预算快照可在浏览器重连后恢复。"""

    __tablename__ = "agent_collaborations"
    __table_args__ = (
        CheckConstraint(
            "status IN ('running', 'succeeded', 'failed', 'cancelled')",
            name="ck_agent_collaborations_status",
        ),
        UniqueConstraint("session_id", "root_turn", name="uq_agent_collaborations_root_turn"),
        Index("ix_agent_collaborations_session_created", "session_id", "created_at"),
    )

    id = Column(String, primary_key=True, default=uuid_str)
    session_id = Column(String, ForeignKey("sessions.id"), nullable=False, index=True)
    owner_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    root_turn = Column(Integer, nullable=False)
    status = Column(String, nullable=False, default="running")
    goal = Column(Text, nullable=False, default="")
    budget = Column(JSONB, nullable=False, default=dict)
    cancel_requested = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)
    finished_at = Column(DateTime(timezone=True), nullable=True)


class AgentInstance(Base):
    """冻结专家定义、模型档和委派边界的协作实例。"""

    __tablename__ = "agent_instances"
    __table_args__ = (
        CheckConstraint("depth >= 1", name="ck_agent_instances_depth"),
        Index("ix_agent_instances_collaboration_created", "collaboration_id", "created_at"),
    )

    id = Column(String, primary_key=True, default=uuid_str)
    collaboration_id = Column(
        String, ForeignKey("agent_collaborations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    parent_instance_id = Column(String, ForeignKey("agent_instances.id"), nullable=True)
    expert_id = Column(String, nullable=False)
    expert_snapshot = Column(JSONB, nullable=False)
    profile_snapshot = Column(JSONB, nullable=False)
    permission_snapshot = Column(JSONB, nullable=False)
    depth = Column(Integer, nullable=False, default=1)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class AgentRun(Base):
    """专家实例的一次真实 AgentLoop 运行及其可查询终态。"""

    __tablename__ = "agent_runs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('queued', 'running', 'succeeded', 'failed', 'cancelled')",
            name="ck_agent_runs_status",
        ),
        UniqueConstraint("instance_id", "generation", name="uq_agent_runs_instance_generation"),
        Index("ix_agent_runs_collaboration_status", "collaboration_id", "status"),
    )

    id = Column(String, primary_key=True, default=uuid_str)
    collaboration_id = Column(
        String, ForeignKey("agent_collaborations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    instance_id = Column(
        String, ForeignKey("agent_instances.id", ondelete="CASCADE"), nullable=False, index=True
    )
    generation = Column(Integer, nullable=False, default=1)
    status = Column(String, nullable=False, default="queued")
    goal = Column(Text, nullable=False)
    output_contract = Column(Text, nullable=False)
    result = Column(JSONB, nullable=True)
    error_code = Column(String, nullable=True)
    cancel_requested = Column(Boolean, nullable=False, default=False)
    next_seq = Column(BigInteger, nullable=False, default=0)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    started_at = Column(DateTime(timezone=True), nullable=True)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)
    finished_at = Column(DateTime(timezone=True), nullable=True)


class AgentRunEvent(Base):
    """单个专家运行的不可变事实日志；不与主会话历史混写。"""

    __tablename__ = "agent_run_events"
    __table_args__ = (
        UniqueConstraint("run_id", "seq", name="uq_agent_run_events_run_seq"),
        UniqueConstraint("run_id", "logical_key", name="uq_agent_run_events_logical_key"),
        Index("ix_agent_run_events_run_seq", "run_id", "seq"),
    )

    id = Column(String, primary_key=True, default=uuid_str)
    run_id = Column(String, ForeignKey("agent_runs.id", ondelete="CASCADE"), nullable=False)
    seq = Column(BigInteger, nullable=False)
    type = Column(String, nullable=False)
    logical_key = Column(String, nullable=True)
    envelope = Column(JSONB, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class AgentCommandReceipt(Base):
    """模型调度变更命令的幂等回执；同一调用不能用不同参数重放。"""

    __tablename__ = "agent_command_receipts"
    __table_args__ = (
        UniqueConstraint("caller_run_id", "call_id", name="uq_agent_command_receipts_call"),
    )

    id = Column(String, primary_key=True, default=uuid_str)
    collaboration_id = Column(
        String, ForeignKey("agent_collaborations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    caller_run_id = Column(String, nullable=False)
    call_id = Column(String, nullable=False)
    command = Column(String, nullable=False)
    fingerprint = Column(String, nullable=False)
    result = Column(JSONB, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class ProtocolProfile(Base):
    """两类协议档及仅写入的加密上游凭据。"""

    __tablename__ = "protocol_profiles"
    __table_args__ = (
        CheckConstraint(
            "protocol IN ('openai_chat', 'openai_responses', 'anthropic_messages')",
            name="ck_protocol_profiles_protocol",
        ),
    )

    id = Column(String, primary_key=True, default=uuid_str)
    name = Column(String, nullable=False)
    protocol = Column(String, nullable=False)
    base_url = Column(String, nullable=False)
    model = Column(String, nullable=False)
    usages = Column(JSONB, nullable=False, default=list)
    anthropic_version = Column(String, nullable=True)
    encrypted_key = Column(Text, nullable=True)
    context_window = Column(Integer, nullable=False, default=200000)
    # 单回合模型输出上限（max_tokens）：长文档总结/导出类任务可调大，
    # 避免回答在 8192 token 处被上游截断；未配置时回退 8192。
    max_output_tokens = Column(Integer, nullable=False, default=8192, server_default="8192")
    # 兼容优先：只有经人工验证的协议档才显式开启上游原生 tools。
    tool_call_mode = Column(
        String, nullable=False, default="native", server_default="native"
    )
    # 受控思考模板与真实探测结果；结果不保存凭据、上游正文或请求体。
    reasoning_template_id = Column(String, nullable=True)
    reasoning_probe = Column(JSONB, nullable=True)
    reasoning_config_version = Column(Integer, nullable=False, default=1, server_default="1")
    # 模型归属：platform = 管理端维护的平台公共模型；personal = 成员私有模型。
    # owner_id 为空仅表示平台模型；个人模型必须带属主，凭据仍只写环境文件。
    visibility = Column(String, nullable=False, default="platform", server_default="platform")
    owner_id = Column(
        String, ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True
    )
    created_by = Column(String, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)


class StoredFile(Base):
    """本地文件卷的元数据，二进制内容不进入 PostgreSQL。"""

    __tablename__ = "files"

    id = Column(String, primary_key=True, default=uuid_str)
    filename = Column(String, nullable=False)
    content_type = Column(String, nullable=True)
    size_bytes = Column(BigInteger, nullable=False)
    sha256 = Column(String(64), nullable=False, index=True)
    storage_path = Column(String, nullable=False, unique=True)
    kind = Column(String, nullable=True)
    uploaded_by = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class Dataset(Base):
    """数据集容器：正式评测只读取 active_version_id 指向的不可变版本。"""

    __tablename__ = "datasets"

    id = Column(String, primary_key=True, default=uuid_str)
    name = Column(String, nullable=False)
    version = Column(Integer, nullable=False, default=1)
    row_count = Column(Integer, nullable=False, default=0)
    # 待补全行数：question/reference 任一缺失的行计入，且不进评分分母
    pending_complete_count = Column(Integer, nullable=False, default=0)
    # 默认评判口径，契约取值如 contain / exact / judge，由评测执行侧解释
    metric = Column(String, nullable=False, default="contain")
    folder_id = Column(String, ForeignKey("dataset_folders.id"), nullable=True)
    # 自定义扩展列定义数组：[{key, name, type, required?, sort_order}]
    column_schema = Column(JSONB, nullable=False, default=list)
    # 容器状态与当前可评测版本分离，新的 staging 导入不影响旧 active 版本。
    status = Column(String, nullable=False, default="draft", server_default="draft")
    active_version_id = Column(
        String,
        ForeignKey("dataset_versions.id", name="fk_datasets_active_version", use_alter=True),
        nullable=True,
        index=True,
    )
    created_by = Column(String, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class DatasetCatalogEntry(Base):
    """公开基准的稳定来源身份；可导入制品由其 release 另行冻结。"""

    __tablename__ = "dataset_catalog_entries"

    id = Column(String, primary_key=True, default=uuid_str)
    name = Column(String, nullable=False)
    upstream_owner = Column(String, nullable=False)
    official_project_url = Column(Text, nullable=False)
    allowed_domains = Column(JSONB, nullable=False, default=list)
    purpose = Column(String, nullable=False, default="internal_evaluation_only")
    evidence_refs = Column(JSONB, nullable=False, default=list)
    status = Column(String, nullable=False, default="draft", index=True)
    submitted_by = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)


class DatasetCatalogRelease(Base):
    """目录来源的一次不可变 release manifest；审核后禁止原地修改。"""

    __tablename__ = "dataset_catalog_releases"
    __table_args__ = (
        UniqueConstraint("catalog_entry_id", "manifest_hash", name="uq_catalog_release_manifest"),
    )

    id = Column(String, primary_key=True, default=uuid_str)
    catalog_entry_id = Column(String, ForeignKey("dataset_catalog_entries.id"), nullable=False, index=True)
    display_version = Column(String, nullable=False)
    source_revision = Column(String, nullable=False)
    manifest = Column(JSONB, nullable=False, default=dict)
    manifest_hash = Column(String(64), nullable=False, index=True)
    license = Column(JSONB, nullable=False, default=dict)
    allowed_splits = Column(JSONB, nullable=False, default=list)
    filter_schema = Column(JSONB, nullable=False, default=dict)
    parser_id = Column(String, nullable=False)
    parser_version = Column(String, nullable=False)
    task_family = Column(String, nullable=False)
    support_status = Column(String, nullable=False, default="review_required")
    risk_labels = Column(JSONB, nullable=False, default=list)
    status = Column(String, nullable=False, default="draft", index=True)
    submitted_by = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    approved_by = Column(String, ForeignKey("users.id"), nullable=True)
    approved_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)


class DatasetCatalogReview(Base):
    """目录/release 的追加式审核记录；双人复核由服务层校验。"""

    __tablename__ = "dataset_catalog_reviews"

    id = Column(String, primary_key=True, default=uuid_str)
    catalog_entry_id = Column(String, ForeignKey("dataset_catalog_entries.id"), nullable=True, index=True)
    release_id = Column(String, ForeignKey("dataset_catalog_releases.id"), nullable=True, index=True)
    actor_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    action = Column(String, nullable=False)
    previous_status = Column(String, nullable=True)
    next_status = Column(String, nullable=False)
    manifest_hash = Column(String(64), nullable=True)
    note = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class DatasetImport(Base):
    """独立导入队列主记录；不复用评测 Task，也不产生评测报告。"""

    __tablename__ = "dataset_imports"
    __table_args__ = (
        UniqueConstraint("request_fingerprint", name="uq_dataset_import_fingerprint"),
        Index("ix_dataset_import_queue", "status", "created_at"),
    )

    id = Column(String, primary_key=True, default=uuid_str)
    dataset_id = Column(String, ForeignKey("datasets.id"), nullable=False, index=True)
    catalog_release_id = Column(String, ForeignKey("dataset_catalog_releases.id"), nullable=False, index=True)
    request_fingerprint = Column(String(64), nullable=False)
    manifest = Column(JSONB, nullable=False, default=dict)
    manifest_hash = Column(String(64), nullable=False, index=True)
    status = Column(String, nullable=False, default="queued", index=True)
    stage = Column(String, nullable=False, default="queued")
    attempt = Column(Integer, nullable=False, default=0)
    max_attempts = Column(Integer, nullable=False, default=3)
    lease_token = Column(String(64), nullable=True, unique=True)
    lease_owner = Column(String, nullable=True)
    lease_expires_at = Column(DateTime(timezone=True), nullable=True, index=True)
    staging_revision = Column(Integer, nullable=False, default=0)
    summary = Column(JSONB, nullable=False, default=dict)
    error = Column(JSONB, nullable=False, default=dict)
    created_by = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    reviewed_by = Column(String, ForeignKey("users.id"), nullable=True)
    # Worker 能力码快照：不保存角色名，消费时按当前账号重新求值。
    required_capability = Column(
        String(64), nullable=False, default="dataset:import", server_default="dataset:import"
    )
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)


class DatasetImportAttempt(Base):
    """导入作业的单次领取与执行记录，用于租约回收和失败诊断。"""

    __tablename__ = "dataset_import_attempts"
    __table_args__ = (UniqueConstraint("import_id", "attempt_no", name="uq_dataset_import_attempt"),)

    id = Column(String, primary_key=True, default=uuid_str)
    import_id = Column(String, ForeignKey("dataset_imports.id"), nullable=False, index=True)
    attempt_no = Column(Integer, nullable=False)
    worker_id = Column(String, nullable=True)
    lease_token = Column(String(64), nullable=False, unique=True)
    stage = Column(String, nullable=False, default="queued")
    error_code = Column(String, nullable=True)
    error_summary = Column(Text, nullable=True)
    started_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    finished_at = Column(DateTime(timezone=True), nullable=True)


class DatasetSourceArtifact(Base):
    """Worker 实际取得的制品快照；哈希与 release manifest 一起进入正式版本。"""

    __tablename__ = "dataset_source_artifacts"

    id = Column(String, primary_key=True, default=uuid_str)
    import_id = Column(String, ForeignKey("dataset_imports.id"), nullable=False, index=True)
    artifact_name = Column(String, nullable=False)
    sha256 = Column(String(64), nullable=False, index=True)
    size_bytes = Column(BigInteger, nullable=False)
    media_type = Column(String, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class DatasetImportRow(Base):
    """导入产生的 staging 行；稳定 UUID 取代可变 row_no 作为发布选择键。"""

    __tablename__ = "dataset_import_rows"
    __table_args__ = (UniqueConstraint("import_id", "row_no", name="uq_dataset_import_row_no"),)

    id = Column(String, primary_key=True, default=uuid_str)
    import_id = Column(String, ForeignKey("dataset_imports.id"), nullable=False, index=True)
    row_no = Column(Integer, nullable=False)
    question = Column(Text, nullable=False, default="")
    reference = Column(Text, nullable=False, default="")
    context = Column(Text, nullable=True)
    extras = Column(JSONB, nullable=False, default=dict)
    row_status = Column(String, nullable=False, default="staging")
    provenance = Column(JSONB, nullable=False, default=dict)
    warnings = Column(JSONB, nullable=False, default=list)
    content_sha256 = Column(String(64), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)


class DatasetVersion(Base):
    """审核发布后的不可变数据集版本；active_version_id 仅指向该表。"""

    __tablename__ = "dataset_versions"
    __table_args__ = (UniqueConstraint("dataset_id", "version_no", name="uq_dataset_version_no"),)

    id = Column(String, primary_key=True, default=uuid_str)
    dataset_id = Column(String, ForeignKey("datasets.id"), nullable=False, index=True)
    import_id = Column(String, ForeignKey("dataset_imports.id"), nullable=True, index=True)
    version_no = Column(Integer, nullable=False)
    status = Column(String, nullable=False, default="active")
    manifest = Column(JSONB, nullable=False, default=dict)
    content_sha256 = Column(String(64), nullable=False, index=True)
    scorer_version = Column(String, nullable=False)
    published_by = Column(String, ForeignKey("users.id"), nullable=False)
    published_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class DatasetVersionRow(Base):
    """正式版本行快照；评测 Worker 仅可读取此表而非可编辑 staging。"""

    __tablename__ = "dataset_version_rows"
    __table_args__ = (UniqueConstraint("dataset_version_id", "row_no", name="uq_dataset_version_row_no"),)

    id = Column(String, primary_key=True, default=uuid_str)
    dataset_version_id = Column(String, ForeignKey("dataset_versions.id"), nullable=False, index=True)
    source_import_row_id = Column(String, ForeignKey("dataset_import_rows.id"), nullable=True)
    row_no = Column(Integer, nullable=False)
    question = Column(Text, nullable=False)
    reference = Column(Text, nullable=False)
    context = Column(Text, nullable=True)
    extras = Column(JSONB, nullable=False, default=dict)
    provenance = Column(JSONB, nullable=False, default=dict)
    content_sha256 = Column(String(64), nullable=False)


class Task(Base):
    """长任务队列、确认卡快照和 Worker 控制字段。"""

    __tablename__ = "tasks"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('benchmark', 'rag', 'testcase', 'stress')", name="ck_tasks_kind"
        ),
        CheckConstraint(
            "status IN ('queued', 'running', 'awaiting_case_confirm', "
            "'succeeded', 'failed', 'cancelled')",
            name="ck_tasks_status",
        ),
        Index("ix_tasks_queue", "status", "created_at"),
        Index(
            "uq_tasks_active_session",
            "session_id",
            unique=True,
            postgresql_where=text(
                "session_id IS NOT NULL AND status IN "
                "('queued', 'running', 'awaiting_case_confirm')"
            ),
        ),
    )

    id = Column(String, primary_key=True, default=uuid_str)
    session_id = Column(String, ForeignKey("sessions.id"), nullable=True, index=True)
    parent_task_id = Column(String, ForeignKey("tasks.id"), nullable=True, index=True)
    kind = Column(String, nullable=False)
    status = Column(String, nullable=False, default="queued", index=True)
    config = Column(JSONB, nullable=False, default=dict)
    progress = Column(JSONB, nullable=False, default=dict)
    result = Column(JSONB, nullable=False, default=dict)
    report_id = Column(String, nullable=True)
    created_by = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    # 生成任务只要求活跃账号；能力码快照用于未来作业 fail-closed。
    required_capability = Column(
        String(64), nullable=False, default="account:active", server_default="account:active"
    )
    claimed_by_worker_id = Column(String, nullable=True)
    claim_expires_at = Column(DateTime(timezone=True), nullable=True)
    attempt = Column(Integer, nullable=False, default=0)
    cancel_requested_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)
    started_at = Column(DateTime(timezone=True), nullable=True)
    finished_at = Column(DateTime(timezone=True), nullable=True)


class TaskEvent(Base):
    """任务状态、告警和进度摘要组成的追加式时间线。"""

    __tablename__ = "task_events"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    task_id = Column(String, ForeignKey("tasks.id"), nullable=False, index=True)
    event = Column(String, nullable=False)
    level = Column(String, nullable=False, default="info")
    message = Column(Text, nullable=True)
    payload = Column(JSONB, nullable=False, default=dict)
    ts = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class Report(Base):
    """M1 mock 报告及后续各类评测报告的统一入口。"""

    __tablename__ = "reports"

    id = Column(String, primary_key=True, default=uuid_str)
    task_id = Column(String, ForeignKey("tasks.id"), nullable=False, index=True, unique=True)
    kind = Column(String, nullable=False)
    metrics = Column(JSONB, nullable=False, default=dict)
    # 免登分享：token 只写不在列表回显，到期即失效
    share_token = Column(String, nullable=True, index=True)
    share_expire_at = Column(DateTime(timezone=True), nullable=True)
    # 基线冻结标记：同数据集版本 + 主指标对比的基准报告
    is_baseline = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class Setting(Base):
    """非敏感平台配置；写接口按三端角色与具体键校验权限。"""

    __tablename__ = "settings"

    key = Column(String, primary_key=True)
    value = Column(JSONB, nullable=False, default=dict)
    updated_by = Column(String, ForeignKey("users.id"), nullable=True)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)


class Notification(Base):
    """站内通知：任务终态、评审指派/结论等；按用户隔离。"""

    __tablename__ = "notifications"
    __table_args__ = (
        UniqueConstraint("user_id", "dedupe_key", name="uq_notifications_user_dedupe"),
        Index("ix_notifications_user_read_created", "user_id", "read_at", "created_at"),
    )

    id = Column(String, primary_key=True, default=uuid_str)
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    # task_ready/task_failed/review_requested/review_approved/review_changes
    type = Column(String, nullable=False, default="system")
    title = Column(String, nullable=False, default="")
    body = Column(Text, nullable=False, default="")
    link = Column(String, nullable=False, default="")
    # 同一用户同一事件只保留一条；为空时默认按 ID 去重。
    dedupe_key = Column(String, nullable=False, default="")
    read_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class PilotFeedback(Base):
    """外部试点反馈：每个成员只保留一份，复提更新同一行。"""

    __tablename__ = "pilot_feedback"
    __table_args__ = (
        CheckConstraint("overall_rating BETWEEN 1 AND 5", name="ck_pilot_feedback_rating"),
        CheckConstraint("minutes_spent BETWEEN 1 AND 480", name="ck_pilot_feedback_minutes"),
        CheckConstraint(
            "most_valuable IN ('generation','review','traceability','export','setup','other')",
            name="ck_pilot_feedback_valuable",
        ),
    )

    id = Column(String, primary_key=True, default=uuid_str)
    user_id = Column(
        String,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )
    overall_rating = Column(Integer, nullable=False)
    completed_without_help = Column(Boolean, nullable=False, default=False)
    minutes_spent = Column(Integer, nullable=False)
    most_valuable = Column(String, nullable=False, default="other")
    would_recommend = Column(Boolean, nullable=False, default=False)
    pain_point = Column(Text, nullable=False, default="")
    allow_follow_up = Column(Boolean, nullable=False, default=False)
    case_set_id = Column(
        String,
        ForeignKey("case_sets.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)


class AuditLog(Base):
    """安全与配置变更审计；明文凭据禁止写入 detail。"""

    __tablename__ = "audit_logs"
    # 审计页按时间倒序分页、概览按 24h 计数：没有 ts 索引时每次都全表排序。
    __table_args__ = (Index("ix_audit_logs_ts", "ts"),)

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    user_id = Column(String, ForeignKey("users.id"), nullable=True, index=True)
    action = Column(String, nullable=False, index=True)
    target_type = Column(String, nullable=True)
    target_id = Column(String, nullable=True)
    detail = Column(JSONB, nullable=False, default=dict)
    ip = Column(String, nullable=True)
    ts = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class RoleDenialCounter(Base):
    """三端角色 enforce 模式的拒绝计数聚合（R-AUD-03）。

    不逐条写审计，按 UTC 自然日、实际角色、HTTP 方法、路由模板与所需角色
    聚合；不保存查询串、请求体、资源正文或凭据。
    """

    __tablename__ = "role_denial_counters"
    __table_args__ = (
        UniqueConstraint(
            "day",
            "actor_role",
            "method",
            "route_template",
            "required_role",
            name="uq_role_denial_counter_scope",
        ),
        Index("ix_role_denial_counters_day", "day"),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    day = Column(Date, nullable=False)
    actor_role = Column(String(32), nullable=False, default="unknown")
    method = Column(String(16), nullable=False, default="")
    route_template = Column(String(255), nullable=False, default="")
    required_role = Column(String(64), nullable=False, default="")
    count = Column(Integer, nullable=False, default=0)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)


class DispatchWorker(Base):
    """调度面可读的 Worker 心跳和能力快照。"""

    __tablename__ = "dispatch_workers"

    id = Column(String, primary_key=True)
    name = Column(String, nullable=False)
    caps = Column(JSONB, nullable=False, default=list)
    state = Column(String, nullable=False, default="offline", index=True)
    weight = Column(Integer, nullable=False, default=100)
    load_percent = Column(Float, nullable=True)
    current_task_id = Column(String, ForeignKey("tasks.id"), nullable=True)
    last_heartbeat_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)


class DispatchEvent(Base):
    """由 Worker 或调度器追加的分配事件，供前端增量读取。"""

    __tablename__ = "dispatch_events"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    task_id = Column(String, ForeignKey("tasks.id"), nullable=True, index=True)
    worker_id = Column(String, ForeignKey("dispatch_workers.id"), nullable=True, index=True)
    event = Column(String, nullable=False)
    message = Column(Text, nullable=False)
    detail = Column(JSONB, nullable=False, default=dict)
    ts = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class DatasetFolder(Base):
    """数据集目录树节点；删除非空目录由路由层校验拦截。"""

    __tablename__ = "dataset_folders"

    id = Column(String, primary_key=True, default=uuid_str)
    name = Column(String, nullable=False)
    parent_id = Column(String, ForeignKey("dataset_folders.id"), nullable=True, index=True)
    sort_order = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class DatasetRow(Base):
    """数据集行：固定三元组字段 + 扩展列值 extras，按 (dataset_id, row_no) 唯一。"""

    __tablename__ = "dataset_rows"
    __table_args__ = (
        UniqueConstraint("dataset_id", "row_no", name="uq_dataset_rows_dataset_row_no"),
    )

    id = Column(String, primary_key=True, default=uuid_str)
    dataset_id = Column(String, ForeignKey("datasets.id"), nullable=False, index=True)
    row_no = Column(Integer, nullable=False)
    question = Column(Text, nullable=False, default="")
    reference = Column(Text, nullable=False, default="")
    context = Column(Text, nullable=True)
    # 扩展列 key -> 值，键名由 Dataset.column_schema 定义
    extras = Column(JSONB, nullable=False, default=dict)
    # question/reference 任一缺失即视为待补全，评分时不计入分母
    pending_complete = Column(Boolean, nullable=False, default=False)
    # 由用例映射等来源写入时可回溯的用例 ID
    source_case_id = Column(String, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)


class CaseFolder(Base):
    """用例目录树节点；删除非空目录由路由层校验拦截。"""

    __tablename__ = "case_folders"

    id = Column(String, primary_key=True, default=uuid_str)
    name = Column(String, nullable=False)
    parent_id = Column(String, ForeignKey("case_folders.id"), nullable=True, index=True)
    sort_order = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class CaseSet(Base):
    """用例集：AI 生成或手工维护的用例集合，确认后形成版本快照。

    expires_at 由任务域在关联任务进入 awaiting_case_confirm 时写入（+72h），
    用例域不主动维护该字段，仅在详情响应中原样返回。
    """

    __tablename__ = "case_sets"
    __table_args__ = (
        CheckConstraint(
            "status IN ('generated', 'confirmed', 'cancelled')", name="ck_case_sets_status"
        ),
        Index("ix_case_sets_created_status", "created_by", "status"),
        Index("ix_case_sets_status_updated", "status", "updated_at"),
    )

    id = Column(String, primary_key=True, default=uuid_str)
    # 由 testcase 任务派生的用例集回写任务 ID，确认/废弃时联动任务状态
    task_id = Column(String, ForeignKey("tasks.id"), nullable=True, index=True)
    name = Column(String, nullable=False, default="未命名用例集")
    status = Column(String, nullable=False, default="generated", index=True)
    generated_count = Column(Integer, nullable=False, default=0)
    confirmed_count = Column(Integer, nullable=False, default=0)
    # 用例行快照修订号；持有用例集行锁的写入方每次修改后递增。
    revision = Column(Integer, nullable=False, default=0, server_default="0")
    folder_id = Column(String, ForeignKey("case_folders.id"), nullable=True)
    # 自定义扩展列定义数组：[{key, name, type, required?, sort_order}]
    column_schema = Column(JSONB, nullable=False, default=list)
    # 确认页红字检查项数组：[{level, code, message}]，由生成/保存侧计算
    checks = Column(JSONB, nullable=False, default=list)
    # 确认时若来源 P0 未覆盖，记录人工豁免原因；没有缺口时为空。
    p0_waiver_reason = Column(Text, nullable=True)
    # 软删除：只隐藏入口，版本快照、评审记录与历史报告仍可追溯（对照工作区注销口径）。
    deleted_at = Column(DateTime(timezone=True), nullable=True, index=True)
    # 需求基线：用例集生成/绑定后固定，基线改版不回溯影响旧集。
    requirement_baseline_id = Column(
        String,
        ForeignKey("requirement_baselines.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    # 评审状态：独立于 status，避免破坏确认/取消与任务联动。
    review_state = Column(
        String,
        nullable=False,
        default="draft",
        server_default=text("'draft'"),
    )
    # 当前评审负责人；只用于展示与提醒，不构成权限分级。
    review_assignee_id = Column(
        String,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    expires_at = Column(DateTime(timezone=True), nullable=True)
    created_by = Column(String, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)


class CaseItem(Base):
    """用例行：固定策略字段 + extras 扩展列值，按用例 id 在用例集内 upsert。"""

    __tablename__ = "case_items"
    # 用例集详情、保存、导出都按 sort_order 读整集：复合索引让排序走索引顺序。
    __table_args__ = (Index("ix_case_items_set_sort", "case_set_id", "sort_order"),)

    id = Column(String, primary_key=True, default=uuid_str)
    case_set_id = Column(String, ForeignKey("case_sets.id"), nullable=False, index=True)
    strategy = Column(String, nullable=False)
    priority = Column(String, nullable=False)
    module = Column(String, nullable=False, default="")
    # 用例八字段格式扩展：子模块 / 功能点（PRD 用例模板）
    submodule = Column(String, nullable=False, default="")
    feature_point = Column(String, nullable=False, default="")
    name = Column(String, nullable=False)
    precondition = Column(Text, nullable=False, default="")
    steps = Column(Text, nullable=False, default="")
    expected = Column(Text, nullable=False, default="")
    test_type = Column(String, nullable=False, default="")
    # 已映射到数据集/黄金 QA 的用例不再重复映射
    mapped = Column(Boolean, nullable=False, default=False)
    # name/expected 任一缺失即视为待补全，映射入库时进入目标集待补全行
    pending_complete = Column(Boolean, nullable=False, default=False)
    # 扩展列 key -> 值，键名由 CaseSet.column_schema 定义
    extras = Column(JSONB, nullable=False, default=dict)
    sort_order = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)


class RequirementBaseline(Base):
    """需求基线：一次解析结果的可校对版本，确认后作为覆盖率分母。

    基线一旦确认不可原地修改；修订必须新建版本，避免旧用例集的覆盖率
    随需求改版漂移。
    """

    __tablename__ = "requirement_baselines"
    __table_args__ = (
        CheckConstraint(
            "status IN ('draft', 'confirmed')", name="ck_requirement_baselines_status"
        ),
    )

    id = Column(String, primary_key=True, default=uuid_str)
    # 版本链：新版本指向被修订的基线；首版为空。
    parent_id = Column(
        String,
        ForeignKey("requirement_baselines.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    name = Column(String, nullable=False, default="未命名需求基线")
    # text=粘贴文本 / file=上传文件；当前只保存来源文件名，不复制正文。
    source_kind = Column(String, nullable=False, default="text")
    source_name = Column(String, nullable=False, default="")
    status = Column(String, nullable=False, default="draft", index=True)
    # 基线版本：人工修订后递增，用例集记录绑定时的版本。
    revision = Column(Integer, nullable=False, default=1)
    # 人工校对后的条目数；解析时为 0，保存条目后刷新。
    requirement_count = Column(Integer, nullable=False, default=0)
    created_by = Column(String, ForeignKey("users.id"), nullable=True, index=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)


class RequirementItem(Base):
    """需求条目：编号、标题、优先级与模块；只存原文已有信息。"""

    __tablename__ = "requirement_items"
    __table_args__ = (
        UniqueConstraint("baseline_id", "req_no", name="uq_requirement_items_baseline_req_no"),
    )

    id = Column(String, primary_key=True, default=uuid_str)
    baseline_id = Column(
        String,
        ForeignKey("requirement_baselines.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    req_no = Column(String, nullable=False)
    title = Column(String, nullable=False, default="")
    description = Column(Text, nullable=False, default="")
    priority = Column(String, nullable=False, default="")
    module = Column(String, nullable=False, default="")
    # 原文行号/章节，供人工回查；不保存整段需求正文。
    source_ref = Column(String, nullable=False, default="")
    sort_order = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class CaseRequirementLink(Base):
    """用例与需求条目的关联；``source`` 区分自动候选与人工确认。"""

    __tablename__ = "case_requirement_links"
    __table_args__ = (
        UniqueConstraint("case_item_id", "requirement_id", name="uq_case_requirement_links_pair"),
    )

    id = Column(String, primary_key=True, default=uuid_str)
    case_set_id = Column(
        String,
        ForeignKey("case_sets.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    case_item_id = Column(
        String,
        ForeignKey("case_items.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    requirement_id = Column(
        String,
        ForeignKey("requirement_items.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # auto=自动匹配候选 / manual=人工确认
    source = Column(String, nullable=False, default="manual")
    confidence = Column(Float, nullable=False, default=1.0)
    # 人工确认时置真；编辑后变为假，历史 NULL 不代表已核对当前正文。
    verified_current = Column(Boolean, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class CaseReviewRequest(Base):
    """一次人工评审请求；同一用例集同时最多一个 pending。"""

    __tablename__ = "case_review_requests"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'approved', 'changes_requested', 'cancelled')",
            name="ck_case_review_requests_status",
        ),
        Index("ix_case_review_requests_assignee_status", "assignee_id", "status"),
        Index("ix_case_review_requests_created_status", "created_by", "status"),
    )

    id = Column(String, primary_key=True, default=uuid_str)
    case_set_id = Column(
        String,
        ForeignKey("case_sets.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    assignee_id = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    status = Column(String, nullable=False, default="pending", index=True)
    note = Column(Text, nullable=False, default="")
    decision_note = Column(Text, nullable=False, default="")
    due_at = Column(DateTime(timezone=True), nullable=True)
    created_by = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    decided_by = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    decided_at = Column(DateTime(timezone=True), nullable=True)
    # 旧请求无法证明当时的正文修订，保留空值而不从当前集合倒推。
    revision = Column(Integer, nullable=True)
    snapshot = Column(JSONB, nullable=True)
    # 要求修改独立保留，只有新内容通过复核或明确撤回后才标记解决。
    resolved_at = Column(DateTime(timezone=True), nullable=True)
    resolved_by = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    resolution_request_id = Column(String, nullable=True)
    resolution_note = Column(Text, nullable=True)


class CaseReviewComment(Base):
    """评审评论：整体评论不绑用例，行级评论绑定 case_item_id。"""

    __tablename__ = "case_review_comments"

    id = Column(String, primary_key=True, default=uuid_str)
    case_set_id = Column(
        String,
        ForeignKey("case_sets.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    case_item_id = Column(
        String,
        ForeignKey("case_items.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    author_id = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    body = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class CaseReviewRun(Base):
    """AI 评审历史：每次评审一行，不覆盖旧结果。"""

    __tablename__ = "case_review_runs"

    id = Column(String, primary_key=True, default=uuid_str)
    case_set_id = Column(
        String,
        ForeignKey("case_sets.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    score = Column(Integer, nullable=False, default=0)
    verdict = Column(String, nullable=False, default="")
    summary = Column(Text, nullable=False, default="")
    dimensions = Column(JSONB, nullable=False, default=dict)
    issues = Column(JSONB, nullable=False, default=list)
    case_count = Column(Integer, nullable=False, default=0)
    source_truncated = Column(Boolean, nullable=False, default=False)
    profile_id = Column(String, nullable=True)
    created_by = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class CaseAiJob(Base):
    """页面上的用例生成、对比和评审。由 Worker 领取，API 只负责入队和查询。"""

    __tablename__ = "case_ai_jobs"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('generate', 'compare', 'review')",
            name="ck_case_ai_jobs_kind",
        ),
        CheckConstraint(
            "status IN ('queued', 'running', 'succeeded', 'failed')",
            name="ck_case_ai_jobs_status",
        ),
        Index("ix_case_ai_jobs_queue", "status", "created_at"),
    )

    id = Column(String, primary_key=True, default=uuid_str)
    user_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    kind = Column(String, nullable=False)
    # review=case_set:review；generate/compare=account:active。Worker 复核能力码。
    required_capability = Column(
        String(64), nullable=False, default="account:active", server_default="account:active"
    )
    status = Column(String, nullable=False, default="queued")
    payload = Column(JSONB, nullable=False, default=dict)
    result = Column(JSONB, nullable=False, default=dict)
    error_code = Column(String, nullable=True)
    error_message = Column(Text, nullable=True)
    claim_expires_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    started_at = Column(DateTime(timezone=True), nullable=True)
    finished_at = Column(DateTime(timezone=True), nullable=True)


class CaseAdoptionReceipt(Base):
    """单次采纳保存的不可变回执，与草稿在同一事务中提交。"""

    __tablename__ = "case_adoption_receipts"
    __table_args__ = (UniqueConstraint("user_id", "intent_id", name="uq_case_adoption_user_intent"),)

    id = Column(String, primary_key=True, default=uuid_str)
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    intent_id = Column(String(64), nullable=False)
    operation = Column(String(16), nullable=False)
    target_id = Column(String(64), nullable=True)
    payload_sha256 = Column(String(64), nullable=False)
    result_set_id = Column(String(64), nullable=True)
    result = Column(JSONB, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class CaseSetVersion(Base):
    """用例集不可变版本快照；回滚只新建草稿，不修改历史。"""

    __tablename__ = "case_set_versions"
    __table_args__ = (
        UniqueConstraint("case_set_id", "version", name="uq_case_set_versions_set_version"),
    )

    id = Column(String, primary_key=True, default=uuid_str)
    case_set_id = Column(
        String,
        ForeignKey("case_sets.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    version = Column(Integer, nullable=False)
    reason = Column(String, nullable=False, default="")
    case_count = Column(Integer, nullable=False, default=0)
    snapshot = Column(JSONB, nullable=False, default=dict)
    created_by = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class CaseAsset(Base):
    """跨用例集复用的用例资产：确认入库时物化，源用例集删除后仍保留快照。"""

    __tablename__ = "case_assets"
    __table_args__ = (
        UniqueConstraint("source_case_item_id", name="uq_case_assets_source_item"),
        Index("ix_case_assets_module_strategy", "module", "strategy"),
    )

    id = Column(String, primary_key=True, default=uuid_str)
    source_case_set_id = Column(
        String,
        ForeignKey("case_sets.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    source_case_item_id = Column(String, nullable=True)
    name = Column(Text, nullable=False, default="")
    module = Column(String, nullable=False, default="", index=True)
    submodule = Column(String, nullable=False, default="")
    feature_point = Column(String, nullable=False, default="")
    strategy = Column(String, nullable=False, default="", index=True)
    priority = Column(String, nullable=False, default="", index=True)
    precondition = Column(Text, nullable=False, default="")
    steps = Column(Text, nullable=False, default="")
    expected = Column(Text, nullable=False, default="")
    tags = Column(JSONB, nullable=False, default=list)
    source_version = Column(Integer, nullable=False, default=1)
    created_by = Column(String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    revoked_at = Column(DateTime(timezone=True), nullable=True, index=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)


class EvalItem(Base):
    """样本级评测结果：benchmark 任务按「profile × 行」落一行。

    ``score`` 为主指标得分；调用失败样本为 ``None`` 且 ``error`` 非空，
    不计入评分分母。question/reference/context 为任务执行时点的快照，
    数据集行后续被编辑不影响历史报告回放。
    """

    __tablename__ = "eval_items"
    __table_args__ = (
        UniqueConstraint("task_id", "profile_id", "row_no", name="uq_eval_items_task_profile_row"),
        Index("ix_eval_items_task_profile", "task_id", "profile_id"),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    task_id = Column(String, ForeignKey("tasks.id"), nullable=False, index=True)
    # 协议档 ID 以字符串保存：档位删除后历史样本结果仍可回放
    profile_id = Column(String, nullable=False)
    row_no = Column(Integer, nullable=False)
    question = Column(Text, nullable=False, default="")
    reference = Column(Text, nullable=False, default="")
    context = Column(Text, nullable=True)
    output = Column(Text, nullable=False, default="")
    score = Column(Float, nullable=True)
    exact = Column(Float, nullable=True)
    rouge_l = Column(Float, nullable=True)
    latency_ms = Column(Integer, nullable=True)
    # 错误码与摘要（如 "UPSTREAM: 上游返回 401"），绝不包含 API Key
    error = Column(Text, nullable=True)
    # 上游原始响应（超 32KB 截断），供样本页 Raw 报文回放
    raw = Column(JSONB, nullable=True)
    # 归一后的 token 用量 {prompt_tokens, completion_tokens, total_tokens}
    usage = Column(JSONB, nullable=True)
    # LLM 裁判打分（0-100 整数）：仅 use_judge 任务启用；未启用/未判样本为 None
    judge_score = Column(Integer, nullable=True)
    # 裁判评分理由（≤500 字），仅裁判打分成功样本非空
    judge_reason = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class UsageLedger(Base):
    """token 用量与估算费用台账：每「任务 × 协议档」一行。

    用例任务执行器在拿到上游实测 token 后累加。费用按
    ``total_tokens / 1000 × settings.stress.price_per_1k_tokens``（默认 0.002）估算，
    累计超过 ``default_max_usd``（默认 5）时任务记为 ``BUDGET_EXCEEDED``。
    用量中心不读本表，仍只按消息 token 展示，不展示费用。
    """

    __tablename__ = "usage_ledger"
    __table_args__ = (
        UniqueConstraint("task_id", "profile_id", name="uq_usage_ledger_task_profile"),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    task_id = Column(String, ForeignKey("tasks.id"), nullable=False, index=True)
    profile_id = Column(String, nullable=False)
    prompt_tokens = Column(BigInteger, nullable=False, default=0)
    completion_tokens = Column(BigInteger, nullable=False, default=0)
    total_tokens = Column(BigInteger, nullable=False, default=0)
    est_cost_usd = Column(Float, nullable=False, default=0.0)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)


class KnowledgeBase(Base):
    """知识库资产：LightRAG 原生库或挂在协议档下的外部 RAG 服务。"""

    __tablename__ = "knowledge_bases"

    id = Column(String, primary_key=True, default=uuid_str)
    name = Column(String, nullable=False)
    # lightrag（原生 query + 切块） | external_chat（外部 RAG 服务，挂在 profile）
    kind = Column(String, nullable=False, default="lightrag")
    # external_chat 时指向协议档 ID；lightrag 内置评测可不填
    profile_id = Column(String, nullable=True)
    # 核心库标记：整平台至多一个（由路由层维护互斥）
    is_core = Column(Boolean, nullable=False, default=False)
    created_by = Column(String, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)


class KbDocument(Base):
    """知识库文档：保留文本正文用于服务端切块预览与本地检索兜底。"""

    __tablename__ = "kb_documents"
    __table_args__ = (Index("ix_kb_documents_kb_id", "kb_id"),)

    id = Column(String, primary_key=True, default=uuid_str)
    kb_id = Column(String, ForeignKey("knowledge_bases.id"), nullable=False)
    filename = Column(String, nullable=False)
    size = Column(Integer, nullable=False, default=0)
    mime = Column(String, nullable=False, default="")
    # 提取出的纯文本（切块与本地检索的数据源）；二进制文档解码失败时为空
    text = Column(Text, nullable=False, default="")
    status = Column(String, nullable=False, default="indexed")
    # 原始文件在磁盘上的路径（data/kb/{kb_id}/{doc_id}），二进制文档仍落盘
    storage_path = Column(String, nullable=True)
    created_by = Column(String, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class GoldQa(Base):
    """黄金 QA 集元信息：同名覆盖上传时 version 递增。"""

    __tablename__ = "gold_qas"
    __table_args__ = (Index("ix_gold_qas_kb_id", "kb_id"),)

    id = Column(String, primary_key=True, default=uuid_str)
    kb_id = Column(String, ForeignKey("knowledge_bases.id"), nullable=False)
    name = Column(String, nullable=False)
    version = Column(Integer, nullable=False, default=1)
    row_count = Column(Integer, nullable=False, default=0)
    created_by = Column(String, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)


class GoldQaItem(Base):
    """黄金 QA 行：question/reference 快照 + 期望命中文档 ID 列表。"""

    __tablename__ = "gold_qa_items"
    __table_args__ = (
        UniqueConstraint("gold_qa_id", "row_no", name="uq_gold_qa_items_qa_row_no"),
        Index("ix_gold_qa_items_gold_qa_id", "gold_qa_id"),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    gold_qa_id = Column(String, ForeignKey("gold_qas.id"), nullable=False)
    row_no = Column(Integer, nullable=False)
    question = Column(Text, nullable=False, default="")
    reference = Column(Text, nullable=False, default="")
    # 期望命中文档 ID 数组；空数组样本不进 Hit Rate 评估分母
    expected_doc_ids = Column(JSONB, nullable=False, default=list)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class HarnessTurn(Base):
    """Harness 用户 Turn 审计：一个 Turn 一行，供链路回放。

    终态为 FINISHED / CANCELLED / FAILED_STOP；审计只落 PostgreSQL，不进 Redis。
    定时清理任务可后补，本表保留 created_at 供按保留天数过滤。
    """

    __tablename__ = "harness_turns"

    id = Column(String, primary_key=True, default=uuid_str)
    trace_id = Column(String, unique=True, nullable=False, index=True)
    turn_id = Column(String, nullable=False, index=True)
    session_id = Column(String, ForeignKey("sessions.id"), nullable=False, index=True)
    status = Column(String, nullable=False, default="INIT")
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    finished_at = Column(DateTime(timezone=True), nullable=True)


class HarnessSpan(Base):
    """跨层 span：编排 / 执行 / 反馈写入；按 trace_id 索引并随 Turn 过期。"""

    __tablename__ = "harness_spans"
    __table_args__ = (Index("ix_harness_spans_trace_id", "trace_id"),)

    span_id = Column(String, primary_key=True)
    trace_id = Column(String, nullable=False)
    parent_span_id = Column(String, nullable=True)
    component = Column(String, nullable=False, default="")
    started_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    latency_ms = Column(Integer, nullable=True)


class HarnessDiagnostic(Base):
    """受限诊断审计：原始 traceback 仅服务端可见，默认保留 30 天。"""

    __tablename__ = "harness_diagnostics"
    __table_args__ = (Index("ix_harness_diagnostics_trace_id", "trace_id"),)

    diagnostic_id = Column(String, primary_key=True)
    trace_id = Column(String, nullable=False)
    span_id = Column(String, nullable=False)
    traceback = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
