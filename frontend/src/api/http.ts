import { safeLoginReturn } from '../utils/loginReturn.ts'
import { parseCoverageResult } from '../utils/caseModel.ts'
import { readStorage, removeStorage, writeStorage } from '../utils/storage.ts'
import { isRequestTimeoutError } from '../utils/error.ts'
import { markLoggingOut } from '../utils/logoutState.ts'
/**
 * AI 测试与评估平台 — 统一 HTTP 客户端
 * 依据：docs/AI测试与评估平台-API.md (V1.5)
 */
import axios from 'axios'
import { describeFieldErrors, GENERIC_VALIDATION_MESSAGE } from './fieldErrors.ts'
import { kbCatalog, kbChunks, kbDocuments, kbGoldQas, kbGraph, kbQueryResult } from '../utils/kbWorkbench.ts'
import { createCasesMock } from './mock/cases.ts'
import { createDatasetsMock } from './mock/datasets.ts'
import { createKbMock } from './mock/kb.ts'
import { createAdminMock } from './mock/admin.ts'
import { createRequirementsMock } from './mock/requirements.ts'
import {
  clearAllSshPasswords,
  purgeLegacySshPasswordStorage,
  sshPasswordHeaderFor,
} from '../utils/sshPasswordVault.ts'
import {
  ErrorCode,
  ERROR_MESSAGES,
  type AuditLogPage,
  type AuthUser,
  type OwnerOverview,
  type OwnerPendingPage,
  type OwnerReviewRequestPage,
  type Role,
  type UserActivitySummary,
  type Profile,
  type ProfileCheckOut,
  type ProfileCreateIn,
  type ProfileProbeCreateIn,
  type ProfileProbeOut,
  type ProfileProbeUpdateIn,
  type ReasoningTemplate,
  type ProfileUpdateIn,
  type ProtocolType,
  type RemoteModel,
  type Dataset,
  type DatasetRow,
  type DatasetCatalogItem,
  type DatasetCatalogManagePage,
  type DatasetCatalogRelease,
  type CatalogEntryCreateIn,
  type CatalogReleaseCreateIn,
  type CatalogImportCreateIn,
  type CatalogImportCreated,
  type CatalogImportDetail,
  type CatalogImportPublishIn,
  type CatalogStagingRow,
  type KnowledgeBase,
  type KbDocument,
  type KbChunk,
  type KbQueryResult,
  type GoldQA,
  type GoldQaDraft,
  type Task,
  type TaskSpec,
  type Report,
  type ReportListItem,
  type AdminSettings,
  type AgentExpertPromptDocument,
  type AgentExpertPromptMetadata,
  type AgentPromptConfig,
  type AgentSkillDocument,
  type AgentSkillMetadata,
  type CaseSet,
  type ColumnSchemaItem,
  type CaseFolder,
  type DatasetFolder,
  type CaseImportResult,
  type TestCase,
  type TestCaseInput,
  type CaseGenerateInput,
  type CaseGenerateResult,
  type GenerationRecord,
  type CaseAiJobDetail,
  type CaseCompareResult,
  type CaseCompareInput,
  type CaseCompareSourceResult,
  type CaseCoverageResult,
  type DispatchOverview,
  type DispatchWorker,
  type DispatchEventPage,
  type DispatchConfig,
  type McpTool,
  type MediaMcpConfig,
  type MediaMcpConfigUpdate,
  type RagModelsConfig,
  type AgentSession,
  type SessionHistory,
  type SessionVisibility,
  type StressSeriesResponse,
  type UserWorkspace,
  type UserWorkspaceList,
  type UserWorkspaceFileList,
  type UserWorkspaceTree,
  type UserWorkspaceFileContent,
  type CompareSampleRow,
  type McpHealthCheckResponse,
  type McpMetricsResponse,
  type AgentCollaborationDetail,
  type AgentCollaborationSummary,
  type KbGraph,
  type RequirementBaseline,
  type RequirementBaselineDetail,
  type RequirementItem,
  type CaseCoverage,
  type RequirementAutoLinkResult,
  type RequirementDiff,
  type RequirementImpact,
  type CaseReviewWorkspace,
  type CaseReviewRequestDiff,
  type CaseReviewRun,
  type CaseSetVersion,
  type CaseVersionDiff,
  type CaseVersionRestore,
  type CasegenMetrics,
  type CaseAsset,
  type CaseAssetList,
  type CaseAssetSimilarItem,
  type CaseAssetStats,
  type CaseAssetBackfill,
  type NotificationList,
  type TraceTurn,
  type TraceTurnDetail,
  type UsageSummary,
  type RemoteModelMetadataOut,
  type ProfileQuotaResult,
  type GlobalSearchResult,
  type PilotFeedback,
  type PilotFeedbackInput,
  type PilotFeedbackSummary,
} from './types.ts'
import {
  MOCK_PROFILES,
  MOCK_DATASETS,
  MOCK_PENDING_ROWS,
  MOCK_KBS,
  MOCK_KB_DOCS,
  MOCK_GOLD_QAS,
  MOCK_USERS,
  MOCK_SETTINGS,
  MOCK_CASE_SETS,
  MOCK_TEST_CASES,
  MOCK_TASKS,
  MOCK_REPORTS,
  MOCK_MCP_TOOLS,
  buildMockReportMarkdown,
} from './mockData.ts'

// Mock 数据只允许在开发构建或显式开启的演示构建中使用：
// 生产构建若保留运行时开关，任意成员加一个 ?data=mock 就会看到伪造的用例与报告。
// __MOCK_ENABLED__ 由 vite.config.js 在构建期注入为字面量：生产构建为 false 时，
// 下面全部 `if (getDataMode() === 'mock')` 分支与 mockData 都会被 Rollup 静态剔除，
// 不再把演示数据打进首屏入口。
// 部分命名空间的 mock 实现已抽到 src/api/mock/，抽离后同样随分支一并剔除。
const MOCK_ALLOWED = __MOCK_ENABLED__
let mockPilotFeedback: PilotFeedback | null = null

// 数据模式判定：默认 live，可通过 URL ?data=mock 或 localStorage ae_data_mode 切换。
// 沙箱 iframe 或禁用存储的 WebView 访问 localStorage 会抛 SecurityError：
// 这里每个 API 方法都会调用，异常必须收敛为 live，否则请求还没发出就失败。
function readDataMode(): 'live' | 'mock' {
  if (typeof window === 'undefined') return 'live'
  try {
    const params = new URLSearchParams(window.location.search)
    const qMode = params.get('data')
    if (qMode === 'mock' || qMode === 'live') return qMode
    return localStorage.getItem('ae_data_mode') === 'mock' ? 'mock' : 'live'
  } catch {
    return 'live'
  }
}

function getDataMode(): 'live' | 'mock' {
  return MOCK_ALLOWED ? readDataMode() : 'live'
}

export class ApiError extends Error {
  code: ErrorCode
  status?: number
  fields?: Record<string, string>
  details?: any

  constructor(message: string, code: ErrorCode = ErrorCode.INTERNAL, status?: number, fields?: Record<string, string>, details?: any) {
    super(message || ERROR_MESSAGES[code] || '未知错误')
    this.name = 'ApiError'
    this.code = code
    this.status = status
    this.fields = fields
    this.details = details
  }
}

const http = axios.create({
  baseURL: '',
  withCredentials: true,
  timeout: 30000,
})

// 远程 SSH 工作区每次操作都要新建连接（TCP + banner + 认证），慢链路下会超过
// 全局 30s；给远程文件操作单独放宽，避免浏览器先报超时而后端还在握手。
const REMOTE_SSH_TIMEOUT_MS = 60000
// 上传走 SFTP 整文件传输，大文件需要更长预算（后端上限 20MB）。
const REMOTE_SSH_UPLOAD_TIMEOUT_MS = 300000
// 浏览器上传大文件（数据集 50MB / 附件与知识库 20MB）需要超过默认 30s 的预算。
const UPLOAD_TIMEOUT_MS = 300000
// 同步模型调用：后端默认单次 120s，输出截断时最多再重试一轮，最坏约 240s；
// 再加 2s 槽等待与网络余量取 260s，低于 web nginx 的 320s /api/ 上限。
const SYNC_MODEL_TIMEOUT_MS = 260000
// 协议档探活后端预算 30s（加清理最多约 2s），模型目录请求总限 30s；取 45s 留余量。
const PROFILE_TIMEOUT_MS = 45000

// 远程工作区的 SSH 密码只保存在页面内存（utils/sshPasswordVault，刷新/关闭即失效，
// 不落 Web Storage），由拦截器按工作区 ID 附加到请求头；服务端不落库、不写日志。
// 升级前写入 sessionStorage 的旧密码在模块加载时一次性清理。
purgeLegacySshPasswordStorage()
http.interceptors.request.use(config => {
  const url = config.url || ''
  const matched = url.match(/\/api\/workspaces\/([^/?]+)/)
  if (matched) {
    const encoded = sshPasswordHeaderFor(matched[1])
    if (encoded) config.headers['X-Workspace-SSH-Password'] = encoded
  }
  return config
})

// Mock 模式只允许已显式实现 mock 分支的调用；遗漏分支不得静默访问真实后端。
http.interceptors.request.use(config => {
  if (!MOCK_ALLOWED || getDataMode() !== 'mock') return config
  const path = String(config.url || '').split('?')[0]
  if (path.startsWith('/api/') && !path.startsWith('/api/health')) {
    return Promise.reject(new ApiError('Mock 模式不支持该接口，请切换实时模式', ErrorCode.VALIDATION, 400))
  }
  return config
})

// Mock 专家提示词状态已随实现移入 mock/admin.ts；生产模块不再携带演示状态。
// 会话过期（Cookie 失效/账号停用/改密）后统一回登录页，避免页面卡死、WS 无限重连。
const SESSION_EXEMPT_URLS = new Set(['/api/auth/login', '/api/auth/logout', '/api/auth/me', '/api/auth/change-password'])
let sessionExpiredRedirecting = false
function handleSessionExpired(url: string) {
  if (sessionExpiredRedirecting || SESSION_EXEMPT_URLS.has(url)) return
  const { pathname, search } = window.location
  if (pathname.startsWith('/login')) return
  // 免登分享报告页的 401 只代表令牌无效，不应被踢去登录。
  if (pathname.startsWith('/reports/') && new URLSearchParams(search).has('share')) return
  sessionExpiredRedirecting = true
  // 会话已过期：标记非正常登出状态，放行未保存页面的离开守卫与 beforeunload，
  // 避免原生确认被取消后仍停留在失效页面且不再触发跳转。
  markLoggingOut()
  const target = safeLoginReturn(pathname + search)
  window.location.assign(target ? `/login?${new URLSearchParams({ returnTo: target })}` : '/login')
}

let roleDeniedHandler: (() => Promise<void>) | null = null
/** 主应用注册角色拒绝处理器：仅对带 details.scope=role 的 403 刷新当前身份。 */
export function setRoleDeniedHandler(handler: (() => Promise<void>) | null) {
  roleDeniedHandler = handler
}

http.interceptors.response.use(
  (res) => res,
  (err: any) => {
    // 请求拦截器抛出的 ApiError（如 Mock 未支持接口）必须保留原始 code/status。
    if (err instanceof ApiError) return Promise.reject(err)
    if (err.response) {
      const status = err.response.status
      if (status === 401) handleSessionExpired(String(err.config?.url || ''))
      const data = err.response.data || {}
      const code: ErrorCode = data.code || (status === 401 ? ErrorCode.UNAUTHORIZED : status === 404 ? ErrorCode.NOT_FOUND : ErrorCode.INTERNAL)
      const raw = data.message || ERROR_MESSAGES[code] || `请求失败 (${status})`
      // 请求体校验失败时后端只给「请检查标红字段」；有 fields 就换成字段级描述，
      // 这样所有表单（不只开通成员）都能直接看出是哪个字段、错在哪。
      const detail = describeFieldErrors(data.fields)
      const message = code === ErrorCode.VALIDATION && detail && raw === GENERIC_VALIDATION_MESSAGE
        ? `请检查：${detail}`
        : raw

      const errorDetails = data.details && typeof data.details === 'object' ? data.details : undefined
      if (
        status === 403
        && code === ErrorCode.DENIED
        && errorDetails?.scope === 'role'
        && roleDeniedHandler
      ) {
        // 角色/灰度变化时只刷新一次身份并清空当前页，由处理器按新角色重新落地。
        void roleDeniedHandler().catch(() => {})
      }
      return Promise.reject(new ApiError(message, code, status, data.fields, errorDetails))
    }
    // 无响应分支：axios 请求超时转成中文超时提示，不伪造 HTTP status，
    // 让调用方继续走「结果未知/待核对」分支；主动取消与普通网络错误保持原样。
    if (isRequestTimeoutError(err)) {
      return Promise.reject(new ApiError('请求超时，请稍后重试', ErrorCode.TIMEOUT))
    }
    return Promise.reject(new ApiError(err.message || '网络连接异常', ErrorCode.INTERNAL))
  },
)


// In-Memory Mock Store for interactive demonstration when in mock mode
const mockStore = {
  profiles: [...MOCK_PROFILES],
  datasets: [...MOCK_DATASETS],
  pendingRows: [...MOCK_PENDING_ROWS],
  kbs: [...MOCK_KBS],
  kbDocs: [...MOCK_KB_DOCS],
  goldQAs: [...MOCK_GOLD_QAS],
  users: [...MOCK_USERS],
  settings: { ...MOCK_SETTINGS },
  caseSets: [...MOCK_CASE_SETS],
  cases: [...MOCK_TEST_CASES],
  requirementBaselines: [] as RequirementBaselineDetail[],
  requirementLinks: [] as Array<{ caseSetId: string; baselineId: string; caseItemId: string; requirementId: string }>,
  tasks: [...MOCK_TASKS],
  reports: { ...MOCK_REPORTS },
  sessions: [
    {
      id: 's-default',
      title: '新建基准评测会话',
      owner_id: 'u-admin',
      visibility: 'private' as SessionVisibility,
      can_manage: true,
      can_delete: true,
      created_at: new Date().toISOString(),
      permission_tier: null,
    } as AgentSession,
  ],
}

/**
 * cases 的 mock 实现实例。
 *
 * 依赖通过参数传入（mockStore 与 ApiError）而非直接 import，避免与本模块形成
 * 循环依赖。生产构建时 `__MOCK_ENABLED__` 为 false，所有 mock 分支被静态剔除，
 * 本实例随之不进入产物。
 */
const casesMock = createCasesMock({ store: mockStore, ApiError })
const requirementsMock = createRequirementsMock({ store: mockStore, ApiError })

/**
 * 读取本地登录用户名，供 mock 实现作为 owner。
 *
 * 沙箱 iframe 或禁用存储的 WebView 访问 localStorage 会抛 SecurityError，
 * 这里收敛为 null，让 mock 回落默认 owner 而不是抛错。
 */
function readMockUser(): string | null {
  try { return localStorage.getItem('ae_user') } catch { return null }
}

/** datasets 的 mock 实现实例；依赖与 cases 同理通过参数传入。 */
const datasetsMock = createDatasetsMock({ store: mockStore, ApiError, readUser: readMockUser })

/** kb 的 mock 实现实例；依赖与 cases 同理通过参数传入。 */
const kbMock = createKbMock({ store: mockStore, ApiError, readUser: readMockUser })

/** admin 的 mock 实现实例；专家提示词状态随实现一起移入 mock/admin.ts。 */
const adminMock = createAdminMock({ store: mockStore, ApiError })

/**
 * 获取报告详情。默认返回 JSON 对象；传 fmt='md' 时走服务端导出（GET /api/reports/{id}?fmt=md），
 * 返回 Markdown 纯文本，供前端直接生成 Blob 下载。Mock 模式下由本地夹具拼接等价文本。
 */
/** 免登分享链接：从当前地址取 share 令牌，随报告请求交给后端校验。 */
function currentShareToken(): string | undefined {
  try { return new URLSearchParams(window.location.search).get('share') || undefined } catch { return undefined }
}

async function reportsGet(id: string): Promise<Report>
async function reportsGet(id: string, fmt: 'md'): Promise<string>
async function reportsGet(id: string, fmt?: 'md'): Promise<Report | string> {
  if (getDataMode() === 'mock') {
    const r = mockStore.reports[id] || mockStore.reports['r-bm-1']
    return fmt === 'md' ? buildMockReportMarkdown(r) : r
  }
  if (fmt === 'md') {
    // responseType: 'text' 避免 axios 按 JSON 解析 Markdown 文本
    const { data } = await http.get(`/api/reports/${encodeURIComponent(id)}`, { params: { fmt: 'md', share: currentShareToken() }, responseType: 'text' })
    return data
  }
  // 实时模式不作 Mock 顶替（API.md §12.3：无报告时显示空/错误态）；报告不存在由页面展示错误态
  const { data } = await http.get(`/api/reports/${encodeURIComponent(id)}`, { params: { share: currentShareToken() } })
  return data
}

/**
 * 统一 API 客户端对象
 */
/** 入队后客户端继续等待的上限，对齐 Worker 280 秒生成预算并留 10 秒余量。 */
export const CASE_AI_WAIT_MS = 290_000

function isQueuedCaseAiJob(data: any): data is { job_id: string } {
  // 旧的同步响应和 e2e 桩直接带结果；只有入队响应才轮询。
  if (!data || !data.job_id) return false
  if (data.status !== 'queued' && data.status !== 'running') return false
  return data.items == null && data.runs == null && data.verdict == null && data.result == null
}

export interface CaseAiWaitOptions {
  signal?: AbortSignal
  onUpdate?: (job: CaseAiJobDetail) => void
  pollIntervalMs?: number
}

export interface CaseGenerateOptions extends CaseAiWaitOptions {
  onQueued?: (jobId: string) => void
}

/** 只轮询真实后台终态，停止页面等待不代表取消或重试已入队作业。 */
async function waitCaseAiJob(jobId: string, timeoutMs: number, options: CaseAiWaitOptions = {}): Promise<any> {
  const { signal, onUpdate, pollIntervalMs = 800 } = options
  const deadline = Date.now() + timeoutMs
  while (Date.now() < deadline) {
    if (signal?.aborted) throw new ApiError('已停止等待后台作业，作业本身未取消', ErrorCode.VALIDATION)
    const { data } = await http.get(`/api/case-sets/ai-jobs/${encodeURIComponent(jobId)}`, { timeout: 15000, signal })
    onUpdate?.(data as CaseAiJobDetail)
    if (data?.status === 'succeeded') return data.result
    if (data?.status === 'failed') {
      const code = (data.error?.code || ErrorCode.UPSTREAM) as ErrorCode
      throw new ApiError(data.error?.message || 'AI 任务失败', code, 502)
    }
    // 页面卸载停止浏览器等待，不伪称取消已入队的后台作业。
    await new Promise<void>((resolve) => {
      const done = () => { clearTimeout(timer); signal?.removeEventListener('abort', done); resolve() }
      const timer = setTimeout(done, Math.max(50, pollIntervalMs))
      signal?.addEventListener('abort', done, { once: true })
      if (signal?.aborted) done()
    })
  }
  throw new ApiError('AI 任务仍在执行，请稍后重试', ErrorCode.TIMEOUT, 504)
}

export const api = {
  getDataMode,
  isMock: () => getDataMode() === 'mock',

  // 1. 鉴权与账号
  auth: {
    async login(credentials: { username: string; password: string; remember?: boolean }): Promise<AuthUser> {
      if (getDataMode() === 'mock') {
        const u = mockStore.users.find((x) => x.username === credentials.username) || mockStore.users[0]
        writeStorage('local', 'ae_user', u.username)
        removeStorage('local', 'ae_mock_logged_out')
        return u
      }
      const { data } = await http.post('/api/auth/login', credentials)
      // 存储不可用时仍以本次登录成功为准，仅无法记住用户名。
      writeStorage('local', 'ae_user', data.username)
      return data
    },
    async logout(): Promise<void> {
      // 先尽力清理本地状态，再调用后端注销；任何存储异常都不能跳过服务端注销。
      removeStorage('local', 'ae_user')
      // 登出即丢弃本页保存的远程工作区密码，避免换账号后被沿用。
      clearAllSshPasswords()
      if (getDataMode() === 'mock') {
        // 记录显式登出，避免刷新后 mock getMe 回落成默认管理员而看起来未登出。
        writeStorage('local', 'ae_mock_logged_out', '1')
        return
      }
      await http.post('/api/auth/logout')
    },
    async getMe(): Promise<AuthUser> {
      if (getDataMode() === 'mock') {
        const name = readStorage('local', 'ae_user')
        if (!name && readStorage('local', 'ae_mock_logged_out') === '1') {
          throw new ApiError('请先登录', ErrorCode.UNAUTHORIZED, 401)
        }
        const lookup = name || 'admin'
        return mockStore.users.find((x) => x.username === lookup) || mockStore.users[0]
      }
      // 服务重启/冷启动时该接口可能长时间无响应，而路由守卫在等它：
      // 短超时让页面尽快落到登录页，而不是停在空白壳。
      const { data } = await http.get('/api/auth/me', { timeout: 8000 })
      return data
    },
    async changePassword(payload: { old_password?: string; new_password: string }): Promise<void> {
      if (getDataMode() === 'mock') return
      await http.post('/api/auth/change-password', payload)
    },
    async getWsTicket(): Promise<{ ticket: string; expires_in: number }> {
      if (getDataMode() === 'mock') return { ticket: 'mock-ticket-' + Date.now(), expires_in: 300 }
      const { data } = await http.post('/api/auth/ws-ticket')
      return data
    },
  },

  // 2. 文件上传
  files: {
    async upload(
      file: File,
      onProgress?: (percent: number) => void,
      timeoutMs?: number,
    ): Promise<{ id: string; filename: string; size: number; content_type?: string | null }> {
      if (getDataMode() === 'mock') {
        onProgress?.(100)
        return { id: 'file-' + Date.now(), filename: file.name, size: file.size, content_type: file.type }
      }
      const formData = new FormData()
      formData.append('file', file)
      const { data } = await http.post('/api/files', formData, {
        headers: { 'Content-Type': 'multipart/form-data' },
        timeout: timeoutMs || UPLOAD_TIMEOUT_MS,
        onUploadProgress: (event) => {
          if (event.total) onProgress?.(Math.min(100, Math.round((event.loaded * 100) / event.total)))
        },
      })
      return data
    },
  },

  // 3. 用户管理
  users: {
    async list(params?: { offset?: number; limit?: number }): Promise<AuthUser[]> {
      if (getDataMode() === 'mock') return mockStore.users
      try {
        const { data } = await http.get('/api/users', { params })
        return Array.isArray(data) ? data : data.items || []
      } catch (e) {
        if (getDataMode() === 'mock') return mockStore.users
        throw e
      }
    },
    /** 管理员页与评审指派按 200 条分页读取；异常或超出上限时明确失败。 */
    async listAll(): Promise<AuthUser[]> {
      if (getDataMode() === 'mock') return mockStore.users
      const items: AuthUser[] = []
      const ids = new Set<string>()
      let expectedTotal: number | null = null
      for (let offset = 0; offset < 10000; offset += 200) {
        const { data } = await http.get('/api/users', { params: { offset, limit: 200 } })
        const batch: AuthUser[] = Array.isArray(data) ? data : data?.items
        const total = Array.isArray(data) ? batch.length : data?.total
        // 读取期间目录发生可检测的变化时拒绝不完整结果，交由用户重试。
        if (!Array.isArray(batch) || !Number.isInteger(total) || total < 0 || total > 10000
          || (expectedTotal !== null && expectedTotal !== total)
          || batch.length > 200 || items.length + batch.length > total
          || batch.some(item => !item?.id || ids.has(item.id))) {
          throw new Error(total > 10000 ? '成员超过可读取上限，请联系管理员' : '成员目录不完整或已变化，请重试')
        }
        expectedTotal = total
        for (const item of batch) {
          if (ids.has(item.id)) throw new Error('成员目录不完整或已变化，请重试')
          ids.add(item.id)
          items.push(item)
        }
        if (items.length === total) return items
        if (batch.length < 200) throw new Error('成员目录不完整或已变化，请重试')
      }
      throw new Error('成员超过可读取上限，请联系管理员')
    },
    async create(payload: { username: string; password?: string; display_name?: string; email?: string; role?: Role }): Promise<AuthUser> {
      if (getDataMode() === 'mock') {
        const u: AuthUser = {
          id: 'u-' + Date.now(),
          username: payload.username,
          display_name: payload.display_name,
          email: payload.email || null,
          role: payload.role || 'member',
          disabled: false,
          created_at: new Date().toISOString(),
        }
        mockStore.users.push(u)
        return u
      }
      const { data } = await http.post('/api/users', payload)
      return data
    },
    /** 管理端任命/撤销角色：目标旧会话由服务端立即失效。 */
    async changeRole(id: string, role: Role): Promise<AuthUser> {
      if (getDataMode() === 'mock') {
        const u = mockStore.users.find((x) => x.id === id)
        if (!u) throw new ApiError('成员不存在', ErrorCode.NOT_FOUND, 404)
        u.role = role
        return u
      }
      const { data } = await http.put(`/api/users/${id}/role`, { role })
      return data
    },
    async resetPassword(id: string, password: string, currentPassword?: string): Promise<void> {
      if (getDataMode() === 'mock') return
      // 重置他人密码时后端要求重新验证请求者本人密码（同权模型下的二次确认）
      await http.post(`/api/users/${id}/reset-password`, {
        password,
        current_password: currentPassword || undefined,
      })
    },
    async toggleStatus(id: string, disabled: boolean): Promise<void> {
      if (getDataMode() === 'mock') {
        const u = mockStore.users.find((x) => x.id === id)
        if (u) u.disabled = disabled
        return
      }
      await http.put(`/api/users/${id}/status`, { disabled })
    },
    /** 修改成员显示名/邮箱（Admin 任意账号；Owner 仅 member）。 */
    async update(id: string, payload: { display_name?: string | null; email?: string | null }): Promise<AuthUser> {
      if (getDataMode() === 'mock') {
        const u = mockStore.users.find((x) => x.id === id)
        if (!u) throw new ApiError('成员不存在', ErrorCode.NOT_FOUND, 404)
        if (payload.display_name !== undefined) u.display_name = payload.display_name
        if (payload.email !== undefined) u.email = payload.email
        return u
      }
      const { data } = await http.put(`/api/users/${id}`, payload)
      return data
    },
    /** 近 24 小时成员活跃与逐小时成功登录次数。 */
    async activitySummary(): Promise<UserActivitySummary> {
      if (getDataMode() === 'mock') {
        const to = new Date()
        const from = new Date(to.getTime() - 24 * 60 * 60 * 1000)
        from.setMinutes(0, 0, 0)
        const login_buckets = Array.from({ length: 24 }, (_, index) => {
          const hour = new Date(from.getTime() + index * 60 * 60 * 1000)
          return { ts: hour.toISOString(), count: index === 10 ? 2 : 0 }
        })
        return {
          range: { from: from.toISOString(), to: to.toISOString() },
          kpis: {
            active_members: 1,
            total_tasks: mockStore.tasks.length,
            new_members: 0,
            shared_reports: 0,
            login_count: 2,
            login_failed: 0,
            disabled_members: mockStore.users.filter((user) => user.disabled).length,
            total_members: mockStore.users.length,
          },
          login_buckets,
        }
      }
      const { data } = await http.get('/api/users/activity-summary')
      return data
    },
  },

  // 4. 协议档管理
  profiles: {
    async list(): Promise<Profile[]> {
      if (getDataMode() === 'mock') return mockStore.profiles
      try {
        const { data } = await http.get('/api/profiles')
        return Array.isArray(data) ? data : data.items || []
      } catch (e) {
        if (getDataMode() === 'mock') return mockStore.profiles
        throw e
      }
    },
    async create(payload: ProfileCreateIn): Promise<Profile> {
      if (getDataMode() === 'mock') {
        const p: Profile = {
          id: 'p-' + Date.now(),
          ...payload,
          name: payload.name || payload.model.slice(0, 128),
          protocol: payload.protocol || 'openai_chat',
          usages: payload.usages || ['agent'],
          visibility: payload.visibility || 'personal',
          can_manage: true,
          is_builtin: false,
          created_at: new Date().toISOString(),
        }
        mockStore.profiles.unshift(p)
        return p
      }
      const { data } = await http.post('/api/profiles', payload)
      return data
    },
    async update(id: string, payload: ProfileUpdateIn): Promise<Profile> {
      if (getDataMode() === 'mock') {
        const idx = mockStore.profiles.findIndex((x) => x.id === id)
        if (idx >= 0) mockStore.profiles[idx] = { ...mockStore.profiles[idx], ...payload }
        return mockStore.profiles[idx]
      }
      const { data } = await http.put(`/api/profiles/${id}`, payload)
      return data
    },
    async listReasoningTemplates(provider: string, protocol: ProtocolType, model: string): Promise<ReasoningTemplate[]> {
      if (getDataMode() === 'mock') {
        return [{ id: 'no-reasoning-v1', name: '不启用思考', provider: '*', protocol: '*', mode: 'none', allowed_efforts: ['off'], default_effort: 'off', description: '模拟模式不发起模型请求。', version: 1 }]
      }
      const { data } = await http.get('/api/profiles/reasoning-templates', { params: { provider, protocol, model } })
      return data.items || []
    },
    async probeCreate(payload: ProfileProbeCreateIn): Promise<ProfileProbeOut> {
      if (getDataMode() === 'mock') {
        const profile: Profile = {
          id: 'p-' + Date.now(), ...payload,
          name: payload.name || payload.model.slice(0, 128),
          protocol: payload.protocol || 'openai_chat',
          usages: payload.usages || ['agent'],
          visibility: payload.visibility || 'personal',
          can_manage: true, is_builtin: false,
          created_at: new Date().toISOString(),
        }
        mockStore.profiles.unshift(profile)
        const now = new Date().toISOString()
        return { ok: true, profile: { ...profile, reasoning_probe_status: 'passed' }, message: '模拟模式已验证', probe: { status: 'passed', template_id: payload.reasoning_template_id, template_version: 1, supported_efforts: ['off'], attempts: [{ effort: 'off', ok: true }], tested_at: now } }
      }
      // 思考阶段与工具往返各最多 30 秒，为收尾和保存预留时间。
      const { data } = await http.post('/api/profiles/probe-create', payload, { timeout: 70000 })
      return data
    },
    async probeUpdate(id: string, payload: ProfileProbeUpdateIn): Promise<ProfileProbeOut> {
      if (getDataMode() === 'mock') {
        const idx = mockStore.profiles.findIndex((item) => item.id === id)
        if (idx < 0) throw new Error('协议档不存在')
        const profile = mockStore.profiles[idx] = { ...mockStore.profiles[idx], ...payload }
        const now = new Date().toISOString()
        return { ok: true, profile: { ...profile, reasoning_probe_status: 'passed' }, message: '模拟模式已验证', probe: { status: 'passed', template_id: payload.reasoning_template_id, template_version: 1, supported_efforts: ['off'], attempts: [{ effort: 'off', ok: true }], tested_at: now } }
      }
      const { data } = await http.post(`/api/profiles/${id}/probe-update`, payload, { timeout: 70000 })
      return data
    },
    async delete(id: string): Promise<void> {
      if (getDataMode() === 'mock') {
        mockStore.profiles = mockStore.profiles.filter((x) => x.id !== id)
        return
      }
      await http.delete(`/api/profiles/${id}`)
    },
    async check(id: string): Promise<ProfileCheckOut> {
      if (getDataMode() === 'mock') return { ok: true, latency_ms: 120, model: 'gpt-4o' }
      const { data } = await http.post(`/api/profiles/${id}/check`, null, { timeout: PROFILE_TIMEOUT_MS })
      return data
    },
    async fetchModels(params: {
      protocol: string
      base_url: string
      full_url?: boolean
      api_key?: string
      profile_id?: string
      anthropic_version?: string
      models_url?: string
      custom_headers?: Record<string, string>
    }): Promise<{ ok: boolean; models: RemoteModel[]; total: number }> {
      if (getDataMode() === 'mock') {
        return {
          ok: true,
          models: [
            { id: 'gpt-4o', name: 'gpt-4o', owned_by: 'openai' },
            { id: 'gpt-4.1', name: 'gpt-4.1', owned_by: 'openai' },
            { id: 'o3-mini', name: 'o3-mini', owned_by: 'openai' },
          ],
          total: 3,
        }
      }
      const { data } = await http.post('/api/profiles/fetch-models', params, { timeout: PROFILE_TIMEOUT_MS })
      return data
    },
    async fetchModelMetadata(params: {
      protocol: string
      base_url: string
      models: string[]
    }): Promise<RemoteModelMetadataOut> {
      if (getDataMode() === 'mock') {
        return { items: {}, pricing_available: false, synced_at: null }
      }
      const { data } = await http.post('/api/profiles/model-metadata', params, { timeout: PROFILE_TIMEOUT_MS })
      return data
    },
    async quota(id: string): Promise<ProfileQuotaResult> {
      if (getDataMode() === 'mock') {
        return {
          supported: false,
          ok: false,
          message: '该模型供应商暂不支持平台内额度查询，请前往供应商控制台查看',
          console_url: null,
        }
      }
      const { data } = await http.post(`/api/profiles/${id}/quota`, null, { timeout: PROFILE_TIMEOUT_MS })
      return data
    },
  },

  // 5. 任务管理
  tasks: {
    async listPage(params: { status?: string; kind?: string; limit: number; offset: number }, signal?: AbortSignal): Promise<{ items: Task[]; total: number }> {
      if (getDataMode() === 'mock') {
        const filtered = mockStore.tasks.filter((task) =>
          (!params.status || task.status === params.status) && (!params.kind || task.kind === params.kind),
        )
        return { items: filtered.slice(params.offset, params.offset + params.limit), total: filtered.length }
      }
      const { data } = await http.get('/api/tasks', { params, signal })
      return { items: data.items, total: data.total }
    },
    async list(params: { status?: string; kind?: string } = {}): Promise<Task[]> {
      if (getDataMode() === 'mock') {
        return mockStore.tasks.filter((t) => {
          if (params.status && t.status !== params.status) return false
          if (params.kind && t.kind !== params.kind) return false
          return true
        })
      }
      try {
        const { data } = await http.get('/api/tasks', { params })
        return Array.isArray(data) ? data : data.items || []
      } catch (e) {
        if (getDataMode() === 'mock') return mockStore.tasks
        throw e
      }
    },
    async get(id: string): Promise<Task> {
      if (getDataMode() === 'mock') {
        const t = mockStore.tasks.find((x) => x.id === id)
        if (!t) throw new ApiError('任务不存在', ErrorCode.NOT_FOUND, 404)
        return t
      }
      const { data } = await http.get(`/api/tasks/${encodeURIComponent(id)}`)
      return data
    },
    async create(taskSpec: TaskSpec): Promise<Task> {
      if (getDataMode() === 'mock') {
        const t: Task = {
          id: 't-' + Math.random().toString(36).substring(2, 8),
          kind: taskSpec.kind,
          status: 'queued',
          config: taskSpec,
          progress: { done: 0, total: 100, message: '任务已入队排队中' },
          creator: readStorage('local', 'ae_user') || 'admin',
          created_at: new Date().toISOString(),
          report_id: null,
          parent_task_id: taskSpec.parent_task_id || null,
        }
        mockStore.tasks.unshift(t)
        return t
      }
      const { data } = await http.post('/api/tasks', {
        kind: taskSpec.kind,
        config: taskSpec,
        session_id: taskSpec.session_id,
        with_stress: taskSpec.with_stress,
      })
      return data
    },
    async cancel(id: string, reason?: string): Promise<Task> {
      if (getDataMode() === 'mock') {
        const t = mockStore.tasks.find((x) => x.id === id)
        if (!t) throw new ApiError('任务不存在', ErrorCode.NOT_FOUND, 404)
        t.status = 'cancelled'
        t.progress = { ...(t.progress || { done: 0, total: 0 }), message: '任务已取消' }
        return t
      }
      // 返回服务端终态，调用方仅在取消实际成功后更新本地界面。
      const { data } = await http.post(`/api/tasks/${id}/cancel`, { reason })
      return data
    },
    async rerun(id: string): Promise<Task> {
      if (getDataMode() === 'mock') {
        const t = mockStore.tasks.find((x) => x.id === id)
        const newT: Task = {
          id: 't-' + Math.random().toString(36).substring(2, 8),
          kind: t ? t.kind : 'benchmark',
          status: 'queued',
          config: t ? t.config : { kind: 'benchmark' },
          progress: { done: 0, total: 100, message: '任务已重新入队' },
          creator: readStorage('local', 'ae_user') || 'admin',
          created_at: new Date().toISOString(),
          report_id: null,
          parent_task_id: null,
        }
        mockStore.tasks.unshift(newT)
        return newT
      }
      const { data } = await http.post(`/api/tasks/${id}/rerun`)
      return data
    },
    async approveStress(id: string): Promise<void> {
      if (getDataMode() === 'mock') {
        const t = mockStore.tasks.find((x) => x.id === id)
        if (t) {
          t.need_approval = false
          t.status = 'running'
        }
        return
      }
      await http.post(`/api/tasks/${id}/approve-stress`)
    },
    async getStressSeries(id: string): Promise<StressSeriesResponse> {
      if (getDataMode() === 'mock') {
        return {
          task_id: id,
          series: [
            { ts: '00:00', qps: 20, rt_ms: 280, error_rate: 0 },
            { ts: '00:30', qps: 55, rt_ms: 320, error_rate: 0 },
            { ts: '01:00', qps: 90, rt_ms: 450, error_rate: 0.001 },
            { ts: '01:30', qps: 118, rt_ms: 780, error_rate: 0.002 },
            { ts: '02:00', qps: 115, rt_ms: 1100, error_rate: 0.004 },
          ],
        }
      }
      const { data } = await http.get(`/api/tasks/${id}/stress-series`)
      return data
    },
  },

  // 5.5 调度中心（API V1.3 §3.13；mock 模式返回 null，由页面本地仿真接管）
  dispatch: {
    async overview(signal?: AbortSignal): Promise<DispatchOverview | null> {
      if (getDataMode() === 'mock') return null
      const { data } = await http.get('/api/dispatch/overview', { signal })
      return data
    },
    async workers(signal?: AbortSignal): Promise<DispatchWorker[] | null> {
      if (getDataMode() === 'mock') return null
      const { data } = await http.get('/api/dispatch/workers', { signal })
      const items = Array.isArray(data) ? data : data?.items
      if (!Array.isArray(items)) throw new ApiError('节点响应格式不正确')
      return items
    },
    async createWorker(payload: { id: string; name: string; caps: string[]; weight?: number }): Promise<DispatchWorker | null> {
      if (getDataMode() === 'mock') return null
      const { data } = await http.post('/api/dispatch/workers', payload)
      return data
    },
    async updateWorker(id: string, payload: { state?: string; weight?: number; caps?: string[] }): Promise<DispatchWorker | null> {
      if (getDataMode() === 'mock') return null
      const { data } = await http.put(`/api/dispatch/workers/${encodeURIComponent(id)}`, payload)
      return data
    },
    async restartWorker(id: string): Promise<DispatchWorker | null> {
      if (getDataMode() === 'mock') return null
      const { data } = await http.post(`/api/dispatch/workers/${encodeURIComponent(id)}/restart`)
      return data
    },
    async updateConfig(payload: Partial<DispatchConfig>): Promise<DispatchConfig | null> {
      if (getDataMode() === 'mock') return null
      const { data } = await http.put('/api/dispatch/config', payload)
      return data
    },
    async events(afterId?: number, limit = 50, signal?: AbortSignal): Promise<DispatchEventPage | null> {
      if (getDataMode() === 'mock') return null
      const { data } = await http.get('/api/dispatch/events', {
        params: afterId === undefined ? { limit } : { after_id: afterId, limit },
        signal,
      })
      return data
    },
  },

  // 5.6 MCP 工具中心（API V1.3 §3.6.1，V1.0 只读）
  mcp: {
    /** 全量工具清单（原生 ToolCall + MCP 扩展），含完整 Schema、代码与执行流契约 */
    async tools(options: { strict?: boolean } = {}): Promise<{ items: McpTool[]; total: number }> {
      if (getDataMode() === 'mock') {
        return { items: [...MOCK_MCP_TOOLS], total: MOCK_MCP_TOOLS.length }
      }
      // 仅端点不存在时兼容旧版；鉴权、超时或服务故障不能被部分清单掩盖。
      // 中心页要求全量契约，strict 模式不降级成只有 MCP 扩展的旧目录。
      try {
        const { data } = await http.get('/api/mcp/all-tools')
        return data
      } catch (error: unknown) {
        const status = error instanceof ApiError ? error.status : undefined
        if (options.strict || (status !== 404 && status !== 405)) throw error
        const { data } = await http.get('/api/mcp/tools')
        return data
      }
    },

    /** 全通道健康与连通性自检（Native 执行器、内部 MCP Server、外部网关） */
    async healthCheck(): Promise<McpHealthCheckResponse> {
      if (getDataMode() === 'mock') {
        return {
          ok: true,
          timestamp: Date.now() / 1000,
          total_latency_ms: 12,
          summary: {
            total_tools: MOCK_MCP_TOOLS.length,
            native_tools_count: MOCK_MCP_TOOLS.filter((t) => t.transport === 'native').length,
            internal_mcp_tools_count: MOCK_MCP_TOOLS.filter((t) => t.transport === 'mcp').length,
            external_mcp_servers_count: 0,
          },
          channels: {
            native: {
              channel: 'native_toolcall',
              name: 'NativeToolExecutor (原生基础工具通道)',
              ok: true,
              tools_count: 7,
              tools: ['read', 'write', 'edit', 'bash', 'task', 'web_search', 'web_fetch'],
              latency_ms: 5,
              sandbox_mode: 'bwrap 进程级隔离 (无网络/只读根系统)',
              bwrap_ready: true,
              workspace_access: '读写正常',
              message: '原生通道就绪 · 已装载 7 个基础工具 (进程内直连执行)',
            },
            internal_mcp: {
              channel: 'internal_mcp',
              name: 'platform.tasks (内部受控 MCP Server)',
              ok: true,
              tools_count: 3,
              tools: ['platform.tasks.task.create', 'platform.tasks.task.status', 'platform.tasks.task.cancel'],
              latency_ms: 6,
              provider: 'InProcessProvider (受控 Host)',
              task_queue_bridge: 'PostgreSQL tasks 状态机连通正常',
              message: '内部 MCP Server 正常 · 已注册 3 个任务队列受控扩展',
            },
            external_gateway: {
              channel: 'external_mcp',
              name: 'External MCP Server Gateway',
              ok: true,
              status: 'controlled_standby',
              active_external_servers: 0,
              isolation_guard: '严格启用 (防范长延迟与越权代码注入)',
              message: '外部网关处于受控边界保护状态 · 预留动态扩展槽位',
            },
          },
        }
      }
      const { data } = await http.get('/api/mcp/health-check')
      return data
    },

    /** 只读 MCP Host 的进程内观察，不触发健康探测或业务工具调用。 */
    async metrics(): Promise<McpMetricsResponse> {
      if (getDataMode() === 'mock') {
        return { tools: [], circuits: [], summary: {
          total_calls: 0, total_failures: 0, total_timeouts: 0, open_servers: [],
        } }
      }
      const { data } = await http.get('/api/mcp/metrics')
      return data
    },

    /** 读取媒体 MCP 的脱敏模型配置。 */
    async mediaConfig(): Promise<MediaMcpConfig> {
      const { data } = await http.get('/api/mcp/media-config')
      return data
    },

    /** 保存媒体 MCP 模型与开关；服务端绝不回显 api_key。 */
    async updateMediaConfig(payload: MediaMcpConfigUpdate): Promise<MediaMcpConfig> {
      const { data } = await http.put('/api/mcp/media-config', payload)
      return data
    },

  },

  // 6. 数据集管理
  datasets: {
    async list(): Promise<Dataset[]> {
      if (getDataMode() === 'mock') return datasetsMock.list()
      try {
        const { data } = await http.get('/api/datasets')
        return Array.isArray(data) ? data : data.items || []
      } catch (e) {
        // live 请求失败后在 mock 模式下回退本地数据；实时模式继续抛出。
        if (getDataMode() === 'mock') return datasetsMock.list()
        throw e
      }
    },
    async get(id: string): Promise<Dataset> {
      if (getDataMode() === 'mock') return datasetsMock.get(id)
      const { data } = await http.get(`/api/datasets/${id}`)
      return data
    },
    async versions(id: string): Promise<{ items: Array<{ id: string; version_no: number; published_at: string; current: boolean }>; total: number }> {
      if (getDataMode() === 'mock') return datasetsMock.versions(id)
      const { data } = await http.get(`/api/datasets/${id}/versions`)
      return data
    },
    async versionDiff(id: string, left: string, right: string): Promise<{
      counts: { added: number; removed: number; changed: number; unchanged: number }
      added: Array<{ question: string; reference: string }>
      removed: Array<{ question: string; reference: string }>
      changed: Array<{ question: string; left_reference: string; right_reference: string }>
      truncated: boolean
    }> {
      const { data } = await http.get(`/api/datasets/${id}/versions/diff`, { params: { left, right } })
      return data
    },
    async create(payload: { name: string; metric?: string }): Promise<Dataset> {
      if (getDataMode() === 'mock') return datasetsMock.create(payload)
      const { data } = await http.post('/api/datasets', payload)
      return data
    },
    async update(id: string, payload: Partial<Dataset>): Promise<Dataset> {
      if (getDataMode() === 'mock') return datasetsMock.update(id, payload)
      const { data } = await http.put(`/api/datasets/${id}`, payload)
      return data
    },
    async delete(id: string): Promise<void> {
      if (getDataMode() === 'mock') return datasetsMock.delete(id)
      await http.delete(`/api/datasets/${id}`)
    },
    async upload(id: string, file: File): Promise<{ version: number; row_count: number }> {
      if (getDataMode() === 'mock') return datasetsMock.upload(id)
      const formData = new FormData()
      formData.append('file', file)
      const { data } = await http.post(`/api/datasets/${id}/upload`, formData, {
        headers: { 'Content-Type': 'multipart/form-data' },
        timeout: UPLOAD_TIMEOUT_MS,
      })
      return data
    },
    async getRows(id: string, params: { pending_complete?: boolean } = {}): Promise<{ items: DatasetRow[]; version: number }> {
      if (getDataMode() === 'mock') return datasetsMock.getRows(id, params)
      const { data } = await http.get(`/api/datasets/${id}/rows`, { params })
      return { items: data.items || [], version: data.version }
    },
    // 批量保存表格编辑结果，确保行内编辑不会只停留在浏览器内存。
    async saveRows(id: string, rows: Array<DatasetRow & Record<string, unknown>>, expectedVersion: number): Promise<{ items: DatasetRow[]; version: number }> {
      if (getDataMode() === 'mock') return datasetsMock.saveRows(id, rows, expectedVersion)
      const { data } = await http.put(`/api/datasets/${id}/rows`, { rows }, { params: { expected_version: expectedVersion } })
      return { items: data.items, version: data.version }
    },
    // 请求 AI 候选行；候选必须由页面确认后再经 saveRows 落库。
    async generateRows(payload: Record<string, unknown>): Promise<Array<DatasetRow & Record<string, unknown>>> {
      if (getDataMode() === 'mock') return datasetsMock.generateRows(payload)
      const { data } = await http.post('/api/datasets/ai-generate', payload, { timeout: SYNC_MODEL_TIMEOUT_MS })
      return Array.isArray(data) ? data : data.items || []
    },
    // 数据集目录树：与用例目录一致，直接读写后端 /api/dataset-folders。
    async listFolders(): Promise<DatasetFolder[]> {
      if (getDataMode() === 'mock') return datasetsMock.listFolders()
      const { data } = await http.get('/api/dataset-folders')
      return Array.isArray(data) ? data : data.items || []
    },
    async createFolder(payload: { name: string; parent_id?: string | null }): Promise<DatasetFolder> {
      if (getDataMode() === 'mock') return datasetsMock.createFolder(payload)
      const { data } = await http.post('/api/dataset-folders', payload)
      return data
    },
    async updateFolder(id: string, payload: { name?: string }): Promise<DatasetFolder> {
      if (getDataMode() === 'mock') return datasetsMock.updateFolder(id, payload)
      const { data } = await http.put(`/api/dataset-folders/${id}`, payload)
      return data
    },
    async deleteFolder(id: string): Promise<void> {
      if (getDataMode() === 'mock') return datasetsMock.deleteFolder(id)
      await http.delete(`/api/dataset-folders/${id}`)
    },
  },

  // 6.11 数据集目录治理（Q-A 方案 B+）
  datasetCatalog: {
    async listManage(params: { q?: string; entry_status?: string; release_status?: string } = {}): Promise<DatasetCatalogManagePage> {
      if (getDataMode() === 'mock') return { items: [], total: 0, view: 'manage' }
      const { data } = await http.get('/api/dataset-catalog', { params: { ...params, view: 'manage' } })
      return data
    },
    async createEntry(payload: CatalogEntryCreateIn): Promise<DatasetCatalogItem> {
      if (getDataMode() === 'mock') throw new ApiError('Mock 模式不支持目录提报', ErrorCode.VALIDATION, 400)
      const { data } = await http.post('/api/dataset-catalog-entries', payload)
      return data
    },
    async updateEntry(entryId: string, payload: Partial<CatalogEntryCreateIn>): Promise<DatasetCatalogItem> {
      if (getDataMode() === 'mock') throw new ApiError('Mock 模式不支持目录编辑', ErrorCode.VALIDATION, 400)
      const { data } = await http.put(`/api/dataset-catalog-entries/${entryId}`, payload)
      return data
    },
    async createRelease(entryId: string, payload: CatalogReleaseCreateIn): Promise<DatasetCatalogRelease> {
      if (getDataMode() === 'mock') throw new ApiError('Mock 模式不支持目录发布', ErrorCode.VALIDATION, 400)
      const { data } = await http.post(`/api/dataset-catalog-entries/${entryId}/releases`, payload)
      return data
    },
    async updateRelease(releaseId: string, payload: Partial<CatalogReleaseCreateIn>): Promise<DatasetCatalogRelease> {
      if (getDataMode() === 'mock') throw new ApiError('Mock 模式不支持目录发布', ErrorCode.VALIDATION, 400)
      const { data } = await http.put(`/api/dataset-catalog-releases/${releaseId}`, payload)
      return data
    },
    async submitReview(releaseId: string): Promise<DatasetCatalogRelease> {
      if (getDataMode() === 'mock') throw new ApiError('Mock 模式不支持目录审核', ErrorCode.VALIDATION, 400)
      const { data } = await http.post(`/api/dataset-catalog-releases/${releaseId}/submit-review`, {})
      return data
    },
    async approve(releaseId: string, note = ''): Promise<DatasetCatalogRelease> {
      if (getDataMode() === 'mock') throw new ApiError('Mock 模式不支持目录审核', ErrorCode.VALIDATION, 400)
      const { data } = await http.post(`/api/dataset-catalog-releases/${releaseId}/approve`, { note })
      return data
    },
    async block(releaseId: string, note = ''): Promise<DatasetCatalogRelease> {
      if (getDataMode() === 'mock') throw new ApiError('Mock 模式不支持目录封禁', ErrorCode.VALIDATION, 400)
      const { data } = await http.post(`/api/dataset-catalog-releases/${releaseId}/block`, { note })
      return data
    },
    async resolveBlock(releaseId: string, decision: 'approved' | 'blocked', note = ''): Promise<DatasetCatalogRelease> {
      if (getDataMode() === 'mock') throw new ApiError('Mock 模式不支持目录审核', ErrorCode.VALIDATION, 400)
      const { data } = await http.post(`/api/dataset-catalog-releases/${releaseId}/resolve-block`, { decision, note })
      return data
    },
    async createImport(payload: CatalogImportCreateIn): Promise<CatalogImportCreated> {
      if (getDataMode() === 'mock') throw new ApiError('Mock 模式不支持数据集导入', ErrorCode.VALIDATION, 400)
      const { data } = await http.post('/api/dataset-imports', payload)
      return data
    },
    async getImport(importId: string): Promise<CatalogImportDetail> {
      if (getDataMode() === 'mock') throw new ApiError('Mock 模式不支持数据集导入', ErrorCode.VALIDATION, 400)
      const { data } = await http.get(`/api/dataset-imports/${encodeURIComponent(importId)}`)
      return data
    },
    async retryImport(importId: string): Promise<{ id: string; status: string; stage: string; attempt: number }> {
      if (getDataMode() === 'mock') throw new ApiError('Mock 模式不支持数据集导入', ErrorCode.VALIDATION, 400)
      const { data } = await http.post(`/api/dataset-imports/${encodeURIComponent(importId)}/retry`)
      return data
    },
    async rejectImport(importId: string, note: string): Promise<{ id: string; status: string; stage: string }> {
      if (getDataMode() === 'mock') throw new ApiError('Mock 模式不支持数据集导入', ErrorCode.VALIDATION, 400)
      const { data } = await http.post(`/api/dataset-imports/${encodeURIComponent(importId)}/reject`, { note })
      return data
    },
    async publishImport(datasetId: string, payload: CatalogImportPublishIn): Promise<{ id: string; dataset_id: string; version_no: number; status: string; import_id: string }> {
      if (getDataMode() === 'mock') throw new ApiError('Mock 模式不支持数据集导入', ErrorCode.VALIDATION, 400)
      const { data } = await http.post(`/api/datasets/${datasetId}/publish-import`, payload)
      return data
    },
    async stagingRows(datasetId: string, importId: string, page: number, pageSize = 500): Promise<{ items: CatalogStagingRow[]; total: number; staging_revision: number }> {
      if (getDataMode() === 'mock') throw new ApiError('Mock 模式不支持数据集导入', ErrorCode.VALIDATION, 400)
      const { data } = await http.get(`/api/datasets/${datasetId}/rows`, {
        params: { view: 'staging', import_id: importId, page, page_size: pageSize },
      })
      return { items: data.items || [], total: data.total ?? 0, staging_revision: data.staging_revision ?? 0 }
    },
  },

  // 7. 用例工作台
  cases: {
    /** 统一记录由服务端筛选、排序和分页，实时失败不回退演示数据。 */
    async generationRecords(params: { kind?: string; status?: string; q?: string; offset?: number; limit?: number } = {}): Promise<{ items: GenerationRecord[]; total: number }> {
      if (getDataMode() === 'mock') return casesMock.generationRecords(params)
      const { data } = await http.get('/api/case-sets/generation-records', { params })
      return data
    },
    /** 作业详情仅对本人公开，成功结果可恢复候选但不自动保存。 */
    async getAiJob(jobId: string, signal?: AbortSignal): Promise<CaseAiJobDetail> {
      const { data } = await http.get(`/api/case-sets/ai-jobs/${encodeURIComponent(jobId)}`, { signal })
      return data
    },
    /** 仅在用户二次确认后调用，创建新作业而不修改历史行。 */
    async retryAiJob(jobId: string): Promise<{ job_id: string; status: 'queued' }> {
      if (getDataMode() === 'mock') return { job_id: `mock-retry-${jobId}-${Date.now()}`, status: 'queued' }
      const { data } = await http.post(`/api/case-sets/ai-jobs/${encodeURIComponent(jobId)}/retry`)
      return data
    },
    async listSets(params: { page: number; page_size: number; q?: string }): Promise<{ items: CaseSet[]; total: number }> {
      if (getDataMode() === 'mock') return casesMock.listSets(params)
      const { data } = await http.get('/api/case-sets', { params })
      const items: CaseSet[] = Array.isArray(data) ? data : data.items || []
      return { items, total: typeof data.total === 'number' ? data.total : items.length }
    },
    async getSet(id: string): Promise<CaseSet> {
      if (getDataMode() === 'mock') return casesMock.getSet(id)
      const { data } = await http.get(`/api/case-sets/${encodeURIComponent(id)}`)
      return data
    },
    // 创建空用例集后仍需保存具体用例，避免把生成候选误当成已入库。
    async createSet(payload: { name: string; folder_id?: string | null }): Promise<CaseSet> {
      if (getDataMode() === 'mock') return casesMock.createSet(payload)
      const { data } = await http.post('/api/case-sets', payload)
      return data
    },
    /** 将已审核候选一次性保存为草稿；创建失败时服务端不留下空用例集。 */
    async createSetFromCandidates(payload: { name: string; folder_id?: string | null; cases: TestCaseInput[]; source_job_id?: string; save_intent_id?: string }): Promise<CaseSet & { cases: TestCase[] }> {
      if (getDataMode() === 'mock') return casesMock.createSetFromCandidates(payload)
      const { data } = await http.post('/api/case-sets/from-candidates', payload)
      return data
    },
    /** 查本人已提交回执；404 可能是请求仍在处理，不能视为已失败。 */
    async getAdoptionIntent(id: string): Promise<{ operation: 'create' | 'append'; case_set_id: string }> {
      if (getDataMode() === 'mock') return casesMock.getAdoptionIntent()
      const { data } = await http.get(`/api/case-sets/adoption-intents/${encodeURIComponent(id)}`)
      return data
    },
    // 契约 PUT /api/case-sets/{id}：更新名称 / 目录归属 / 自定义列 column_schema；
    // 已确认用例集的非法修改由后端返回 VALIDATION，前端不做伪造成功。
    async updateSet(id: string, payload: { name?: string; folder_id?: string | null; column_schema?: Array<{ key: string; name: string; type?: string; sort_order?: number }>; expected_revision?: number }): Promise<CaseSet> {
      if (getDataMode() === 'mock') return casesMock.updateSet(id, payload)
      const { data } = await http.put(`/api/case-sets/${id}`, payload)
      return data
    },
    // 批量保存用例编辑结果，后端负责已确认用例集的不可编辑校验。
    async saveCases(id: string, cases: TestCaseInput[], expectedRevision: number, columnSchema: ColumnSchemaItem[], sourceJobId?: string, saveIntentId?: string): Promise<{ items: TestCase[]; revision: number; checks?: CaseSet['checks'] }> {
      if (getDataMode() === 'mock') return casesMock.saveCases(id, cases, expectedRevision, columnSchema)
      const { data } = await http.put(`/api/case-sets/${id}/cases`, { cases, expected_revision: expectedRevision, column_schema: columnSchema, ...(sourceJobId ? { source_job_id: sourceJobId } : {}), ...(saveIntentId ? { save_intent_id: saveIntentId } : {}) })
      return { items: data.items, revision: data.revision, checks: data.checks }
    },
    // 仅生成未落库候选；调用方需要创建用例集并保存候选后才可显示创建成功。
    async generateCases(payload: CaseGenerateInput & { source_doc_id?: string }, options?: CaseGenerateOptions): Promise<CaseGenerateResult> {
      if (getDataMode() === 'mock') {
        const mockJobId = `mock-ai-job-${Date.now()}`
        options?.onQueued?.(mockJobId)
        options?.onUpdate?.({
          job_id: mockJobId,
          kind: 'generate',
          status: 'running',
          request: { source_text: payload.source_text.slice(0, 20_000), max_count: payload.max_count, strategy_weights: payload.strategy_weights },
        })
        const result = await casesMock.generateCases(payload)
        options?.onUpdate?.({
          job_id: mockJobId,
          kind: 'generate',
          status: 'succeeded',
          request: { source_text: payload.source_text.slice(0, 20_000), max_count: payload.max_count, strategy_weights: payload.strategy_weights },
          result: { items: result.items, checks: result.checks, source_truncated: result.sourceTruncated, dropped: result.dropped },
        })
        return result
      }
      // 入队后由 Worker 生成。客户端继续等到结果，但每次请求都很短。
      const posted = await http.post('/api/case-sets/ai-generate', payload, { timeout: 20000, signal: options?.signal })
      const queued = isQueuedCaseAiJob(posted.data)
      if (queued) options?.onQueued?.(posted.data.job_id)
      const data = queued
        ? await waitCaseAiJob(posted.data.job_id, CASE_AI_WAIT_MS, {
          signal: options?.signal,
          onUpdate: options?.onUpdate,
          pollIntervalMs: options?.pollIntervalMs,
        })
        : posted.data
      const items: TestCase[] = Array.isArray(data) ? data : data.items || []
      return {
        items,
        jobId: queued ? posted.data.job_id : undefined,
        checks: Array.isArray(data?.checks) ? data.checks : [],
        sourceTruncated: Boolean(data?.source_truncated),
        generationScope: data?.generation_scope,
        dropped: data?.dropped || { dropped_unknown_strategy: 0, dropped_over_quota: 0 },
      }
    },
    /** 明确恢复指定后台作业；只等待终态，不自动重试或取消。 */
    async waitAiJob(jobId: string, options: CaseAiWaitOptions = {}): Promise<any> {
      if (getDataMode() === 'mock') {
        const result = await casesMock.generateCases({
          source_text: 'mock', max_count: 1, strategy_weights: { positive: 100 },
        })
        const detail: CaseAiJobDetail = {
          job_id: jobId,
          kind: 'generate',
          status: 'succeeded',
          request: {},
          result: { items: result.items, checks: result.checks, source_truncated: result.sourceTruncated, dropped: result.dropped },
        }
        options.onUpdate?.(detail)
        return detail.result
      }
      return waitCaseAiJob(jobId, CASE_AI_WAIT_MS, options)
    },
    /** 来源准备仅解析已有正文与规则候选，不调用模型或写入需求基线。 */
    async prepareCompareSource(payload: { source_text?: string; source_doc_id?: string }, signal?: AbortSignal): Promise<CaseCompareSourceResult> {
      if (getDataMode() === 'mock') return casesMock.prepareCompareSource(payload)
      const { data } = await http.post('/api/case-sets/compare-source', payload, { timeout: 30000, signal })
      return data
    },
    // 同一需求并行交给两个模型。退出页面仅停止客户端等待，不取消后台作业。
    async compareCases(payload: CaseCompareInput, options?: { signal?: AbortSignal; onQueued?: (jobId: string) => void }): Promise<CaseCompareResult> {
      if (getDataMode() === 'mock') return casesMock.compareCases(payload)
      const posted = await http.post('/api/case-sets/ai-compare', payload, { timeout: 20000, signal: options?.signal })
      const queued = isQueuedCaseAiJob(posted.data)
      if (queued) options?.onQueued?.(posted.data.job_id)
      const data = queued
        ? await waitCaseAiJob(posted.data.job_id, CASE_AI_WAIT_MS, { signal: options?.signal })
        : posted.data
      return {
        jobId: isQueuedCaseAiJob(posted.data) ? posted.data.job_id : undefined,
        sourceTruncated: Boolean(data?.source_truncated),
        runs: Array.isArray(data?.runs) ? data.runs : [],
        comparison: data?.comparison || { winner: null, summary: '', scores: [], shared_points: [], only_a: [], only_b: [] },
        snapshot: data?.snapshot,
      }
    },
    /** 对已落库的用例集做 AI 评审：四维打分 + 问题清单，结果同时写入 checks。 */
    async reviewSet(
      id: string,
      payload?: { source_doc_id?: string; source_text?: string; source_baseline_id?: string },
    ): Promise<{
      verdict: 'pass' | 'needs_fix' | 'reject'
      score: number
      dimensions: Record<string, { score: number; note: string }>
      issues: Array<{ case: string; type: string; detail: string; fix: string }>
      summary: string
      case_count: number
      reviewed_at: string
      source_truncated: boolean
      source_kind?: string
      revision: number
    }> {
      if (getDataMode() === 'mock') return casesMock.reviewSet()
      const posted = await http.post(`/api/case-sets/${id}/ai-review`, payload || {}, { timeout: 20000 })
      if (posted.data?.status === 'in_progress' && !posted.data?.job_id) {
        throw new ApiError('此修订已有成员正在评审，请稍后查看结果。', ErrorCode.CONCURRENCY, 409)
      }
      const data = isQueuedCaseAiJob(posted.data) ? await waitCaseAiJob(posted.data.job_id, 180000) : posted.data
      return data
    },
    // 契约 POST /api/case-sets/ai-coverage：需求覆盖自检，独立请求，不改变候选内容。
    async checkCoverage(payload: {
      source_text: string
      source_doc_id?: string
      cases: Array<{ name: string; strategy?: string; module?: string; feature_point?: string }>
    }): Promise<CaseCoverageResult> {
      if (getDataMode() === 'mock') return casesMock.checkCoverage(payload)
      const { data } = await http.post('/api/case-sets/ai-coverage', payload, { timeout: SYNC_MODEL_TIMEOUT_MS })
      const parsed = parseCoverageResult(data)
      if (!parsed) {
        throw new ApiError('覆盖检查返回内容无法识别，请重试', ErrorCode.UPSTREAM, 502)
      }
      return parsed
    },
    // 契约 POST /api/case-sets/{id}/ai-fill：行级 AI 补全，仅返回未落库候选，需随“保存修改”写入。
    async aiFillCases(id: string, payload: { case_ids: string[]; instruction?: string; fields?: string[] }): Promise<Array<Partial<TestCase> & { id: string }>> {
      if (getDataMode() === 'mock') return casesMock.aiFillCases(id, payload)
      const { data } = await http.post(`/api/case-sets/${id}/ai-fill`, payload, { timeout: SYNC_MODEL_TIMEOUT_MS })
      return Array.isArray(data) ? data : data.items || []
    },
    async confirmSet(id: string, payload: { ok: boolean; expected_revision: number; p0_waiver_reason?: string }): Promise<void> {
      if (getDataMode() === 'mock') return casesMock.confirmSet(id, payload)
      await http.post(`/api/case-sets/${id}/confirm`, payload)
    },
    /** 删除用例集：服务端软删，列表与详情不再返回，历史版本仍可追溯。 */
    async removeSet(id: string): Promise<void> {
      if (getDataMode() === 'mock') return casesMock.removeSet(id)
      await http.delete(`/api/case-sets/${id}`)
    },
    async cancelSet(id: string, expectedRevision: number, reason?: string): Promise<void> {
      if (getDataMode() === 'mock') return casesMock.cancelSet(id, expectedRevision)
      await http.post(`/api/case-sets/${id}/cancel`, { reason, expected_revision: expectedRevision })
    },
    async mapCases(id: string, payload: { target: 'dataset' | 'gold_qa'; target_id: string; case_ids: string[] }): Promise<void> {
      if (getDataMode() === 'mock') return casesMock.mapCases(id, payload)
      await http.post(`/api/case-sets/${id}/map`, payload)
    },
    // 导出由服务端生成，前端仅负责触发文件下载。
    async exportSet(id: string, fmt: 'xlsx' | 'xmind'): Promise<Blob> {
      if (getDataMode() === 'mock') return casesMock.exportSet(id, fmt)
      const { data } = await http.get(`/api/case-sets/${id}/export`, { params: { fmt }, responseType: 'blob' })
      return data
    },
    async downloadImportTemplate(): Promise<Blob> {
      if (getDataMode() === 'mock') return casesMock.downloadImportTemplate()
      const { data } = await http.get('/api/case-sets/import-template', { responseType: 'blob' })
      return data
    },
    async importExcel(id: string, file: File, mode: 'append' | 'replace', expectedRevision: number): Promise<CaseImportResult> {
      if (getDataMode() === 'mock') return casesMock.importExcel(id, file, mode, expectedRevision)
      const formData = new FormData()
      formData.append('file', file)
      const { data } = await http.post(`/api/case-sets/${id}/import`, formData, { params: { mode, expected_revision: expectedRevision } })
      return data
    },
    async importExcelAsNew(name: string, file: File, folderId?: string): Promise<CaseImportResult & { case_set_id: string }> {
      if (getDataMode() === 'mock') return casesMock.importExcelAsNew(name, file, folderId)
      const formData = new FormData()
      formData.append('file', file)
      formData.append('name', name)
      if (folderId) formData.append('folder_id', folderId)
      const { data } = await http.post('/api/case-sets/import', formData)
      return data
    },
    async listFolders(): Promise<CaseFolder[]> {
      if (getDataMode() === 'mock') return casesMock.listFolders()
      const { data } = await http.get('/api/case-folders')
      return Array.isArray(data) ? data : data.items || []
    },
    async createFolder(payload: { name: string; parent_id?: string | null }): Promise<CaseFolder> {
      if (getDataMode() === 'mock') return casesMock.createFolder(payload)
      const { data } = await http.post('/api/case-folders', payload)
      return data
    },
    async updateFolder(id: string, payload: { name?: string }): Promise<CaseFolder> {
      if (getDataMode() === 'mock') return casesMock.updateFolder(id, payload)
      const { data } = await http.put(`/api/case-folders/${id}`, payload)
      return data
    },
    async deleteFolder(id: string): Promise<void> {
      if (getDataMode() === 'mock') return casesMock.deleteFolder(id)
      await http.delete(`/api/case-folders/${id}`)
    },
  },

  // 6.9 Token 用量中心（N-10）
  usage: {
    async syncPricing(): Promise<{ ok: boolean; provider_count: number; model_count: number; synced_at: string }> {
      if (getDataMode() === 'mock') {
        return { ok: true, provider_count: 0, model_count: 0, synced_at: new Date().toISOString() }
      }
      const { data } = await http.post('/api/usage/pricing/sync', null, { timeout: PROFILE_TIMEOUT_MS })
      return data
    },
    async summary(days = 30): Promise<UsageSummary> {
      if (getDataMode() === 'mock') {
        return {
          days,
          scope: 'self',
          generated_at: new Date().toISOString(),
          calls: 0,
          sessions: 0,
          users: 0,
          prompt_tokens: 0,
          completion_tokens: 0,
          total_tokens: 0,
          estimated_cost_usd: null,
          priced_tokens: 0,
          unpriced_tokens: 0,
          pricing_source: null,
          pricing_synced_at: null,
          truncated: false,
          series: [],
          by_model: [],
          by_user: [],
          recent: [],
        }
      }
      const { data } = await http.get('/api/usage/summary', { params: { days } })
      return data
    },
  },

  // 6.10 团队负责人工作台（只读；权限由服务端校验）
  owner: {
    async overview(): Promise<OwnerOverview> {
      if (getDataMode() === 'mock') {
        const zero = { generated: 0, confirmed: 0, confirmed_ratio: 0, truncated: false }
        const usage = { calls: 0, prompt_tokens: 0, completion_tokens: 0, total_tokens: 0, truncated: false }
        return {
          generated_at: new Date().toISOString(),
          pending_case_sets: 0,
          expired_case_sets: 0,
          pending_reviews: 0,
          unassigned_reviews: 0,
          outstanding_reviews: 0,
          casegen: { '7d': { ...zero }, '30d': { ...zero } },
          usage: { '7d': { ...usage }, '30d': { ...usage } },
          members: { active: mockStore.users.filter(u => !u.disabled).length, disabled: mockStore.users.filter(u => u.disabled).length, total: mockStore.users.length },
          truncated: false,
        }
      }
      const { data } = await http.get('/api/owner/overview')
      return data
    },
    async pendingCaseSets(params?: { offset?: number; limit?: number; created_by?: string; review_state?: string; q?: string; include_expired?: boolean }): Promise<OwnerPendingPage> {
      if (getDataMode() === 'mock') {
        return { items: [], total: 0, offset: params?.offset || 0, limit: params?.limit || 50, truncated: false }
      }
      const { data } = await http.get('/api/owner/pending-case-sets', { params })
      return data
    },
    async reviewRequests(params?: { status?: string; unassigned?: boolean; offset?: number; limit?: number }): Promise<OwnerReviewRequestPage> {
      if (getDataMode() === 'mock') {
        return { items: [], total: 0, offset: params?.offset || 0, limit: params?.limit || 50, truncated: false }
      }
      const { data } = await http.get('/api/owner/review-requests', { params })
      return data
    },
  },

  // 7.0 历史轨迹（N-09）
  traces: {
    async turns(sessionId: string, limit = 20): Promise<TraceTurn[]> {
      if (getDataMode() === 'mock') return []
      const { data } = await http.get(`/api/sessions/${sessionId}/trace/turns`, { params: { limit } })
      return Array.isArray(data) ? data : []
    },
    async turn(sessionId: string, turn: number): Promise<TraceTurnDetail> {
      if (getDataMode() === 'mock') {
        return { turn, summary: { turn, status: '', event_count: 0, tool_calls: 0, model_attempts: 0, prompt_tokens: 0, completion_tokens: 0, total_tokens: 0 }, events: [] }
      }
      const { data } = await http.get(`/api/sessions/${sessionId}/trace/turns/${turn}`)
      return data
    },
  },

  // 7.1 站内通知（N-08）
  notifications: {
    async list(params: { unread?: boolean; offset?: number; limit?: number } = {}): Promise<NotificationList> {
      if (getDataMode() === 'mock') return { items: [], total: 0, unread: 0, offset: 0, limit: 20 }
      const { data } = await http.get('/api/notifications', { params })
      return data
    },
    async unreadCount(): Promise<number> {
      if (getDataMode() === 'mock') return 0
      const { data } = await http.get('/api/notifications/unread-count')
      return Number(data?.unread || 0)
    },
    async markRead(id: string): Promise<number> {
      if (getDataMode() === 'mock') return 0
      const { data } = await http.post(`/api/notifications/${id}/read`)
      return Number(data?.unread || 0)
    },
    async markAllRead(): Promise<number> {
      if (getDataMode() === 'mock') return 0
      const { data } = await http.post('/api/notifications/read-all')
      return Number(data?.unread || 0)
    },
  },

  // 7.2 用例资产库（N-05）
  caseAssets: {
    async list(params: { q?: string; module?: string; strategy?: string; priority?: string; tag?: string; offset?: number; limit?: number } = {}): Promise<CaseAssetList> {
      if (getDataMode() === 'mock') return { items: [], total: 0, offset: 0, limit: 20 }
      const { data } = await http.get('/api/case-assets', { params })
      return data
    },
    async get(id: string): Promise<CaseAsset> {
      if (getDataMode() === 'mock') throw new ApiError('Mock 模式不支持用例资产', ErrorCode.NOT_FOUND, 404)
      const { data } = await http.get(`/api/case-assets/${id}`)
      return data
    },
    async updateTags(id: string, tags: string[]): Promise<CaseAsset> {
      if (getDataMode() === 'mock') throw new ApiError('Mock 模式不支持用例资产', ErrorCode.VALIDATION, 400)
      const { data } = await http.put(`/api/case-assets/${id}/tags`, { tags })
      return data
    },
    async similar(payload: { name: string; expected?: string; steps?: string; limit?: number }): Promise<CaseAssetSimilarItem[]> {
      if (getDataMode() === 'mock') return []
      const { data } = await http.post('/api/case-assets/similar', payload)
      return data.items || []
    },
    async stats(): Promise<CaseAssetStats> {
      if (getDataMode() === 'mock') return { total: 0, source_sets: 0, modules: [], tags: [] }
      const { data } = await http.get('/api/case-assets/stats')
      return data
    },
    async backfill(): Promise<CaseAssetBackfill> {
      if (getDataMode() === 'mock') throw new ApiError('Mock 模式不支持资产回填', ErrorCode.VALIDATION, 400)
      const { data } = await http.post('/api/case-assets/backfill')
      return data
    },
  },

  // 7.3 用例生成质量看板（N-03）
  metrics: {
    async casegen(days = 30): Promise<CasegenMetrics> {
      if (getDataMode() === 'mock') {
        return {
          days,
          generated_at: new Date().toISOString(),
          total_runs: 0,
          succeeded_runs: 0,
          failed_runs: 0,
          cancelled_runs: 0,
          awaiting_runs: 0,
          success_rate: 0,
          total_generated: 0,
          total_confirmed: 0,
          adoption_rate: 0,
          ai_scored_runs: 0,
          avg_ai_score: null,
          review_approved: 0,
          series: [],
          by_model: [],
          by_status: [],
          modules: [],
          recent: [],
        }
      }
      const { data } = await http.get('/api/metrics/casegen', { params: { days } })
      return data
    },
  },

  // 7.3.1 外部试点反馈（成员仅读写本人，管理员聚合走独立权限）
  pilot: {
    async myFeedback(): Promise<PilotFeedback | null> {
      if (getDataMode() === 'mock') return mockPilotFeedback
      const { data } = await http.get('/api/pilot/feedback/mine')
      return data
    },
    async saveFeedback(payload: PilotFeedbackInput): Promise<PilotFeedback> {
      if (getDataMode() === 'mock') {
        const now = new Date().toISOString()
        mockPilotFeedback = {
          id: mockPilotFeedback?.id || `mock-pilot-${Date.now()}`,
          user_id: mockPilotFeedback?.user_id || 'mock-user',
          username: mockPilotFeedback?.username || '示例成员',
          ...payload,
          created_at: mockPilotFeedback?.created_at || now,
          updated_at: now,
        }
        return mockPilotFeedback
      }
      const { data } = await http.post('/api/pilot/feedback', payload)
      return data
    },
    async feedbackSummary(): Promise<PilotFeedbackSummary> {
      if (getDataMode() === 'mock') {
        const row = mockPilotFeedback
        return {
          total: row ? 1 : 0,
          average_rating: row ? row.overall_rating : null,
          independent_completion_rate: row ? (row.completed_without_help ? 1 : 0) : null,
          recommend_rate: row ? (row.would_recommend ? 1 : 0) : null,
          average_minutes: row ? row.minutes_spent : null,
          by_valuable: ['generation', 'review', 'traceability', 'export', 'setup', 'other'].map(value => ({
            value: value as PilotFeedback['most_valuable'],
            count: row?.most_valuable === value ? 1 : 0,
          })),
          recent: row ? [row] : [],
        }
      }
      const { data } = await http.get('/api/pilot/feedback/summary')
      return data
    },
  },

  // 7.4 用例评审工作流与版本历史（N-02）
  caseReviews: {
    async get(setId: string): Promise<CaseReviewWorkspace> {
      if (getDataMode() === 'mock') {
        return {
          case_set_id: setId,
          revision: 0,
          review_state: 'draft',
          review_assignee_name: '',
          active_request: null,
          outstanding_requests: [],
          comments: [],
          ai_runs: [],
          versions: [],
        }
      }
      const { data } = await http.get(`/api/case-sets/${setId}/review`)
      return data
    },
    async createRequest(setId: string, payload: { assignee_id?: string; due_at?: string; note?: string; expected_revision: number }): Promise<CaseReviewWorkspace> {
      if (getDataMode() === 'mock') throw new ApiError('Mock 模式不支持人工评审', ErrorCode.VALIDATION, 400)
      const { data } = await http.post(`/api/case-sets/${setId}/review-requests`, payload)
      return data
    },
    async decide(setId: string, requestId: string, payload: { decision: 'approved' | 'changes_requested'; note?: string; expected_revision: number }): Promise<CaseReviewWorkspace> {
      if (getDataMode() === 'mock') throw new ApiError('Mock 模式不支持人工评审', ErrorCode.VALIDATION, 400)
      const { data } = await http.post(`/api/case-sets/${setId}/review-requests/${requestId}/decision`, payload)
      return data
    },
    async reassign(setId: string, requestId: string, payload: { assignee_id: string; expected_revision: number }): Promise<CaseReviewWorkspace> {
      if (getDataMode() === 'mock') throw new ApiError('Mock 模式不支持改派评审', ErrorCode.VALIDATION, 400)
      const { data } = await http.post(`/api/case-sets/${setId}/review-requests/${requestId}/reassign`, payload)
      return data
    },
    async requestDiff(setId: string, requestId: string): Promise<CaseReviewRequestDiff> {
      const { data } = await http.get(`/api/case-sets/${setId}/review-requests/${requestId}/diff`)
      return data
    },
    async withdraw(setId: string, requestId: string, reason: string, expectedRevision: number): Promise<CaseReviewWorkspace> {
      const { data } = await http.post(`/api/case-sets/${setId}/review-requests/${requestId}/withdraw`, {
        reason, expected_revision: expectedRevision,
      })
      return data
    },
    async addComment(setId: string, payload: { body: string; case_item_id?: string }): Promise<CaseReviewWorkspace> {
      if (getDataMode() === 'mock') throw new ApiError('Mock 模式不支持评审评论', ErrorCode.VALIDATION, 400)
      const { data } = await http.post(`/api/case-sets/${setId}/comments`, payload)
      return data
    },
    async aiRuns(setId: string): Promise<CaseReviewRun[]> {
      if (getDataMode() === 'mock') return []
      const { data } = await http.get(`/api/case-sets/${setId}/ai-reviews`)
      return Array.isArray(data) ? data : []
    },
    async versions(setId: string): Promise<CaseSetVersion[]> {
      if (getDataMode() === 'mock') return []
      const { data } = await http.get(`/api/case-sets/${setId}/versions`)
      return Array.isArray(data) ? data : []
    },
    async createVersion(setId: string, reason = ''): Promise<CaseSetVersion> {
      if (getDataMode() === 'mock') throw new ApiError('Mock 模式不支持版本快照', ErrorCode.VALIDATION, 400)
      const { data } = await http.post(`/api/case-sets/${setId}/versions`, { reason })
      return data
    },
    async diff(setId: string, version: number, baseVersion?: number): Promise<CaseVersionDiff> {
      if (getDataMode() === 'mock') throw new ApiError('Mock 模式不支持版本对比', ErrorCode.VALIDATION, 400)
      const { data } = await http.get(`/api/case-sets/${setId}/versions/${version}/diff`, {
        params: baseVersion ? { base_version: baseVersion } : {},
      })
      return data
    },
    async restore(setId: string, version: number): Promise<CaseVersionRestore> {
      if (getDataMode() === 'mock') throw new ApiError('Mock 模式不支持版本回滚', ErrorCode.VALIDATION, 400)
      const { data } = await http.post(`/api/case-sets/${setId}/versions/${version}/restore`)
      return data
    },
  },

  // 7.5 需求基线与用例覆盖（N-01）
  requirements: {
    async listBaselines(): Promise<RequirementBaseline[]> {
      if (getDataMode() === 'mock') return requirementsMock.listBaselines()
      const { data } = await http.get('/api/requirement-baselines')
      return Array.isArray(data) ? data : []
    },
    async createBaseline(payload: { name: string; source_text: string; source_kind?: 'text' | 'file'; source_name?: string }): Promise<RequirementBaselineDetail> {
      if (getDataMode() === 'mock') return requirementsMock.createBaseline(payload)
      const { data } = await http.post('/api/requirement-baselines', payload)
      return data
    },
    async getBaseline(id: string): Promise<RequirementBaselineDetail> {
      if (getDataMode() === 'mock') return requirementsMock.getBaseline(id)
      const { data } = await http.get(`/api/requirement-baselines/${id}`)
      return data
    },
    async updateItem(baselineId: string, itemId: string, payload: Partial<Pick<RequirementItem, 'title' | 'description' | 'priority' | 'module'>>): Promise<RequirementItem> {
      if (getDataMode() === 'mock') {
        const baseline = requirementsMock.getBaseline(baselineId)
        const item = baseline.requirements.find((row) => row.id === itemId)
        if (!item) throw new ApiError('需求条目不存在', ErrorCode.NOT_FOUND, 404)
        Object.assign(item, payload)
        return item
      }
      const { data } = await http.put(`/api/requirement-baselines/${baselineId}/requirements/${itemId}`, payload)
      return data
    },
    async confirmBaseline(id: string): Promise<RequirementBaselineDetail> {
      if (getDataMode() === 'mock') return requirementsMock.confirmBaseline(id)
      const { data } = await http.post(`/api/requirement-baselines/${id}/confirm`)
      return data
    },
    async createVersion(baseId: string, payload: { name: string; source_text: string; source_kind?: 'text' | 'file'; source_name?: string }): Promise<RequirementBaselineDetail> {
      if (getDataMode() === 'mock') return requirementsMock.createVersion(baseId, payload)
      const { data } = await http.post(`/api/requirement-baselines/${baseId}/versions`, payload)
      return data
    },
    async diff(targetId: string, baseId?: string): Promise<RequirementDiff> {
      if (getDataMode() === 'mock') return requirementsMock.diff(targetId, baseId)
      const { data } = await http.get(`/api/requirement-baselines/${targetId}/diff`, {
        params: baseId ? { base_id: baseId } : {},
      })
      return data
    },
    async impact(targetId: string, baseId?: string): Promise<RequirementImpact> {
      if (getDataMode() === 'mock') return requirementsMock.impact(targetId, baseId)
      const { data } = await http.get(`/api/requirement-baselines/${targetId}/impact`, {
        params: baseId ? { base_id: baseId } : {},
      })
      return data
    },
    async bind(caseSetId: string, baselineId: string): Promise<CaseCoverage> {
      if (getDataMode() === 'mock') return requirementsMock.bind(caseSetId, baselineId) as CaseCoverage
      const { data } = await http.post(`/api/case-sets/${caseSetId}/requirement-baseline`, { baseline_id: baselineId })
      return data
    },
    async coverage(caseSetId: string): Promise<CaseCoverage> {
      if (getDataMode() === 'mock') {
        const caseSet = mockStore.caseSets.find((item) => item.id === caseSetId)
        if (!caseSet?.requirement_baseline_id) throw new ApiError('用例集尚未绑定需求基线', ErrorCode.VALIDATION, 400)
        return requirementsMock.coverage(caseSetId, caseSet.requirement_baseline_id)
      }
      const { data } = await http.get(`/api/case-sets/${caseSetId}/coverage`)
      return data
    },
    async autoLink(caseSetId: string, baselineId: string, threshold = 0.34): Promise<RequirementAutoLinkResult> {
      if (getDataMode() === 'mock') {
        void threshold
        return requirementsMock.autoLink(caseSetId, baselineId)
      }
      const { data } = await http.post(`/api/case-sets/${caseSetId}/requirements/auto-link`, { baseline_id: baselineId, threshold })
      return data
    },
    async link(caseSetId: string, baselineId: string, links: Array<{ case_item_id: string; requirement_ids: string[] }>, expectedRevision: number, reverifyOnly = false): Promise<void> {
      if (getDataMode() === 'mock') {
        const caseSet = mockStore.caseSets.find((item) => item.id === caseSetId)
        if (!caseSet) throw new ApiError('用例集不存在', ErrorCode.NOT_FOUND, 404)
        if (caseSet.revision !== expectedRevision) throw new ApiError('用例正文已变更', ErrorCode.CONCURRENCY, 409)
        if (!reverifyOnly) requirementsMock.link(caseSetId, baselineId, links)
        return
      }
      await http.post(`/api/case-sets/${caseSetId}/requirements/link`, {
        baseline_id: baselineId, links, expected_revision: expectedRevision, reverify_only: reverifyOnly,
      })
    },
  },

  // 7.6 全局搜索（N-07 MVP）
  search: {
    async query(q: string, limit = 5): Promise<GlobalSearchResult> {
      const term = q.trim()
      if (!term) return { query: '', groups: [] }
      if (getDataMode() === 'mock') return { query: term, groups: [] }
      const { data } = await http.get('/api/search', { params: { q: term, limit } })
      return data
    },
  },

  // 8. 知识库与 RAG
  kb: {
    async list(signal?: AbortSignal): Promise<KnowledgeBase[]> {
      if (getDataMode() === 'mock') return kbMock.list()
      const { data } = await http.get('/api/kb', { signal })
      return kbCatalog(data)
    },
    async get(id: string): Promise<KnowledgeBase> {
      if (getDataMode() === 'mock') return kbMock.get(id)
      const { data } = await http.get(`/api/kb/${id}`)
      return data
    },
    async create(payload: { name: string; kind: 'lightrag' | 'external_chat'; profile_id?: string }): Promise<KnowledgeBase> {
      if (getDataMode() === 'mock') return kbMock.create(payload)
      const { data } = await http.post('/api/kb', payload)
      return data
    },
    async update(id: string, payload: Partial<KnowledgeBase>): Promise<KnowledgeBase> {
      if (getDataMode() === 'mock') return kbMock.update(id, payload)
      const { data } = await http.put(`/api/kb/${id}`, payload)
      return data
    },
    async delete(id: string): Promise<void> {
      if (getDataMode() === 'mock') return kbMock.delete(id)
      await http.delete(`/api/kb/${id}`)
    },
    async listDocs(id: string, signal?: AbortSignal): Promise<KbDocument[]> {
      if (getDataMode() === 'mock') return kbMock.listDocs(id)
      const { data } = await http.get(`/api/kb/${id}/documents`, { signal })
      return kbDocuments(data)
    },
    async uploadDoc(id: string, file: File): Promise<KbDocument> {
      if (getDataMode() === 'mock') return kbMock.uploadDoc(id, file)
      const formData = new FormData()
      formData.append('file', file)
      const { data } = await http.post(`/api/kb/${id}/documents`, formData, {
        headers: { 'Content-Type': 'multipart/form-data' },
        timeout: UPLOAD_TIMEOUT_MS,
      })
      return kbDocuments([data])[0]
    },
    async deleteDoc(id: string, docId: string): Promise<void> {
      if (getDataMode() === 'mock') return kbMock.deleteDoc(id, docId)
      await http.delete(`/api/kb/${id}/documents/${docId}`)
    },
    // 读取服务端按当前切块参数生成的预览，浏览器不自行伪造切块文本。
    async getDocChunks(id: string, docId: string, params: { chunk_size: number; overlap: number }, signal?: AbortSignal): Promise<KbChunk[]> {
      if (getDataMode() === 'mock') return kbMock.getDocChunks(id, docId, params)
      const { data } = await http.get(`/api/kb/${id}/documents/${docId}/chunks`, { params, signal })
      return kbChunks(data)
    },
    async query(id: string, queryPayload: { query: string; mode?: string; k?: number }, signal?: AbortSignal): Promise<KbQueryResult> {
      if (getDataMode() === 'mock') return kbMock.query(id, queryPayload)
      const { data } = await http.post(`/api/kb/${id}/query`, queryPayload, { signal })
      return kbQueryResult(data)
    },
    // 读取实体关系子图；后端按知识库过滤，空数组表示尚未抽出实体。
    async getGraph(id: string, limit = 150, signal?: AbortSignal): Promise<KbGraph> {
      if (getDataMode() === 'mock') return kbMock.getGraph(id)
      const { data } = await http.get(`/api/kb/${id}/graph`, { params: { limit }, signal })
      return kbGraph(data, id)
    },
    async generateGoldQA(id: string, maxCount = 8): Promise<{ items: GoldQaDraft[]; source_truncated: boolean }> {
      const { data } = await http.post(`/api/kb/${id}/gold-qa/ai-generate`, { max_count: maxCount }, { timeout: SYNC_MODEL_TIMEOUT_MS })
      return data
    },
    async getGoldQA(id: string, signal?: AbortSignal): Promise<GoldQA[]> {
      if (getDataMode() === 'mock') return kbMock.getGoldQA(id)
      const { data } = await http.get(`/api/kb/${id}/gold-qa`, { signal })
      return kbGoldQas(data, id)
    },
    async uploadGoldQA(id: string, file: File, name: string): Promise<GoldQA> {
      if (getDataMode() === 'mock') return kbMock.uploadGoldQA(id, file, name)
      const formData = new FormData()
      formData.append('file', file)
      formData.append('name', name)
      const { data } = await http.post(`/api/kb/${id}/gold-qa`, formData, {
        headers: { 'Content-Type': 'multipart/form-data' },
        timeout: UPLOAD_TIMEOUT_MS,
      })
      return data
    },
  },

  // 9. 报告管理
  reports: {
    async list(params: { offset?: number; limit?: number; kind?: string; task_id?: string } = {}): Promise<{ items: ReportListItem[]; total: number }> {
      if (getDataMode() === 'mock') {
        const rows = Object.values(mockStore.reports)
          .filter(row => (!params.kind || row.kind === params.kind) && (!params.task_id || row.task_id === params.task_id))
          .sort((a, b) => b.created_at.localeCompare(a.created_at))
        const offset = params.offset || 0
        return { items: rows.slice(offset, offset + (params.limit || 20)), total: rows.length }
      }
      const { data } = await http.get('/api/reports', { params })
      return data
    },
    // 重载签名：默认返回报告 JSON；传 fmt='md' 时返回服务端渲染的 Markdown 纯文本
    get: reportsGet,
    async share(id: string, expireDays: number = 7): Promise<{ token: string; share_url: string }> {
      if (getDataMode() === 'mock') {
        const token = 'share-' + Math.random().toString(36).substring(2, 10)
        return { token, share_url: `${window.location.origin}/reports/${encodeURIComponent(id)}?share=${token}` }
      }
      const { data } = await http.post(`/api/reports/${encodeURIComponent(id)}/share`, { expire_days: expireDays })
      return { token: data.token, share_url: `${window.location.origin}/reports/${encodeURIComponent(id)}?share=${data.token}` }
    },
    async freezeBaseline(id: string): Promise<void> {
      if (getDataMode() === 'mock') return
      await http.post(`/api/reports/${encodeURIComponent(id)}/baseline`)
    },
    // 逐题样本比对（模型对比页用）：按行聚合各 profile 预测
    async samples(id: string, params: { filter?: 'all' | 'diff' | 'fail'; offset?: number; limit?: number } = {}): Promise<{ items: CompareSampleRow[]; total: number }> {
      if (getDataMode() === 'mock') return { items: [], total: 0 }
      const { data } = await http.get(`/api/reports/${encodeURIComponent(id)}/samples`, { params: { ...params, share: currentShareToken() } })
      return data
    },
  },

  // 10. 管理员设置
  admin: {
    async getSettings(): Promise<AdminSettings> {
      if (getDataMode() === 'mock') return adminMock.getSettings()
      try {
        const { data } = await http.get('/api/admin/settings')
        return data
      } catch (e) {
        // live 请求失败后在 mock 模式下回退本地设置；实时模式继续抛出。
        if (getDataMode() === 'mock') return adminMock.getSettings()
        throw e
      }
    },
    async updateSettings(payload: Partial<AdminSettings>): Promise<AdminSettings> {
      if (getDataMode() === 'mock') return adminMock.updateSettings(payload)
      const { data } = await http.put('/api/admin/settings', payload)
      return data
    },
    /** 平台合规审计。账号页时间线只取最近一页，不在浏览器补造示例事件。 */
    async listAuditLogs(params: { from?: string; to?: string; offset?: number; limit?: number } = {}): Promise<AuditLogPage> {
      if (getDataMode() === 'mock') return adminMock.listAuditLogs(params)
      const { data } = await http.get('/api/admin/audit-logs', { params })
      return data
    },
    /** 读取技能目录；服务端只读取每个文件的固定头部。 */
    async listAgentSkills(): Promise<AgentSkillMetadata[]> {
      if (getDataMode() === 'mock') return adminMock.listAgentSkills()
      const { data } = await http.get('/api/admin/skills')
      return Array.isArray(data) ? data : data.items || []
    },
    /** 预览已存在的单个 SKILL.md；由服务端先验证文件存在和规格。 */
    async getAgentSkill(skillId: string): Promise<AgentSkillDocument> {
      if (getDataMode() === 'mock') return adminMock.getAgentSkill(skillId)
      const { data } = await http.get(`/api/admin/skills/${encodeURIComponent(skillId)}`)
      return data
    },
    /** 保存单个技能文件，必须回传读取时取得的修订指纹。 */
    async updateAgentSkill(skillId: string, payload: { content: string; expected_revision: string }): Promise<AgentSkillDocument> {
      if (getDataMode() === 'mock') return adminMock.updateAgentSkill(skillId, payload)
      const { data } = await http.put(`/api/admin/skills/${encodeURIComponent(skillId)}`, payload)
      return data
    },
    /** 读取技能页可配置专家目录；列表不携带提示词正文。 */
    async listAgentExpertPrompts(): Promise<AgentExpertPromptMetadata[]> {
      if (getDataMode() === 'mock') return adminMock.listAgentExpertPrompts()
      const { data } = await http.get('/api/admin/experts')
      return Array.isArray(data) ? data : data.items || []
    },
    /** 预览指定专家的有效提示词与内置基线。 */
    async getAgentExpertPrompt(expertId: string): Promise<AgentExpertPromptDocument> {
      if (getDataMode() === 'mock') return adminMock.getAgentExpertPrompt(expertId)
      const { data } = await http.get(`/api/admin/experts/${encodeURIComponent(expertId)}/prompt`)
      return data
    },
    /** 保存专家有效提示词；回传读取时取得的修订指纹以避免覆盖他人配置。 */
    async updateAgentExpertPrompt(expertId: string, payload: { content: string; expected_revision: string }): Promise<AgentExpertPromptDocument> {
      if (getDataMode() === 'mock') return adminMock.updateAgentExpertPrompt(expertId, payload)
      const { data } = await http.put(`/api/admin/experts/${encodeURIComponent(expertId)}/prompt`, payload)
      return data
    },
    /** 查看某个 Agent 协议档的核心提示词和可编辑补充层。 */
    async getAgentPrompt(profileId: string): Promise<AgentPromptConfig> {
      if (getDataMode() === 'mock') return adminMock.getAgentPrompt(profileId)
      const { data } = await http.get(`/api/admin/agent-prompts/${encodeURIComponent(profileId)}`)
      return data
    },
    /** 保存某个 Agent 协议档的补充提示词，空文本会清除该覆盖层。 */
    async updateAgentPrompt(profileId: string, payload: { overlay: string }): Promise<AgentPromptConfig> {
      if (getDataMode() === 'mock') return adminMock.updateAgentPrompt(profileId, payload)
      const { data } = await http.put(`/api/admin/agent-prompts/${encodeURIComponent(profileId)}`, payload)
      return data
    },
    async getRagModels(): Promise<RagModelsConfig> {
      const { data } = await http.get('/api/admin/rag-models')
      return data
    },
    async updateRagModels(payload: Partial<RagModelsConfig>): Promise<RagModelsConfig> {
      const { data } = await http.put('/api/admin/rag-models', payload)
      return data
    },
    async checkRagModel(payload: { target: 'embedding' | 'reranker'; base_url?: string; model?: string; api_key?: string }): Promise<{ ok: boolean; latency_ms?: number; model?: string; message?: string }> {
      const { data } = await http.post('/api/admin/rag-models/check', payload)
      return data
    },
  },

  // 用户域 · 工作区（F1/G1：用户自管数据域）
  workspaces: {
    async list(params?: { include_deleted?: boolean }): Promise<UserWorkspaceList> {
      // 选择器需要完整目录；逐页读取，避免后端落实分页后丢失第 101 个工作区。
      const items: UserWorkspace[] = []
      let total: number
      do {
        const { data } = await http.get<UserWorkspaceList>('/api/workspaces', {
          params: { ...params, offset: items.length, limit: 200 },
        })
        const page = data?.items
        // 缺 items 时给出可理解的失败，避免把「data.items is not iterable」直接展示给用户。
        if (!Array.isArray(page)) {
          throw new ApiError('工作区列表读取失败', ErrorCode.UPSTREAM)
        }
        items.push(...page)
        total = typeof data?.total === 'number' ? data.total : items.length
        if (!page.length) break
      } while (items.length < total)
      return { items, total }
    },
    async create(
      name: string,
      options?: {
        kind?: 'local' | 'ssh'
        auth_type?: 'key_file' | 'password'
        ssh_host?: string
        ssh_port?: number
        ssh_user?: string
        ssh_key_name?: string
        remote_root?: string
      },
    ): Promise<UserWorkspace> {
      const { data } = await http.post('/api/workspaces', { name, ...options })
      return data
    },
    /** 浏览远程主机目录（创建远程工作区时挑选 remote_root，只列目录）。 */
    async browseSshDirs(params: {
      host: string
      user: string
      port?: number
      auth_type?: 'key_file' | 'password'
      key_name?: string
      path?: string
      /** 仅本次请求使用，不落库、不写日志。 */
      password?: string
    }): Promise<{
      host: string
      path: string
      parent: string | null
      entries: Array<{ name: string; path: string }>
    }> {
      const { data } = await http.post(
        '/api/workspaces/ssh/browse',
        {
          host: params.host,
          user: params.user,
          port: params.port ?? 22,
          auth_type: params.auth_type ?? 'key_file',
          key_name: params.key_name,
          path: params.path ?? '/',
          password: params.password,
        },
        { timeout: REMOTE_SSH_TIMEOUT_MS },
      )
      return data
    },
    /** 远程命令第一步：登记待确认请求（不执行，返回审批单与预览）。 */
    async requestRemoteExec(
      id: string,
      command: string,
      timeoutS = 60,
    ): Promise<{
      approval_id: string
      status: 'pending'
      expires_in_s: number
      preview: { host: string; root: string; command: string; timeout_s: number }
    }> {
      const { data } = await http.post(`/api/workspaces/${id}/exec`, {
        command,
        timeout_s: timeoutS,
      })
      return data
    },
    /** 远程命令第二步：确认后真正执行（一条命令只能执行一次）。 */
    async confirmRemoteExec(
      id: string,
      approvalId: string,
    ): Promise<{
      approval_id: string
      exit_code: number
      stdout: string
      stderr: string
      truncated: boolean
      host: string
      root: string
      timeout?: boolean
    }> {
      const posted = await http.post(`/api/workspaces/${id}/exec/${approvalId}/confirm`, null, { timeout: 20000 })
      if (typeof posted.data?.exit_code === 'number') return posted.data
      const timeoutMs = (Number(posted.data?.timeout_s) || 60) * 1000 + 15000
      const deadline = Date.now() + timeoutMs
      while (Date.now() < deadline) {
        const polled = await http.get(`/api/workspaces/${id}/exec/${approvalId}`, { timeout: 15000 })
        if (typeof polled.data?.exit_code === 'number' || polled.data?.status === 'succeeded') return polled.data
        if (polled.data?.status === 'failed') {
          throw new ApiError(polled.data.error?.message || '远程命令失败', ErrorCode.UPSTREAM, 502)
        }
        await new Promise((resolve) => setTimeout(resolve, 500))
      }
      throw new ApiError('远程命令仍在执行，请稍后查看', ErrorCode.TIMEOUT, 504)
    },
    /** 远程命令：拒绝执行。 */
    async rejectRemoteExec(
      id: string,
      approvalId: string,
    ): Promise<{ approval_id: string; status: string }> {
      const { data } = await http.post(`/api/workspaces/${id}/exec/${approvalId}/reject`)
      return data
    },
    async rename(id: string, name: string): Promise<UserWorkspace> {
      const { data } = await http.put(`/api/workspaces/${id}`, { name })
      return data
    },
    async remove(id: string, purge = false): Promise<{ ok: boolean; deleted?: boolean; purged?: boolean }> {
      const { data } = await http.delete(`/api/workspaces/${id}`, { params: { purge } })
      return data
    },
    async listFiles(id: string, path = ''): Promise<UserWorkspaceFileList> {
      const { data } = await http.get(`/api/workspaces/${id}/files`, {
        params: { path },
        timeout: REMOTE_SSH_TIMEOUT_MS,
      })
      return data
    },
    async createFolder(id: string, path: string, name: string): Promise<{ ok: boolean; path: string }> {
      const { data } = await http.post(
        `/api/workspaces/${id}/files`,
        { path, name },
        { timeout: REMOTE_SSH_TIMEOUT_MS },
      )
      return data
    },
    async getTree(id: string, max_depth = 5): Promise<UserWorkspaceTree> {
      const { data } = await http.get(`/api/workspaces/${id}/files/tree`, {
        params: { max_depth },
        timeout: REMOTE_SSH_TIMEOUT_MS,
      })
      return data
    },
    async getFileContent(id: string, path: string): Promise<UserWorkspaceFileContent> {
      const { data } = await http.get(`/api/workspaces/${id}/files/content`, {
        params: { path },
        timeout: REMOTE_SSH_TIMEOUT_MS,
      })
      return data
    },
    async saveFileContent(id: string, path: string, content: string): Promise<{ ok: boolean; path: string; size: number }> {
      const { data } = await http.put(
        `/api/workspaces/${id}/files/content`,
        { path, content },
        { timeout: REMOTE_SSH_TIMEOUT_MS },
      )
      return data
    },
    async createFile(id: string, path: string, name: string, content = ''): Promise<{ ok: boolean; path: string; name: string }> {
      const { data } = await http.post(
        `/api/workspaces/${id}/files/file`,
        { path, name, content },
        { timeout: REMOTE_SSH_TIMEOUT_MS },
      )
      return data
    },
    async renamePath(id: string, path: string, new_name: string): Promise<{ ok: boolean; old_path: string; new_path: string; name: string }> {
      const { data } = await http.patch(
        `/api/workspaces/${id}/files/rename`,
        { path, new_name },
        { timeout: REMOTE_SSH_TIMEOUT_MS },
      )
      return data
    },
    async deletePath(id: string, path: string): Promise<{ ok: boolean; path: string; deleted: boolean }> {
      const { data } = await http.delete(`/api/workspaces/${id}/files`, {
        params: { path },
        timeout: REMOTE_SSH_TIMEOUT_MS,
      })
      return data
    },
    async getRawBlob(id: string, path: string): Promise<Blob> {
      const res = await http.get(`/api/workspaces/${id}/files/raw`, {
        params: { path },
        responseType: 'blob',
        timeout: REMOTE_SSH_TIMEOUT_MS,
      })
      return res.data
    },
    getRawFileUrl(id: string, path: string, download = false): string {
      const q = new URLSearchParams({ path })
      if (download) q.set('download', 'true')
      return `/api/workspaces/${encodeURIComponent(id)}/files/raw?${q.toString()}`
    },
    async uploadFile(id: string, path: string, file: File): Promise<{ ok: boolean; path: string; name: string; size: number }> {
      const form = new FormData()
      form.append('file', file)
      form.append('path', path)
      const { data } = await http.post(`/api/workspaces/${id}/files/upload`, form, {
        headers: { 'Content-Type': 'multipart/form-data' },
        timeout: REMOTE_SSH_UPLOAD_TIMEOUT_MS,
      })
      return data
    },
  },

  // P1 专家协作：查询可回放状态，并允许会话创建者停止整组或单个专家。
  collaborations: {
    async list(sessionId: string): Promise<AgentCollaborationSummary[]> {
      const { data } = await http.get(`/api/sessions/${sessionId}/collaborations`)
      return Array.isArray(data) ? data : data.items || []
    },
    async get(id: string): Promise<AgentCollaborationDetail> {
      const { data } = await http.get(`/api/collaborations/${id}`)
      return data
    },
    async cancel(id: string, reason = '用户在专家协作面板停止'): Promise<{ accepted: boolean }> {
      const { data } = await http.post(`/api/collaborations/${id}/cancel`, { reason })
      return data
    },
    async cancelRun(runId: string, reason = '用户在专家协作面板停止'): Promise<{ accepted: boolean }> {
      const { data } = await http.post(`/api/agent-runs/${runId}/cancel`, { reason })
      return data
    },
  },

  // 11. 会话管理
  sessions: {
    async list(): Promise<AgentSession[]> {
      if (getDataMode() === 'mock') return mockStore.sessions
      try {
        const { data } = await http.get('/api/sessions')
        return Array.isArray(data) ? data : data.items || []
      } catch (e) {
        if (getDataMode() === 'mock') return mockStore.sessions
        throw e
      }
    },
    async create(
      title?: string,
      options: { visibility?: SessionVisibility; workspaceId?: string; scopePath?: string; permissionTier?: 'tier1' | 'tier2' | 'tier3' } = {},
    ): Promise<AgentSession> {
      const visibility = options.visibility ?? 'private'
      if (getDataMode() === 'mock') {
        const s: AgentSession = {
          id: 's-' + Date.now(),
          engine_version: 'agent_loop_v2',
          title: title || '新会话',
          owner_id: 'u-admin',
          visibility,
          workspace_id: options.workspaceId || null,
          workspace_name: null,
          scope_path: options.scopePath || null,
          permission_tier: options.permissionTier || null,
          can_manage: true,
          can_delete: true,
          created_at: new Date().toISOString(),
        }
        mockStore.sessions.unshift(s)
        return s
      }
      const { data } = await http.post('/api/sessions', {
        title: title || '新会话',
        visibility,
        workspace_id: options.workspaceId || undefined,
        scope_path: options.scopePath || undefined,
        permission_tier: options.permissionTier || undefined,
        // 会话 transport 已收敛为 AgentLoop；不允许调用方回退 legacy。
        engine_version: 'agent_loop_v2',
      })
      return data
    },
    async updateSharing(id: string, visibility: SessionVisibility): Promise<AgentSession> {
      if (getDataMode() === 'mock') {
        const session = mockStore.sessions.find((item) => item.id === id)
        if (!session) throw new ApiError('会话不存在', ErrorCode.NOT_FOUND)
        session.visibility = visibility
        return session
      }
      const { data } = await http.put(`/api/sessions/${id}/sharing`, { visibility })
      return data
    },
    async updatePermissionTier(
      id: string,
      permissionTier: 'tier1' | 'tier2' | 'tier3' | null,
    ): Promise<AgentSession> {
      if (getDataMode() === 'mock') {
        const session = mockStore.sessions.find((item) => item.id === id)
        if (!session) throw new ApiError('会话不存在', ErrorCode.NOT_FOUND)
        session.permission_tier = permissionTier
        return session
      }
      const { data } = await http.put(`/api/sessions/${id}/permission-tier`, {
        permission_tier: permissionTier,
      })
      return data
    },
    async updateTitle(id: string, title: string): Promise<AgentSession> {
      if (getDataMode() === 'mock') {
        const session = mockStore.sessions.find((item) => item.id === id)
        if (!session) throw new ApiError('会话不存在', ErrorCode.NOT_FOUND)
        session.title = title
        return session
      }
      const { data } = await http.put(`/api/sessions/${id}/title`, { title })
      return data
    },
    async remove(id: string): Promise<void> {
      if (getDataMode() === 'mock') {
        mockStore.sessions = mockStore.sessions.filter((item) => item.id !== id)
        return
      }
      await http.delete(`/api/sessions/${id}`)
    },
    async getMessages(id: string): Promise<SessionHistory> {
      if (getDataMode() === 'mock') return { messages: [], events: [] }
      const { data } = await http.get(`/api/sessions/${id}/messages`)
      return data
    },
  },
}

export default http
