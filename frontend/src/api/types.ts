/**
 * AI 测试与评估平台 — 前端核心类型定义
 * 契约依据：docs/AI测试与评估平台-API.md (V1.5) 与 docs/AI测试与评估平台-PRD.md (V1.6.5)
 */

// 10 大标准业务错误码 + DENIED（bash 只读拒写）+ RATE_LIMITED（登录限流）
export enum ErrorCode {
  UNAUTHORIZED = 'UNAUTHORIZED',
  VALIDATION = 'VALIDATION',
  NOT_FOUND = 'NOT_FOUND',
  BUDGET_EXCEEDED = 'BUDGET_EXCEEDED',
  CONCURRENCY = 'CONCURRENCY',
  WHITELIST = 'WHITELIST',
  NEED_APPROVAL = 'NEED_APPROVAL',
  UPSTREAM = 'UPSTREAM',
  TIMEOUT = 'TIMEOUT',
  INTERNAL = 'INTERNAL',
  DENIED = 'DENIED',
  RATE_LIMITED = 'RATE_LIMITED',
}

// 错误码中文映射表（规范 §7.3）
// 10 大码中性 fallback；场景文案一律优先用后端 payload.message（API.md §1.3）
export const ERROR_MESSAGES: Record<ErrorCode | string, string> = {
  [ErrorCode.UNAUTHORIZED]: '操作未完成，详见提示',
  [ErrorCode.VALIDATION]: '操作未完成，详见提示',
  [ErrorCode.NOT_FOUND]: '操作未完成，详见提示',
  [ErrorCode.BUDGET_EXCEEDED]: '操作未完成，详见提示',
  [ErrorCode.CONCURRENCY]: '操作未完成，详见提示',
  [ErrorCode.WHITELIST]: '操作未完成，详见提示',
  [ErrorCode.NEED_APPROVAL]: '操作未完成，详见提示',
  [ErrorCode.UPSTREAM]: '操作未完成，详见提示',
  [ErrorCode.TIMEOUT]: '操作未完成，详见提示',
  [ErrorCode.INTERNAL]: '操作未完成，详见提示',
  [ErrorCode.DENIED]: '操作未完成，详见提示',
  [ErrorCode.RATE_LIMITED]: '操作过于频繁，请稍后再试',
}

// 用户角色（API V2.104 / 三端角色需求文档）：member=成员(User)、owner=团队负责人、admin=管理员；
// 服务端对未知历史角色统一输出 unknown，前端只读展示且不按 member 处理。
export type Role = 'member' | 'owner' | 'admin' | 'unknown'

export interface AuthUser {
  id: string
  username: string
  display_name?: string | null
  email?: string | null
  role: Role
  disabled: boolean
  must_change_password?: boolean
  last_login_at?: string | null
  last_login_ip?: string | null
  created_at?: string
  /** /api/auth/me 返回；off/audit 保持旧业务交互，enforce 启用角色门控。 */
  role_enforcement_mode?: 'off' | 'audit' | 'enforce'
}

/** 账号页近 24 小时 KPI。shared_reports 在分享域落地前由服务端固定返回 0。 */
export interface UserActivityKpis {
  active_members: number
  total_tasks: number
  new_members: number
  shared_reports: number
  login_count: number
  login_failed: number
  disabled_members: number
  total_members: number
}

/** GET /api/users/activity-summary：登录柱与成员活跃，不含异地登录风险判定。 */
export interface UserActivitySummary {
  range: { from: string; to: string }
  kpis: UserActivityKpis
  login_buckets: { ts: string; count: number }[]
}

/** 审计日志单行。detail 只含服务端写入的结构化摘要，不含密钥。 */
export interface AuditLogEntry {
  id: string
  at: string
  actor_id: string | null
  action: string
  target: { type?: string | null; id?: string | null }
  detail?: Record<string, unknown> | null
}

export interface AuditLogPage {
  items: AuditLogEntry[]
  total: number
}

export interface WsTicketOut {
  ticket: string
  expires_in: number
}

// 协议类型
export type ProtocolType = 'openai_chat' | 'openai_responses' | 'anthropic_messages'

// Agent 思考强度；具体模型不支持某档位时由上游返回统一 UPSTREAM 错误。
export type ReasoningEffort = 'low' | 'medium' | 'high' | 'xhigh' | 'max'

export interface AgentReasoningSettings {
  enabled: boolean
  effort: ReasoningEffort
}

/** 对话输入框的五个思考候选，能力由后端 resolver 验证。 */
export type ProfileEffort = 'off' | 'low' | 'medium' | 'high' | 'max'
/** 模板的控制语义；开关不能伪装成多个推理强度。 */
export type ReasoningMode = 'none' | 'switch' | 'effort' | 'budget' | 'fixed'
// 协议档用途
// benchmark 为 legacy usage 值（种子协议档使用），后端仍接受
export type ProfileUsage = 'target' | 'agent' | 'judge' | 'benchmark'
export type ToolCallMode = 'native' | 'legacy'

export interface Profile {
  provider?: string
  allowed_efforts?: ProfileEffort[]
  reasoning_note?: string
  reasoning_mode?: ReasoningMode | null
  reasoning_template_id?: string | null
  reasoning_template_name?: string | null
  reasoning_probe_status?: 'legacy' | 'unverified' | 'passed' | 'partial' | 'failed'
  tool_probe_status?: 'unverified' | 'passed' | 'failed' | 'skipped'
  id: string
  name: string
  protocol: ProtocolType
  base_url: string
  full_url?: boolean // 完整请求地址，不追加协议后缀。
  model: string
  api_key?: string // 永不回显，仅在提交时可选填写
  embedding_base_url?: string | null
  embedding_model?: string | null
  has_embedding_api_key?: boolean
  reranker_base_url?: string | null
  reranker_model?: string | null
  has_reranker_api_key?: boolean
  has_api_key?: boolean
  anthropic_version?: string
  /** 已配置的自定义请求头名称；值只写不回显。 */
  custom_header_names?: string[]
  usages?: ProfileUsage[]
  context_window?: number // 上下文窗口容量 (Tokens)
  max_output_tokens?: number // Agent 单回合模型输出上限 (max_tokens)
  reasoning_effort?: ProfileEffort
  tool_call_mode?: ToolCallMode
  /** 平台公共模型 / 成员私有模型；个人模型仅属主与管理端可见。 */
  visibility?: 'platform' | 'personal'
  owner_id?: string | null
  owner_username?: string | null
  /** 当前账号是否可编辑/删除该模型。 */
  can_manage?: boolean
  /** 当前账号是否可使用该模型；Admin 查看他人个人模型时为 false。 */
  can_use?: boolean
  /** 当前账号是否可探活/读取模型目录；他人个人模型与非 Admin 平台模型为 false。 */
  can_check?: boolean
  /** 服务器环境变量内置模型；所有账号只读。 */
  is_builtin?: boolean
  created_at: string
  updated_at?: string
}

export interface ProfileCreateIn {
  name?: string // 省略时取 Model ID。
  protocol?: ProtocolType // 省略时默认 OpenAI Chat 兼容协议。
  base_url: string
  full_url?: boolean // 完整请求地址，不追加协议后缀。
  model: string
  api_key: string
  embedding_base_url?: string
  embedding_model?: string
  embedding_api_key?: string
  reranker_base_url?: string
  reranker_model?: string
  reranker_api_key?: string
  anthropic_version?: string
  custom_headers?: Record<string, string>
  usages?: ProfileUsage[]
  context_window?: number
  max_output_tokens?: number
  tool_call_mode?: ToolCallMode
  reasoning_template_id?: string
  /** 管理端可显式选择归属；普通成员只能创建个人模型。 */
  visibility?: 'platform' | 'personal'
}

export interface ProfileUpdateIn {
  name?: string
  protocol?: ProtocolType
  base_url?: string
  full_url?: boolean // 完整请求地址，不追加协议后缀。
  model?: string
  api_key?: string
  embedding_base_url?: string
  embedding_model?: string
  embedding_api_key?: string
  reranker_base_url?: string
  reranker_model?: string
  reranker_api_key?: string
  anthropic_version?: string
  custom_headers?: Record<string, string> | null
  usages?: ProfileUsage[]
  context_window?: number
  max_output_tokens?: number
  tool_call_mode?: ToolCallMode
  reasoning_template_id?: string | null // null 表示主动移除模板并使验证失效。
}

/** 供应商与协议共同限定的受控思考模板摘要。 */
export interface ReasoningTemplate {
  id: string
  name: string
  provider: string
  protocol: ProtocolType | '*'
  mode: 'none' | 'switch' | 'effort' | 'budget' | 'fixed'
  allowed_efforts: ProfileEffort[]
  default_effort: ProfileEffort
  description: string
  version: number
}

/** 探测仅返回安全状态，不含 API Key、模型正文或供应商原始错误。 */
export interface ProfileReasoningProbe {
  status: 'passed' | 'partial' | 'failed'
  template_id: string
  template_version: number
  supported_efforts: ProfileEffort[]
  attempts: Array<{ effort: ProfileEffort; ok: boolean; evidence?: 'reasoning_delta' | 'reasoning_usage' | 'request_completed'; error_code?: string }>
  tested_at: string
  /** 仅一个已通过思考档位的原生工具往返结果，不代表运行时授权。 */
  tool_probe?: { status: 'passed' | 'failed' | 'skipped'; effort?: ProfileEffort; error_code?: string }
}

export interface ProfileProbeOut {
  ok: boolean
  profile: Profile | null
  probe: ProfileReasoningProbe
  message: string
}

export interface ProfileProbeCreateIn extends ProfileCreateIn {
  reasoning_template_id: string
}

/** 验证后更新与创建共享完整字段契约，避免空接口触发 ESLint 错误。 */
export type ProfileProbeUpdateIn = ProfileProbeCreateIn

export interface ProfileCheckOut {
  ok: boolean
  /** 后端脱敏分类与说明；error 仅兼容前端传输异常。 */
  code?: string
  message?: string
  latency_ms?: number
  model?: string
  error?: string
}

// 远程 /models 目录可选的模型请求字段；CursorAPI 用于构造 model[param=value]。
export interface RemoteModelParameter {
  id: string
  values: string[]
}

export interface RemoteModel {
  id: string
  name: string
  owned_by?: string
  parameters?: RemoteModelParameter[]
}

/** models.dev / 能力登记表返回的公共模型元数据；不包含任何用户凭据。 */
export interface RemoteModelMetadata {
  display_name?: string
  kind?: 'chat' | 'image' | 'video' | 'audio' | 'embedding' | 'rerank'
  context_window?: number
  max_output_tokens?: number
  reasoning?: boolean
  reasoning_levels?: string[]
  default_reasoning_level?: string
  input_modalities?: string[]
  output_modalities?: string[]
  supports_tool_call?: boolean
  supports_parallel_tool_calls?: boolean
  cost?: {
    input: number
    output: number
    cache_read?: number
    cache_write?: number
  }
  source?: 'capability_registry' | 'models.dev'
  provider_id?: string
}

export interface RemoteModelMetadataOut {
  items: Record<string, RemoteModelMetadata>
  pricing_available: boolean
  synced_at?: string | null
}

export interface ProfileQuotaBalance {
  currency: string
  total: number
  granted?: number | null
  topped_up?: number | null
}

export interface ProfileQuotaTier {
  name: string
  utilization_percent: number
  resets_at?: string | null
}

export interface ProfileQuotaResult {
  supported: boolean
  ok: boolean
  provider?: string | null
  kind?: 'balance' | 'coding_plan'
  balances?: ProfileQuotaBalance[]
  tiers?: ProfileQuotaTier[]
  is_available?: boolean | null
  code?: string
  message: string
  console_url?: string | null
  queried_at?: string
}

// 任务类型与状态
export type TaskKind = 'benchmark' | 'rag' | 'testcase' | 'stress'

export type TaskStatus =
  | 'queued'
  | 'running'
  | 'awaiting_case_confirm'
  | 'succeeded'
  | 'failed'
  | 'cancelled'

// 压测配置（env 枚举对齐 API.md §1.4 与后端 schemas.py：含 dev）
export interface StressConfig {
  env: 'dev' | 'test' | 'staging' | 'prod'
  qps: number
  duration_s: number
  sla_p99_ms?: number
}

// 运行高级参数
export interface RunConfig {
  sample_size?: number
  concurrency?: number
  timeout_s?: number
  retry?: number
  temperature?: number
  max_tokens?: number
  // 单任务预算上限（美元）：累计 usage 超限即停并返回 BUDGET_EXCEEDED（F-CM-06）
  max_usd?: number
  system_prompt?: string
  k?: number
  use_judge?: boolean
  judge_profile_id?: string
  seed?: number
}

// 任务规格 TaskSpec（ConfirmCard 与 FormDrawer 共享同一模型）
export interface TaskSpec {
  kind: TaskKind
  profile_ids?: string[]
  dataset_id?: string
  kb_id?: string
  gold_qa_id?: string
  rag_mode?: Array<'naive' | 'local' | 'global' | 'hybrid'>
  case_source?: {
    file_id?: string
    text?: string
  }
  /** 用例生成数量与六策略配比，确认卡展示服务端冻结值。 */
  max_count?: number
  strategy_weights?: Record<string, number>
  run?: RunConfig
  with_stress?: boolean
  stress?: StressConfig
  session_id?: string
  parent_task_id?: string
}

// 调度中心（API V1.3 §3.13）
export interface DispatchWorkload {
  queued: number
  running: number
}

export interface DispatchOverview {
  online_workers: number
  total_workers: number
  queue_depth: number
  avg_dispatch_cost_ms: number
  assigned_today: number
  strategy: string
  max_running_tasks: number
  heartbeat_interval_ms: number
  paused?: boolean
  workloads?: {
    testcase: DispatchWorkload & { awaiting_confirmation: number }
    case_ai: DispatchWorkload
    dataset_import: DispatchWorkload
  }
}

export interface DispatchWorker {
  id: string
  name: string
  caps: string[]
  state: 'idle' | 'busy' | 'offline' | 'draining' | 'restarting'
  weight: number
  load_percent?: number | null
  current_task?: string | null
  last_heartbeat_at?: string | null
  heartbeat_alive?: boolean
  governance_state?: 'offline' | 'draining' | 'restarting' | null
  current_task_id?: string | null
}

export interface DispatchEvent {
  id: number
  task_id?: string | null
  worker_id?: string | null
  event: string
  message: string
  ts: string
}

export interface DispatchEventPage {
  items: DispatchEvent[]
  next_after_id: number
}

export interface DispatchConfig {
  strategy: '负载均衡' | '优先级抢占' | '亲和性'
  max_running_tasks: number
  paused?: boolean
}

export interface GoldQaDraft {
  question: string
  reference: string
  expected_doc_ids: string[]
}

export interface RagModelsConfig {
  embedding_base_url: string
  embedding_model: string
  embedding_api_key?: string
  has_embedding_api_key?: boolean
  reranker_base_url: string
  reranker_model: string
  reranker_api_key?: string
  has_reranker_api_key?: boolean
}

// 工具实现位置与摘要接口（API §3.6.1；code_snippet 已移除——原为手写示意代码且与真实 handler 不符）
export interface ToolCodeDetails {
  source_file: string
  handler_function: string
  code_summary: string
}

// 工具执行阶段流接口
export interface ToolPipelineStage {
  step: number
  name: string
  desc: string
}

export interface ToolPipeline {
  stages: ToolPipelineStage[]
}

// MCP 通道健康检查状态接口
export interface McpChannelStatus {
  channel: 'native_toolcall' | 'internal_mcp' | 'external_mcp'
  name: string
  ok: boolean
  /** 由服务端返回的登记标识，不是浏览器可编辑的连接地址。 */
  server_id?: string
  tools_count?: number
  tools?: string[]
  latency_ms?: number
  sandbox_mode?: string
  bwrap_ready?: boolean
  workspace_access?: string
  provider?: string
  task_queue_bridge?: string
  status?: string
  active_external_servers?: number
  isolation_guard?: string
  message: string
}

// 全通道健康自检响应
export interface McpHealthCheckResponse {
  ok: boolean
  timestamp: number
  total_latency_ms: number
  summary: {
    total_tools: number
    native_tools_count: number
    internal_mcp_tools_count: number
    external_mcp_servers_count: number
  }
  channels: {
    native: McpChannelStatus
    internal_mcp: McpChannelStatus
    external_gateway: McpChannelStatus
  }
}

/** 当前 API 进程内的 MCP Host 调用记录；不含原生工具或持久历史。 */
export interface McpToolMetric {
  tool_id: string
  total: number
  success: number
  failure: number
  timeout: number
  avg_latency_ms: number
  last_latency_ms: number
  last_error_code: string | null
}

/** 最近快照中的服务器熔断状态；页面不自行倒计时或推断已恢复。 */
export interface McpCircuitMetric {
  server_id: string
  state: 'closed' | 'open'
  consecutive_failures: number
  failure_threshold: number
  cooldown_s: number
  opened_at: number | null
}

/** 既有 GET /api/mcp/metrics 的脱敏投影，无工具参数、结果或凭据。 */
export interface McpMetricsResponse {
  tools: McpToolMetric[]
  circuits: McpCircuitMetric[]
  summary: {
    total_calls: number
    total_failures: number
    total_timeouts: number
    open_servers: string[]
  }
}

/** 媒体 MCP 的脱敏配置；API Key 仅以 has_api_key 形式返回。 */
export interface MediaMcpConfig {
  enabled: boolean
  compatible_base_url: string
  image_model: string
  video_model: string
  request_timeout_s: number
  has_api_key: boolean
}

/** 媒体 MCP 的可写字段；api_key 留空表示保留服务端已有值。 */
export interface MediaMcpConfigUpdate {
  enabled?: boolean
  compatible_base_url?: string
  api_key?: string
  image_model?: string
  video_model?: string
  request_timeout_s?: number
}

// MCP 内置短工具与原生 ToolCall（API V1.3 §3.6.1，只读契约）
// transport='native'：原生基础工具（read/write/edit/bash 等）由 NativeToolExecutor 直连执行；
// transport='mcp'：内部 MCP 扩展工具（platform.tasks 等）通过 MCPClientManager 调用。
export interface McpTool {
  name: string
  desc: string
  permission: string
  enabled: boolean
  source: 'builtin' | 'standalone'
  // 扩展全量契约字段（来自 /api/mcp/all-tools）
  transport?: 'native' | 'mcp'
  category?: 'native_toolcall' | 'internal_mcp' | 'external_mcp'
  display_name?: string
  risk_level?: 'read' | 'modify' | 'network' | 'code' | 'long'
  server_id?: string
  short_name?: string
  tool_id?: string
  timeout_s?: number
  supports_streaming?: boolean
  requires_confirmation?: boolean
  execution_mode?: 'short' | 'long'
  concurrency_class?: string
  parameters_schema?: Record<string, any>
  output_schema?: Record<string, any>
  permission_policy?: Record<string, any>
  recovery_policy?: Record<string, any>
  code_details?: ToolCodeDetails
  pipeline?: ToolPipeline
}

export interface TaskProgress {
  percent?: number
  done: number
  total: number
  message: string
}

export interface TaskEvent {
  id: number
  task_id: string
  event: string
  level: string
  message: string | null
  payload: any
  ts: string
}

export interface Task {
  id: string
  kind: TaskKind
  status: TaskStatus
  config: TaskSpec
  progress?: TaskProgress
  report_id?: string | null
  case_set_id?: string | null
  result?: { error_code?: string; error_message?: string; metric?: string; profile_count?: number; sample_total?: number; case_set_id?: string | null } | null
  parent_task_id?: string | null
  child_stress_task_id?: string | null
  with_stress?: boolean
  creator?: string
  /** API 契约中的创建者用户 ID；任务写操作须与当前登录用户精确比对。 */
  creator_id?: string
  created_by?: string
  /** 创建者账号名（列表与详情接口回填，前端优先展示该字段）。 */
  creator_name?: string | null
  created_at: string
  updated_at?: string
  events?: TaskEvent[]
  need_approval?: boolean
}

/** 生成记录只聚合执行事实，两条后台队列及各自权限保持独立。 */
export type GenerationRecordKind = 'generate' | 'compare' | 'review'
export interface GenerationRecord {
  id: string
  source: 'task' | 'case_ai'
  kind: GenerationRecordKind
  status: TaskStatus
  created_at: string
  started_at: string | null
  finished_at: string | null
  creator_id: string
  creator_name: string | null
  case_set_id: string | null
  case_set_name: string | null
  case_set_status: string | null
  progress: Partial<TaskProgress> | null
  error: { code: string; message: string } | null
  can_cancel: boolean
  can_retry: boolean
  has_result: boolean
}

/** 只允许从作业详情恢复已声明的来源参数，不接收任意连接配置。 */
export interface CaseAiJobDetail {
  job_id: string
  kind: GenerationRecordKind
  status: 'queued' | 'running' | 'succeeded' | 'failed'
  request: {
    source_text?: string
    source_truncated?: boolean
    strategy_weights?: Record<string, number>
    max_count?: number
    profile_ids?: string[]
    source_sha256?: string
    confirmed_requirements?: CompareRequirement[]
    case_set_id?: string
    revision?: number
  }
  error?: { code: string; message: string }
  result?: {
    items?: TestCase[]
    checks?: TestCaseCheck[]
    source_truncated?: boolean
    generation_scope?: CaseGenerationScope
    dropped?: CaseGenerateResult['dropped']
    runs?: CaseCompareRun[]
    comparison?: CaseCompareResult['comparison']
    snapshot?: CaseCompareSnapshot
    saved_case_set_id?: string
    score?: number
    verdict?: string
    revision?: number
    case_count?: number
    summary?: string
    issues?: Array<{ case?: string; type?: string; detail?: string; fix?: string }>
  }
}

// 数据集
export type DatasetMetric = 'contain' | 'exact' | 'regex' | 'rouge_l' | 'bleu'

export interface DatasetRow {
  row_no: number
  question: string
  reference: string
  context?: string | null
  source_case_id?: string
  is_pending?: boolean
}

// 数据集自定义扩展列定义（契约 column_schema 项）
export interface ColumnSchemaItem {
  key: string
  name: string
  type?: string
  required?: boolean
  sort_order?: number
}

export interface Dataset {
  id: string
  name: string
  version: number
  row_count: number
  pending_complete_count: number
  metric: DatasetMetric
  owner: string
  folder_id?: string | null
  column_schema?: ColumnSchemaItem[]
  active_version_id?: string | null
  created_at: string
  updated_at?: string
  rows?: DatasetRow[]
}

export type CatalogLicenseStatus = 'allowed' | 'review_required' | 'blocked'
export type CatalogEntryStatus = 'draft' | 'active' | 'blocked' | 'deprecated' | 'archived'
export type CatalogReleaseStatus = 'draft' | 'reviewing' | 'approved' | 'rejected' | 'blocked'
export type CatalogImportStatus =
  | 'queued'
  | 'downloading'
  | 'validating'
  | 'parsing'
  | 'review_ready'
  | 'failed'
  | 'rejected'
  | 'published'

export interface DatasetCatalogRelease {
  id: string
  catalog_entry_id: string
  display_version: string
  source_revision: string
  manifest_hash: string
  license?: Record<string, unknown>
  license_status?: CatalogLicenseStatus | null
  allowed_splits: string[]
  parser_id: string
  parser_version: string
  task_family: 'multiple_choice' | 'generation' | 'instruction_following'
  support_status: 'supported' | 'review_required' | 'planned'
  risk_labels: string[]
  estimated_rows?: number | null
  status: CatalogReleaseStatus
  submitter_id: string
  approved_by?: string | null
  created_at?: string | null
  manifest?: Record<string, unknown>
  filter_schema?: Record<string, unknown>
}

export interface DatasetCatalogItem {
  id: string
  name: string
  upstream_owner: string
  official_project_url: string
  allowed_domains: string[]
  purpose: string
  evidence_refs?: string[]
  status: CatalogEntryStatus
  submitter_id: string
  created_at?: string | null
  releases: DatasetCatalogRelease[]
}

export interface DatasetCatalogManagePage {
  items: DatasetCatalogItem[]
  total: number
  view: 'manage'
}

export interface CatalogEntryCreateIn {
  name: string
  upstream_owner: string
  official_project_url: string
  allowed_domains: string[]
  purpose?: string
  evidence_refs?: string[]
}

export interface CatalogReleaseCreateIn {
  display_version: string
  source_revision: string
  manifest: Record<string, unknown>
  license: Record<string, unknown>
  allowed_splits: string[]
  filter_schema: Record<string, unknown>
  parser_id: string
  parser_version: string
  task_family: 'multiple_choice' | 'generation' | 'instruction_following'
  support_status: 'supported' | 'review_required' | 'planned'
  risk_labels: string[]
}

export interface CatalogImportCreateIn {
  catalog_entry_id: string
  release_id: string
  splits: string[]
  filter_schema_version: number
  filters?: Record<string, unknown>
  target_name?: string
  target_dataset_id?: string
  folder_id?: string
}

export interface CatalogImportCreated {
  id: string
  dataset_id: string
  status: CatalogImportStatus
  stage: string
  attempt: number
  manifest_hash: string
  reused: boolean
  created_at?: string | null
}

export interface CatalogImportDetail {
  id: string
  dataset_id: string
  status: CatalogImportStatus
  stage: string
  attempt: number
  max_attempts: number
  manifest_hash: string
  staging_revision?: number | null
  summary: Record<string, unknown>
  error: { code?: string; message?: string } | null
  creator_id: string | null
  reviewer_id: string | null
}

export interface CatalogImportPublishIn {
  import_id: string
  expected_staging_revision: number
  accepted_row_ids: string[]
  note: string
}

export interface CatalogStagingRow {
  id: string
  row_no: number
  question: string
  reference: string
  row_status?: string
}

/** 结构自检的真实错误/提示，不能给 AI 评审伪造 level/code/message。 */
export interface TestCaseStructuralCheck {
  level: 'error' | 'warning'
  code: string
  message: string
  kind?: undefined
}

/** AI 评审证据与结构检查分离，缺修订或条数的历史记录不能批准当前版本。 */
export interface TestCaseAiReviewCheck {
  kind: 'ai_review'
  level?: undefined
  code?: undefined
  message?: undefined
  revision?: number
  /** 评审实际读取的条数，缺失或未覆盖全部当前用例时不能入库。 */
  case_count?: number
  score?: number
  verdict?: 'pass' | 'needs_fix' | 'reject'
  summary?: string
  dimensions?: Record<string, { score: number; note: string }>
  issues?: Array<{ case: string; type: string; detail: string; fix: string }>
  reviewed_at?: string
  source_truncated?: boolean
}

/** checks 是两种已有服务端事实的联合，不新增 REST 字段或合并质量口径。 */
export type TestCaseCheck = TestCaseStructuralCheck | TestCaseAiReviewCheck

/** 用例保存输入：新行省略 ID，固定字段之外允许扩展列。 */
export interface TestCaseInput {
  // 接口将扩展列平铺在行对象中，读取与保存时必须保留这些未知键。
  [key: string]: unknown
  id?: string
  code?: string
  // 六策略使用服务端规范名；保留两种旧别名供历史数据读取兼容。
  strategy: '正向' | '反向' | '边界' | '状态迁移' | '场景' | '等价类' | '状态' | '等价'
  // 用例分类沿用 priority 键：新建 HX/FHX/BJ/BL/YC；ZD 中断仅保留历史兼容。
  priority: 'HX' | 'FHX' | 'BJ' | 'YC' | 'ZD' | 'BL'
  module: string
  submodule?: string
  feature_point?: string
  name: string
  expected: string
  precondition?: string
  steps?: string
  test_type?: string
  mapped?: boolean
  pending?: boolean
  pending_complete?: boolean
  question?: string
  reference?: string
  selected?: boolean
}

/** 服务端持久化用例始终具有真实 ID。 */
export interface TestCase extends TestCaseInput {
  id: string
}

/** PRD 候选生成使用平台 Agent 协议档，页面仅提交来源、策略和数量。 */
export interface CaseGenerateInput {
  source_text: string
  strategy_weights: Record<string, number>
  max_count: number
}

/** 本轮人工确认的需求摘要与独立原文证据；偏移相对实际使用的正文。 */
export interface CompareRequirement {
  id: string
  title: string
  evidence: string
  start: number
  end: number
}

/** 只读来源准备不调用模型、不自动建立需求基线。 */
export interface CaseCompareSourceResult {
  source_text: string
  source_sha256: string
  source_truncated: boolean
  requirements: CompareRequirement[]
  requirements_truncated: boolean
}

/** 旧调用可不提供确认条目；正式工作台先准备并确认同一份来源。 */
export interface CaseCompareInput extends CaseGenerateInput {
  source_doc_id?: string
  profile_ids: [string, string]
  source_sha256?: string
  confirmed_requirements?: CompareRequirement[]
}

/** 比较快照只保留需求和生成条件，不包含端点、凭据或私有探测内容。 */
export interface CaseCompareSnapshot {
  source_text: string
  source_sha256: string
  source_truncated: boolean
  confirmed_requirements: CompareRequirement[]
  strategy_weights: Record<string, number>
  max_count: number
  prompt_version: string
}

/** 对齐是展示建议，不是语义等价或覆盖证明，索引始终指向完整原始候选。 */
export interface CaseCompareAlignment {
  a_index: number | null
  b_index: number | null
  kind: 'exact' | 'possible' | 'a_unmatched' | 'b_unmatched'
  expected_diff: boolean
  reason: string
}

/** 编号或词面命中仅提示候选关联；人工覆盖判断不写入此响应。 */
export interface CaseCompareRequirementLink {
  requirement_id: string
  a_candidates: Array<{ case_index: number; reason: string }>
  b_candidates: Array<{ case_index: number; reason: string }>
}

/** 确定性结构提示带原值，不能冒充模型语义评审或当前入库门禁。 */
export interface CaseCompareFinding {
  side: 'a' | 'b'
  case_index: number
  field: string
  code: string
  message: string
  evidence: string
}

/** 只展示后台实际已知的生成条件，不比较跨协议思考计算量。 */
export interface CaseCompareGenerationConfig {
  prompt_version: string
  temperature: number | null
  reasoning_template_id: string | null
  reasoning_effort: string | null
  batches?: Array<{ title: string; target: number; max_tokens: number; attempts?: number }>
  budget_policy?: string
}

/** 原生成范围快照；词面/编号命中只是关联线索，不能作为质量门禁。 */
export interface CaseGenerationScope {
  batches: Array<{
    id: string
    title: string
    status: 'completed' | 'partial' | 'failed' | 'not_run'
    candidate_count: number
    source_text?: string
  }>
  requirements: Array<{ id: string; title: string; evidence: string; candidate_count: number }>
  requirements_truncated: boolean
}

/** AI 候选生成结果：items 为未落库候选，附带自检、裁剪和生成范围。 */
export interface CaseGenerateResult {
  /** 入队 ID 仅供人工采纳后关联记录，同步兼容响应可省略。 */
  jobId?: string
  items: TestCase[]
  checks: TestCaseCheck[]
  /** 需求超过 20000 字符时被截断，后端只用了前 20000 字符。 */
  sourceTruncated: boolean
  generationScope?: CaseGenerationScope
  dropped: {
    dropped_unknown_strategy: number
    dropped_over_quota: number
    /** 模型未提供名称、返回非对象或业务字段不符合保存契约的条数。 */
    dropped_missing_name?: number
    dropped_non_object?: number
    dropped_invalid_fields?: number
    dropped_duplicate?: number
    /** 标题指纹相同、仅措辞或样例日期不同而被整理掉的条数。 */
    dropped_wording_duplicate?: number
  }
}

/** 需求覆盖自检结果：uncovered 为需求中疑似未被候选覆盖的功能点。 */
/** 同一需求下两个协议档各跑一次的结果。分数只描述这一轮结构，不是长期排名。 */
export interface CaseCompareScore {
  side: 'a' | 'b'
  score: number | null
  grade: string | null
  case_count: number
  dimensions: {
    complete: number
    actionable: number
    strategy: number
    review: number
  }
  issues: string[]
}

/** 单侧的原始候选、错误及实测元数据，不用另一侧成功填补本侧缺失事实。 */
export interface CaseCompareRun {
  profile_id: string
  profile_name: string
  model: string
  ok: boolean
  error: { code: string; message: string } | null
  elapsed_ms: number
  items: TestCase[]
  checks: TestCaseCheck[]
  dropped: CaseGenerateResult['dropped']
  usage: { prompt_tokens: number; completion_tokens: number; total_tokens: number }
  /** 旧记录或供应商没有完整实测用量时不得显示成零消耗。 */
  usage_available?: boolean
  generation_config?: CaseCompareGenerationConfig
  generation_scope?: CaseGenerationScope
}

/** 完整对比沿用旧结构字段，新工作台增量只提供对照和人工检索线索。 */
export interface CaseCompareResult {
  /** 两侧候选归属同一对比作业，不将它当成用例集身份。 */
  jobId?: string
  sourceTruncated: boolean
  runs: CaseCompareRun[]
  snapshot?: CaseCompareSnapshot
  comparison: {
    winner: 'a' | 'b' | 'tie' | null
    summary: string
    scores: CaseCompareScore[]
    shared_points: string[]
    only_a: string[]
    only_b: string[]
    alignment_rows?: CaseCompareAlignment[]
    requirement_links?: CaseCompareRequirementLink[]
    quality_findings?: CaseCompareFinding[]
  }
}

export interface CaseCoverageResult {
  uncovered: Array<{ requirement: string; reason: string }>
  notes: string
  sourceTruncated: boolean
  caseCount: number
}

export interface CaseFolder {
  id: string
  name: string
  parent_id?: string | null
  sort_order: number
  created_at: string
}

export interface DatasetFolder {
  id: string
  name: string
  parent_id?: string | null
  sort_order: number
  created_at: string
}

export interface CaseImportResult {
  ok: boolean
  revision: number
  format: 'platform' | 'standard' | 'simple'
  mode: 'append' | 'replace'
  imported_count: number
  skipped_count: number
  generated_count: number
  checks: TestCaseCheck[]
}

export interface AgentGenerationScope {
  source_truncated: boolean
  batches: Array<{ status: 'completed' | 'partial' | 'failed' | 'not_run'; candidate_count: number }>
}

export interface CaseSetAccess {
  can_edit: boolean
  can_confirm: boolean
  can_cancel: boolean
  can_delete: boolean
}

export interface CaseSet {
  id: string
  task_id?: string | null
  name: string
  status: 'generated' | 'confirmed' | 'cancelled'
  revision: number
  generated_count: number
  confirmed_count: number
  expires_in_h?: number
  expires_at?: string | null
  folder_id?: string | null
  requirement_baseline_id?: string | null
  review_state?: 'draft' | 'reviewing' | 'approved' | 'changes_requested'
  review_assignee_id?: string | null
  /** 创建人（历史无归属行可能为空，仅 Owner/Admin 可写）。 */
  created_by?: string | null
  created_by_name?: string
  /** 服务端计算的能力位；前端不自行以角色+状态拼权限。 */
  access?: CaseSetAccess
  column_schema?: ColumnSchemaItem[]
  checks: TestCaseCheck[]
  cases?: TestCase[]
  agent_generation_scope?: AgentGenerationScope | null
  created_at?: string
}

// ─── 用例评审工作流与版本历史（N-02） ──────────────────────────────

export interface CaseReviewRequestItem {
  id: string
  status: 'pending' | 'approved' | 'changes_requested' | 'cancelled'
  note: string
  decision_note: string
  assignee_id?: string | null
  assignee_name: string
  due_at?: string | null
  created_by?: string | null
  created_by_name: string
  created_at?: string
  decided_by?: string | null
  decided_at?: string | null
  revision: number | null
  resolved_at?: string | null
  resolution_note?: string | null
}

export interface CaseReviewComment {
  id: string
  case_item_id?: string | null
  author_id?: string | null
  author_name: string
  body: string
  created_at?: string
}

export interface CaseReviewRun {
  id: string
  score: number
  verdict: string
  summary: string
  dimensions: Record<string, { score?: number; note?: string }>
  issues: Array<{ type?: string; case?: string; detail?: string; fix?: string }>
  case_count: number
  source_truncated: boolean
  created_at?: string
}

export interface CaseSetVersion {
  id: string
  version: number
  reason: string
  case_count: number
  created_by?: string | null
  created_by_name: string
  created_at?: string
}

export interface CaseReviewWorkspace {
  case_set_id: string
  revision: number
  review_state: 'draft' | 'reviewing' | 'approved' | 'changes_requested'
  confirmation_method?: 'human_review' | 'direct' | 'unknown' | null
  review_assignee_id?: string | null
  review_assignee_name: string
  active_request: CaseReviewRequestItem | null
  latest_request?: CaseReviewRequestItem | null
  outstanding_requests: CaseReviewRequestItem[]
  comments: CaseReviewComment[]
  ai_runs: CaseReviewRun[]
  versions: CaseSetVersion[]
}

// 比较评审时看到的正文与当前正文；历史快照缺失时明细不可用。
export type CaseReviewRequestDiff =
  | { available: false; base_revision: null; current_revision: number }
  | ({ available: true; base_revision: number; current_revision: number;
       column_schema_before: unknown[]; column_schema_after: unknown[] }
     & Omit<CaseVersionDiff, 'base_version' | 'target_version'>)

export interface CaseVersionDiff {
  base_version: number
  target_version: number
  base_count: number
  target_count: number
  added_count: number
  removed_count: number
  changed_count: number
  added: Array<{ id: string; name: string }>
  removed: Array<{ id: string; name: string }>
  changed: Array<{
    id: string
    name: string
    fields: Array<{ field: string; label: string; before: unknown; after: unknown }>
  }>
  truncated: boolean
}

export interface CaseVersionRestore {
  case_set_id: string
  name: string
  source_version: number
}

// ─── 需求基线与用例覆盖（N-01） ───────────────────────────────────────

export interface RequirementBaseline {
  id: string
  parent_id?: string | null
  name: string
  source_kind: 'text' | 'file'
  source_name: string
  status: 'draft' | 'confirmed'
  revision: number
  requirement_count: number
  created_by?: string | null
  created_at?: string
  updated_at?: string
}

export interface RequirementItem {
  id: string
  req_no: string
  title: string
  description: string
  priority: string
  module: string
  source_ref: string
  sort_order: number
}

export interface RequirementBaselineDetail extends RequirementBaseline {
  requirements: RequirementItem[]
}

export interface RequirementChangeField {
  field: string
  label: string
  before: string
  after: string
}

export interface RequirementChangeItem {
  id: string
  req_no: string
  title: string
  priority: string
  module: string
  fields: RequirementChangeField[]
}

export interface RequirementDiff {
  base_id: string
  target_id: string
  base_name: string
  target_name: string
  added_count: number
  removed_count: number
  changed_count: number
  added: RequirementChangeItem[]
  removed: RequirementChangeItem[]
  changed: RequirementChangeItem[]
  truncated: boolean
}

export interface RequirementImpactCase {
  case_set_id: string
  set_name: string
  set_status: string
  case_item_id: string
  case_name: string
  module: string
  submodule: string
  feature_point: string
  priority: string
  req_no: string
  req_title: string
  change_type: 'changed' | 'removed'
}

export interface RequirementImpactSet {
  case_set_id: string
  name: string
  status: string
  affected_cases: number
  revision: number
  review_state: string
  expires_at: string | null
  active_review_request_id: string | null
  can_request_review: boolean
}

export interface RequirementImpact {
  base_id: string
  target_id: string
  diff: RequirementDiff
  affected_set_count: number
  affected_case_count: number
  sets: RequirementImpactSet[]
  cases: RequirementImpactCase[]
  truncated: boolean
}

export interface CoverageRequirement {
  id: string
  req_no: string
  title: string
  priority: string
  module: string
  covered: boolean
  case_count: number
  case_ids: string[]
  case_names: string[]
  stale_case_ids?: string[]
  stale_case_names?: string[]
}

export interface CoverageModule {
  module: string
  total: number
  covered: number
  coverage_percent: number
}

export interface CaseCoverage {
  baseline_id: string
  baseline_name: string
  baseline_version: number
  case_revision?: number
  total: number
  covered: number
  coverage_percent: number
  p0_total: number
  p0_covered: number
  p0_percent: number
  requirements: CoverageRequirement[]
  uncovered: CoverageRequirement[]
  modules: CoverageModule[]
  linked_case_count: number
  unlinked_case_count: number
}

export interface RequirementAutoLink {
  case_item_id: string
  requirement_id: string
  confidence: number
  reason: string
  req_no?: string
  req_title?: string
  case_name?: string
}

export interface RequirementAutoLinkResult {
  links: RequirementAutoLink[]
  matched_case_count: number
}

// ─── Token 用量中心（N-10） ────────────────────────────────────────

export interface UsageSeries {
  day: string
  calls: number
  prompt_tokens: number
  completion_tokens: number
  total_tokens: number
}

export interface UsageModel {
  profile_id: string
  model_name: string
  calls: number
  sessions: number
  prompt_tokens: number
  completion_tokens: number
  total_tokens: number
  estimated_cost_usd?: number | null
}

export interface UsageUser {
  user_id: string
  username: string
  calls: number
  total_tokens: number
}

export interface UsageRecent {
  created_at?: string | null
  session_id: string
  session_title: string
  model_name: string
  prompt_tokens: number
  completion_tokens: number
  total_tokens: number
}

export type UsageScope = 'self' | 'team' | 'all' | 'none'

/** 外部试点最有价值环节；与后端枚举及数据库约束一致。 */
export type PilotValue = 'generation' | 'review' | 'traceability' | 'export' | 'setup' | 'other'

/** 当前成员的一份试点反馈；复提更新同一记录。 */
export interface PilotFeedback {
  id: string
  user_id: string
  username: string
  overall_rating: number
  completed_without_help: boolean
  minutes_spent: number
  most_valuable: PilotValue
  would_recommend: boolean
  pain_point: string
  allow_follow_up: boolean
  case_set_id: string | null
  created_at: string
  updated_at: string
}

/** 试点反馈提交字段，不包含服务端回填的身份与时间。 */
export interface PilotFeedbackInput {
  overall_rating: number
  completed_without_help: boolean
  minutes_spent: number
  most_valuable: PilotValue
  would_recommend: boolean
  pain_point: string
  allow_follow_up: boolean
  case_set_id: string | null
}

/** 管理员聚合中的单桶；空值不做比率补零。 */
export interface PilotValueCount {
  value: PilotValue
  count: number
}

export interface PilotFeedbackSummary {
  total: number
  average_rating: number | null
  independent_completion_rate: number | null
  recommend_rate: number | null
  average_minutes: number | null
  by_valuable: PilotValueCount[]
  recent: PilotFeedback[]
}

export interface UsageSummary {
  days: number
  /** 服务端裁剪后的用量范围：self 本人 / team 团队 / all 全部 / none 未知角色。 */
  scope?: UsageScope
  generated_at?: string | null
  calls: number
  sessions: number
  users: number
  prompt_tokens: number
  completion_tokens: number
  total_tokens: number
  estimated_cost_usd?: number | null
  priced_tokens?: number
  unpriced_tokens?: number
  pricing_source?: string | null
  pricing_synced_at?: string | null
  /** 时间窗内匹配消息超过聚合上限时只统计最近 N 条，页面需提示 */
  truncated?: boolean
  scanned_messages?: number
  sample_limit?: number
  series: UsageSeries[]
  by_model: UsageModel[]
  by_user: UsageUser[]
  recent: UsageRecent[]
}

// ─── 团队负责人工作台（/api/owner/*） ─────────────────────────────
export interface OwnerCasegenWindow {
  generated: number
  confirmed: number
  /** 入库/生成比（confirmed / generated），允许超过 100%，不是候选逐条采纳率。 */
  confirmed_ratio: number
  truncated: boolean
}

export interface OwnerUsageWindow {
  calls: number
  prompt_tokens: number
  completion_tokens: number
  total_tokens: number
  truncated: boolean
}

export interface OwnerOverview {
  generated_at: string
  pending_case_sets: number
  expired_case_sets: number
  pending_reviews: number
  unassigned_reviews: number
  outstanding_reviews: number
  casegen: { '7d': OwnerCasegenWindow; '30d': OwnerCasegenWindow }
  usage: { '7d': OwnerUsageWindow; '30d': OwnerUsageWindow }
  members: { active: number; disabled: number; total: number }
  truncated: boolean
}

export interface OwnerGateReason {
  code: string
  message: string
}

export interface OwnerPendingCaseSet {
  id: string
  name: string
  created_by?: string | null
  created_by_name: string
  updated_at?: string | null
  case_count: number
  revision: number
  status: string
  expires_at?: string | null
  expired: boolean
  task_id?: string | null
  ai_review: {
    state: 'valid' | 'stale' | 'missing' | 'in_progress'
    score: number | null
    revision: number | null
    scored_at: string | null
  }
  human_review_state: string
  outstanding_requests: number
  pending_review_requests: number
  gate: { blocked: boolean; reasons: OwnerGateReason[] }
}

export interface OwnerPendingPage {
  items: OwnerPendingCaseSet[]
  total: number
  offset: number
  limit: number
  truncated: boolean
  generated_at?: string | null
}

export interface OwnerReviewRequestItem {
  id: string
  case_set_id: string
  case_set_name: string
  created_by?: string | null
  created_by_name: string
  assignee_id?: string | null
  assignee_name?: string | null
  status: string
  revision?: number | null
  due_at?: string | null
  created_at?: string | null
  decided_by?: string | null
  decided_by_name?: string | null
  decided_at?: string | null
  resolved_at?: string | null
}

export interface OwnerReviewRequestPage {
  items: OwnerReviewRequestItem[]
  total: number
  offset: number
  limit: number
  truncated: boolean
}

export interface RoleDenialRouteSummary {
  method: string
  route_template: string
  actor_role: string
  required_role: string
  count: number
}

export interface RoleDenialCounter {
  day: string
  actor_role: string
  method: string
  route_template: string
  required_role: string
  count: number
  updated_at: string
}

export interface RoleEnforcementReport {
  mode: 'off' | 'audit' | 'enforce'
  generated_at: string
  audit: {
    action: string
    total: number
    truncated: boolean
    scanned: number
    by_route: RoleDenialRouteSummary[]
    recent: Array<Record<string, unknown> & { at?: string }>
  }
  enforce: {
    total: number
    truncated: boolean
    counters: RoleDenialCounter[]
  }
}

// ─── 历史轨迹（N-09） ─────────────────────────────────────────────

export interface TraceTurn {
  turn: number
  started_at?: number | null
  finished_at?: number | null
  status: string
  event_count: number
  tool_calls: number
  model_attempts: number
  prompt_tokens: number
  completion_tokens: number
  total_tokens: number
}

export interface TraceEvent {
  seq: number
  type: string
  ts?: number | null
  turn?: number | null
  name: string
  status: string
  duration_ms?: number | null
  error_code: string
  prompt_tokens: number
  completion_tokens: number
}

export interface TraceTurnDetail {
  turn: number
  summary: TraceTurn
  events: TraceEvent[]
}

// ─── 站内通知（N-08） ─────────────────────────────────────────────

export interface NotificationItem {
  id: string
  type: string
  title: string
  body: string
  link: string
  read_at?: string | null
  created_at?: string | null
}

export interface NotificationList {
  items: NotificationItem[]
  total: number
  unread: number
  offset: number
  limit: number
}

// ─── 用例资产库（N-05） ───────────────────────────────────────────

export interface CaseAsset {
  id: string
  source_case_set_id?: string | null
  source_set_name: string
  source_case_item_id?: string | null
  name: string
  module: string
  submodule: string
  feature_point: string
  strategy: string
  priority: string
  precondition: string
  steps: string
  expected: string
  tags: string[]
  source_version: number
  created_at?: string | null
  updated_at?: string | null
}

export interface CaseAssetList {
  items: CaseAsset[]
  total: number
  offset: number
  limit: number
}

export interface CaseAssetSimilarItem {
  id: string
  name: string
  score: number
  module: string
  priority: string
  source_case_set_id?: string | null
  source_set_name: string
}

export interface CaseAssetStats {
  total: number
  source_sets: number
  modules: Array<{ module: string; count: number }>
  tags: Array<{ tag: string; count: number }>
}

export interface CaseAssetBackfill {
  scanned_sets: number
  created_assets: number
}

// ─── 用例生成质量看板（N-03） ─────────────────────────────────────

export interface CasegenRun {
  task_id: string
  case_set_id?: string | null
  name: string
  status: string
  model_name: string
  profile_id: string
  profile_name: string
  target_count: number
  generated_count: number
  confirmed_count: number
  adoption_rate: number
  ai_score?: number | null
  ai_verdict: string
  review_state: string
  error_code: string
  created_at?: string | null
  started_at?: string | null
  finished_at?: string | null
  duration_ms?: number | null
}

export interface CasegenSeries {
  day: string
  runs: number
  generated: number
  confirmed: number
  adoption_rate: number
}

export interface CasegenModel {
  profile_id: string
  model_name: string
  runs: number
  generated: number
  confirmed: number
  adoption_rate: number
  avg_ai_score?: number | null
}

export interface CasegenStatus {
  status: string
  count: number
}

export interface CasegenModule {
  module: string
  case_count: number
}

export interface CasegenMetrics {
  days: number
  generated_at?: string | null
  /** 时间窗内运行数超过聚合上限时，指标只覆盖最近 sample_limit 次运行 */
  truncated?: boolean
  matched_runs?: number
  sample_limit?: number
  total_runs: number
  succeeded_runs: number
  failed_runs: number
  cancelled_runs: number
  awaiting_runs: number
  success_rate: number
  total_generated: number
  total_confirmed: number
  adoption_rate: number
  ai_scored_runs: number
  avg_ai_score?: number | null
  review_approved: number
  series: CasegenSeries[]
  by_model: CasegenModel[]
  by_status: CasegenStatus[]
  modules: CasegenModule[]
  recent: CasegenRun[]
}

// ─── 全局搜索（N-07 MVP） ────────────────────────────────────────────

export interface GlobalSearchItem {
  id: string
  type: string
  title: string
  subtitle: string
  status: string
  url: string
  updated_at?: string | null
}

export interface GlobalSearchGroup {
  type: string
  label: string
  items: GlobalSearchItem[]
}

export interface GlobalSearchResult {
  query: string
  groups: GlobalSearchGroup[]
}

// 知识库与黄金 QA
export interface KnowledgeBase {
  id: string
  name: string
  kind: 'lightrag' | 'external_chat'
  doc_count: number | null
  is_core: boolean
  owner: string
  profile_id?: string | null
  created_at?: string | null
  capabilities?: {
    projection: boolean
    rerank_compare: boolean
  }
}

export interface KbDocument {
  doc_id: string
  filename: string
  // 未知历史状态原样展示，不误归为索引中。
  status: string
  size: string
  created_at?: string | null
  failure_reason?: string | null
}

export type KbDoc = KbDocument

export interface GoldQA {
  id: string
  kb_id: string
  name: string
  version: number
  row_count: number
  owner: string
  created_at: string
}

export interface KbChunk {
  chunk_id: string
  doc_id: string
  text: string
  tokens: number
  similarity?: number
}

/** 实际检索片段；来源文档与引擎切块编号分别保留。 */
export interface KbQueryItem {
  chunk_id: string
  doc_id: string | null
  doc_name: string
  similarity: number | null
  text: string
  hit: boolean
}

/** 单次查询的参考依据；含糊匹配不等于语义或质量结论。 */
export interface KbQueryEvaluation {
  match: 'none' | 'exact' | 'contains' | 'ambiguous'
  gold_qa_id: string | null
  gold_qa_name: string | null
  gold_qa_version: number | null
  question: string | null
  expected_doc_ids: string[]
  reference: string | null
}

/** 新字段可缺省兼容旧服务器，但缺来源/依据时不推断引擎或评分。 */
export interface KbQueryResult {
  query: string
  mode: string
  items: KbQueryItem[]
  answer: string | null
  engine: 'lightrag' | 'local' | 'external_chat' | null
  degraded: boolean | null
  evaluation: KbQueryEvaluation | null
  metrics: { hit_rate: number | null; mrr: number | null; recall: number | null; contain: number | null }
}

// 知识图谱（只读）：节点/关系来自 LightRAG 索引阶段的实体抽取。
export interface KbGraphNode {
  id: string
  entity_type: string
  description: string
  degree: number
  doc_ids: string[]
}

export interface KbGraphEdge {
  source: string
  target: string
  description: string
  weight: number
}

export interface KbGraph {
  kb_id: string
  nodes: KbGraphNode[]
  edges: KbGraphEdge[]
  truncated: boolean
  engine: string
}

// 评测报告
export interface BenchmarkScore {
  // Worker 实际输出字段（benchmark _finish）
  profile_id?: string
  profile_name?: string
  model?: string
  metric?: string
  score?: number
  exact?: number
  rouge_l?: number
  judge?: number
  fail_rate?: number
  latency_ms_avg?: number
  sample_total?: number
  sample_failed?: number
  usage?: { prompt_tokens: number; completion_tokens: number; total_tokens: number }
  est_cost_usd?: number
  // 兼容旧 spec（seed / Report.vue 旧模板）
  profile: string
  contain?: number
  regex?: number
  bleu?: number
  latency: string | number
  judge_breakdown?: {
    accuracy?: number
    completeness?: number
    logic?: number
  }
}

export interface ReportJudgeInfo {
  profile_id?: string | null
  profile_name?: string | null
  model?: string | null
  usage?: { prompt_tokens: number; completion_tokens: number; total_tokens: number }
  est_cost_usd?: number
  judged_count?: number
  failed_count?: number
}

// 模型对比页：逐题样本
export interface ComparePrediction {
  profile_id: string
  profile_name: string | null
  model: string | null
  output: string
  score: number | null
  exact: number | null
  rouge_l: number | null
  judge_score: number | null
  judge_reason?: string | null
  latency_ms: number | null
  usage?: { prompt_tokens: number; completion_tokens: number; total_tokens: number } | null
  error?: string | null
  raw?: any
}

export interface CompareSampleRow {
  row_no: number
  question: string
  reference: string
  context?: string | null
  diff: boolean
  predictions: ComparePrediction[]
}

export interface FailedSample {
  row: number
  question: string
  error: string
  raw: string
}

export interface RagScores {
  naive?: { hit: number; mrr: number; recall: number; contain: number }
  local?: { hit: number; mrr: number; recall: number; contain: number }
  global?: { hit: number; mrr: number; recall: number; contain: number }
  hybrid?: { hit: number; mrr: number; recall: number; contain: number }
}

export interface StressSeriesPoint {
  ts: string
  qps: number
  rt_ms: number
  error_rate: number
}

/** 压测时序接口响应：报告内嵌 series 或独立 stress-series 接口均可返回 points/series。 */
export interface StressSeriesResponse {
  task_id?: string
  points?: StressSeriesPoint[]
  series?: StressSeriesPoint[]
}

/** 历史报告列表只包含导航所需字段，详情由报告 ID 单独读取。 */
export interface ReportListItem {
  id: string
  title: string
  kind: TaskKind
  task_id: string
  child_stress_report_id?: string | null
  created_at: string | null
}

export interface Report {
  id: string
  task_id: string
  kind: TaskKind
  title: string
  created_at: string
  snapshot?: any
  child_stress_task_id?: string
  child_stress_report_id?: string
  // 「先评后压」链路回溯：压测报告派生来源的父质量评测任务与报告
  parent_task_id?: string
  parent_report_id?: string
  baseline?: {
    task_id: string
    delta: number
    name?: string
  }
  judge_info?: {
    profile_name: string
    criteria: string
    reasoning_summary: string
  }
  sample_items?: any[]
  // Benchmark 报告
  scores?: BenchmarkScore[]
  failed_items?: FailedSample[]
  metric?: string
  denominator_note?: string
  judge?: ReportJudgeInfo | null
  // 报告内嵌数据集元信息与样本总量（worker 写入 metrics 并平铺到报告响应）
  dataset_id?: string
  dataset_name?: string
  dataset_version?: number
  sample_total?: number
  // RAG 报告
  k?: number
  modes?: Array<'naive' | 'local' | 'global' | 'hybrid'>
  rag_scores?: RagScores
  degraded?: boolean | {
    mode: string
    pp: number
  }
  hit_note?: string
  // 压测报告
  env?: string
  qps_peak?: number
  p99?: string | number
  error_rate?: string | number
  ttft?: string | number
  tpot?: string | number
  tokens_per_s?: string | number
  est_cost?: string | number
  sla_p99_ms?: number
  sla_met?: boolean
  knee?: string
  series?: StressSeriesPoint[]
}

// 管理员设置
export interface AdminSettings {
  agent_profile_id: string
  agent_reasoning: AgentReasoningSettings
  // 三档权限等级全局默认（tier1/tier2/tier3）
  permission_tier_default?: 'tier1' | 'tier2' | 'tier3'
  max_running_tasks: number
  max_inflight_model_calls: number
  default_max_usd: number
  stress: {
    host_whitelist: string[]
    max_qps: number
    max_duration_s: number
    price_per_1k_tokens: number
  }
  notify: {
    wecom: boolean
    email: boolean
    webhook: boolean
  }
  prod_approvers: string[]
  // 后端兼容字段：仅旧 /ws/agent 心跳读取 ws_ping_s，ws_timeout_s/strict_session_slot
  // 无消费方；运行时治理页不读写这些字段，保留可选类型兼容旧响应与缓存旧前端。
  runtime?: {
    ws_ping_s: number
    ws_timeout_s: number
    strict_session_slot: boolean
  }
}

/** Agent 技能文件的轻量目录；不携带工作流正文。 */
export interface AgentSkillMetadata {
  id: string
  name: string
  kind: 'benchmark' | 'rag' | 'testcase' | 'stress' | 'review' | 'test_plan' | 'case_convert' | 'case_compliance'
  version: string
  enabled: boolean
  summary: string
}

/** 管理端预览或编辑的单个 SKILL.md 文件。 */
export interface AgentSkillDocument {
  id: string
  content: string
  revision: string
  metadata: AgentSkillMetadata
}

/** Agent 技能页的专家提示词目录；列表不返回提示词正文或工具视野。 */
export interface AgentExpertPromptMetadata {
  id: string
  name: string
  description: string
  badge: string
  prompt_available: boolean
  overridden: boolean
}

/** 管理端预览或编辑的单个专家有效提示词。 */
export interface AgentExpertPromptDocument {
  expert_id: string
  name: string
  content: string
  builtin_content: string
  revision: string
  overridden: boolean
}

/** Agent 协议档的只读核心提示词与可写补充层。 */
export interface AgentPromptConfig {
  profile_id: string
  base_prompt: string
  overlay: string
}

// 智能体会话：默认 private，owner 可切换为当前内部团队共享。
export type SessionVisibility = 'private' | 'team'

export interface SessionAuthor {
  id: string
  username: string
  display_name?: string | null
}

export interface AttachmentReference {
  file_id: string
  filename?: string
  size?: number
  content_type?: string | null
  content_url?: string
}

export interface AgentSession {
  /** 创建时固化，打开历史时必须据此选择 transport。 */
  engine_version?: 'legacy' | 'agent_loop_v2'
  id: string
  title: string
  owner_id: string
  visibility: SessionVisibility
  created_at: string
  updated_at?: string
  status?: TaskStatus
  can_manage: boolean
  can_delete: boolean
  /** F3/G5：绑定工作区（创建时固化；未绑定为 null） */
  workspace_id?: string | null
  workspace_name?: string | null
  scope_path?: string | null
  /** 三档权限等级（会话覆盖；null=继承全局默认） */
  permission_tier?: 'tier1' | 'tier2' | 'tier3' | null
  active_task?: { id: string; kind: TaskKind; status: TaskStatus } | null
}

/** turn 级观测指标（messages.turn_stats / assistant_message 事件）：模型轮数、工具成败计数与 token 用量。 */
export interface TurnStats {
  model_calls?: number | null
  tool_calls?: number | null
  tool_failures?: number | null
  prompt_tokens?: number | null
  completion_tokens?: number | null
  total_tokens?: number | null
}

export interface SessionMessage {
  id: string
  role: 'user' | 'assistant' | 'system'
  content: string
  attachments: Array<string | AttachmentReference>
  author_id?: string | null
  author?: SessionAuthor | null
  client_message_id?: string | null
  // assistant 交付句的回复生成耗时（毫秒），仅 assistant 非空，气泡展示「耗时 x 秒」。
  latency_ms?: number | null
  // turn 级观测指标（仅 assistant）：模型轮数/token/工具成败，供气泡元信息展示。
  turn_stats?: TurnStats | null
  model_name?: string | null
  profile_id?: string | null
  profile_name?: string | null
  provider?: string | null
  created_at: string
}

export interface SessionHistory {
  messages: SessionMessage[]
  events: Array<Omit<WsServerEvent, 'session_id'>>
  pending_confirm?: Record<string, unknown> | null
  pending_confirm_author_id?: string | null
  pending_confirm_author?: SessionAuthor | null
  compact_summary?: string | null
  context_meter?: {
    messages: number
    skills: number
    summary: number
    headroom: number
    window: number
    total_tokens?: number
    max_tokens?: number
    messages_tokens?: number
    skills_tokens?: number
    free_tokens?: number
    used_percent?: number
    messages_percent?: number
    skills_percent?: number
    free_percent?: number
    mcp_tools_count?: number
    mcp_tools_max?: number
    memory_files_count?: number
    memory_files_max?: number
    compacted?: boolean
  }
}

/** PlanArtifact（API.md §4.3 `plan` / M7 晚波），用户可查看无需 ack */
export interface PlanArtifact {
  intent: string
  skill_id?: string | null
  slots: Record<string, unknown>
  tools_needed: string[]
  delivery: string
  budget: Record<string, number>
  allows_replan: boolean
  notes?: string
}

/** 结构化任务状态机（TaskSessionState 契约） */
export interface TaskSessionState {
  protocol?: string
  version?: string
  goal: string
  phase: 'exploring' | 'verifying' | 'converging' | 'completed' | 'blocked'
  completed_steps: string[]
  current_step: string
  next_actions: string[]
  failed_steps: Array<{ step: string; reason: string; repair_hint?: string }>
  current_hypothesis?: string
  confirmed_facts: string[]
  evidence: string[]
  rejected_hypotheses: Array<{ hypothesis: string; reason: string; evidence_ref?: string }>
  missing_info: string[]
  can_deliver: boolean
  blocked_reason?: string
  notes?: string
}

// WS 事件公共头（API.md §4.2）：payload 嵌套，task_id 入队后才有
// H3 起 Agent 引擎恢复 tool_call / tool_result（ToolCard 只渲染脱敏摘要）；
// V1.68（H2 批次 2）恢复确认卡 confirm / confirm_ack；历史旧事件一律不重放。 (feat(agent): H2 批次 2 确认卡链路——W5 发卡与 ack 重放经 W6 唯一入队)
export interface WsServerEvent {
  event:
    | 'user_message'
    | 'message'
    | 'assistant_delta'
    | 'assistant_message'
    | 'response.completed'
    | 'done'
    | 'thought'
    | 'tool_call'
    | 'tool_result'
    | 'progress'
    | 'report'
    | 'task_cancelled'
    | 'confirm'
    | 'confirm_ack'
    | 'tool_approval'
    | 'tool_approval_ack'
    | 'approval_terminal'
    | 'clarify'
    | 'clarify_ack'
    | 'error'
    | 'session_title'
    | 'pong'
  session_id: string
  task_id: string | null
  event_id: number
  ts: string
  payload: any
}

// response.completed payload（API.md §4.3 V1.67）：混合引擎开启时的引擎审计。
// engine 即分流结论；H2/H3 起 workflow（W0–W7 DAG）/ agent（TAOR）均已真实执行，
// 主开关关闭时三个可选字段不出现，旧客户端忽略即可。
export interface ResponseCompletedPayload {
  finish_reason: 'stop' | 'cancelled' | 'error'
  role: string
  engine?: 'direct' | 'chat' | 'workflow' | 'agent'
  agent_id?: string
  router_confidence?: number
  router_reason?: string
}

// tool_call payload（H3 Agent TAOR）：orchestrator 发起 Act 时产出；
// arguments 已脱敏（值截断/路径取末段/对象折叠），ToolCard 只展示摘要。
export interface ToolCallPayload {
  call_id: string
  name: string
  arguments?: Record<string, unknown>
}

// tool_result payload（toolnode 十层链产出）：仅受控投影
// （data 为 display_data 摘要；失败时 error 为脱敏原因），不含观察全文。
export interface ToolResultPayload {
  call_id: string
  name: string
  ok: boolean
  latency_ms?: number
  truncated?: boolean
  redacted?: boolean
  data?: Record<string, unknown>
  error?: string
  source?: string
}

// —— 用户域工作区（F1/G1）——
// 管理端工作区视图已下线（V1.80）；WorkspaceFolder 目录摘要仍被用户域复用。
export interface WorkspaceFolder {
  name: string
  path: string
  exists: boolean
  file_count: number
  total_bytes: number
  updated_at?: string | null
}
export interface UserWorkspace {
  id: string
  name: string
  owner_id: string
  created_at?: string | null
  updated_at?: string | null
  deleted: boolean
  /** 服务端实际字节配额；非正值表示不限，缺省表示旧后端尚未提供。 */
  quota_bytes?: number
  /** local：平台目录；ssh：远程主机目录（SFTP 读写 + 单条命令执行）。 */
  kind?: 'local' | 'ssh'
  /** key_file：服务端预置私钥；password：连接时由页面临时提供密码（不落库）。 */
  auth_type?: 'key_file' | 'password'
  ssh_host?: string | null
  ssh_port?: number | null
  ssh_user?: string | null
  ssh_key_name?: string | null
  remote_root?: string | null
  folder: WorkspaceFolder | null
}

export interface UserWorkspaceList {
  items: UserWorkspace[]
  total: number
}

export interface UserWorkspaceFileEntry {
  name: string
  kind: 'dir' | 'file' | 'link'
  size: number
  updated_at?: string | null
}

export interface UserWorkspaceFileList {
  workspace_id: string
  path: string
  entries: UserWorkspaceFileEntry[]
  total: number
}

export interface UserWorkspaceTreeNode {
  name: string
  path: string
  kind: 'dir' | 'file' | 'link'
  size: number
  updated_at?: string | null
  children?: UserWorkspaceTreeNode[]
}

export interface UserWorkspaceTree {
  workspace_id: string
  tree: UserWorkspaceTreeNode[]
}

export interface UserWorkspaceFileContent {
  workspace_id: string
  path: string
  name: string
  size: number
  updated_at?: string | null
  is_binary: boolean
  is_large: boolean
  content: string
}

// —— P1 专家协作（前台主回合内运行，状态由 PostgreSQL 投影恢复）——
export type AgentRunStatus = 'queued' | 'running' | 'succeeded' | 'failed' | 'cancelled'
export type AgentCollaborationStatus = 'running' | 'succeeded' | 'failed' | 'cancelled'

// 准备成果是草稿；校验通过不等同于发布、批准或正式评分。
export interface ExpertDeliverableRef {
  kind: 'expert_deliverable'
  id: string
  version: '1'
  hash: string
}

export interface ExpertDeliverableValidation {
  status: 'validated' | 'rejected'
  validator_version: string
  issues: { path: string; code: string }[]
}

export interface ExpertDeliverable {
  schema_id: 'expert_deliverable.v1'
  deliverable_id: string
  revision: number
  kind: 'benchmark_blueprint' | 'data_manifest_candidate' | 'scoring_policy_draft'
  producer: { collaboration_id: string; run_id: string; expert_id: string }
  scope: { evaluation_mode: 'model'; scenario_ids: string[] }
  based_on_refs: ExpertDeliverableRef[]
  content_ref: { kind: 'expert_deliverable_body'; id: string; version: '1'; hash: string }
  validation: ExpertDeliverableValidation
}

export interface AgentRunSummary {
  run_id: string
  instance_id: string
  expert: { id: string; name: string; description?: string; badge?: string; deliverable_kind?: string; prompt_version?: string }
  model?: string | null
  goal: string
  output_contract: string
  status: AgentRunStatus
  error_code?: string | null
  result_available: boolean
  cancel_requested: boolean
  result?: {
    content?: string
    finish_reason?: string
    complete?: boolean
    deliverable?: ExpertDeliverable
    body?: Record<string, unknown>
    reference?: ExpertDeliverableRef
    validation?: ExpertDeliverableValidation
  } | null
  created_at?: string | null
  started_at?: string | null
  finished_at?: string | null
}

export interface AgentCollaborationSummary {
  id: string
  session_id: string
  root_turn: number
  status: AgentCollaborationStatus
  goal: string
  budget: { max_calls?: number; calls?: number; active?: number; by_run?: Record<string, number> }
  cancel_requested: boolean
  created_at?: string | null
  updated_at?: string | null
  finished_at?: string | null
}

export interface AgentCollaborationDetail extends AgentCollaborationSummary {
  runs: AgentRunSummary[]
}
