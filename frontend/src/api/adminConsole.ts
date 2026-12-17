/** 管理后台：总览聚合与审计查询。 */
import http from './http.ts'
import type { RoleEnforcementReport } from './types.ts'

export interface AdminOverview {
  users: {
    total: number
    new_7d: number
    active_7d: number
    disabled: number
    by_role?: Record<'admin' | 'owner' | 'member' | 'unknown', { enabled: number; disabled: number }>
  }
  sessions: { total: number; new_7d: number; shared: number }
  tasks: { total_7d: number; by_status: Record<string, number> }
  storage: { files: number; bytes: number; kb_count: number; kb_docs: number }
  audit_24h: number
  top_actions: Record<string, number>
  recent_audit: OverviewAuditItem[]
  generated_at: string
}

export interface AuditTarget { type: string | null; id: string | null }

/** 概览里的最近审计：服务端已把操作人解析成展示名。 */
export interface OverviewAuditItem {
  id: number
  action: string
  target_type: string | null
  target_id: string | null
  user_name: string
  ip: string | null
  ts: string
}

export interface AuditEntry {
  id: number
  at?: string | null
  ts?: string | null
  actor_id?: string | null
  actor_name?: string | null
  action: string
  target?: AuditTarget | null
  target_type?: string | null
  target_id?: string | null
  ip?: string | null
  detail?: Record<string, unknown> | null
}

export interface AuditPage { items: AuditEntry[]; total: number }

export interface AuditActionOption { action: string; count: number }

/** 只使用现有服务端筛选与分页，不把页面草稿或本地过滤当成全库查询。 */
export interface AuditQuery {
  from?: string
  to?: string
  action?: string
  target_id?: string
  offset?: number
  limit?: number
}

export const adminConsole = {
  /** 后台首屏：一次拿全部计数，前端不二次聚合。 */
  async overview(): Promise<AdminOverview> {
    const { data } = await http.get<AdminOverview>('/api/admin/overview')
    return data
  },

  /** 审计查询：时间、动作与对象 ID 均由服务端过滤，避免只筛前 200 条。 */
  async audit(params: AuditQuery, options?: { signal?: AbortSignal }): Promise<AuditPage> {
    const { data } = await http.get<AuditPage>('/api/admin/audit-logs', { params, signal: options?.signal })
    return data
  },

  /** 审计筛选下拉：返回数据库里真实出现过的动作，避免硬编码漏项。 */
  async auditActions(options?: { signal?: AbortSignal }): Promise<AuditActionOption[]> {
    const { data } = await http.get<{ items: AuditActionOption[] }>('/api/admin/audit-actions', { signal: options?.signal })
    // 缺失 items 是格式异常，不用空清单掩盖读取失败；页面会独立校验与提示。
    return data.items
  },

  /** 三端角色灰度状态与拒绝聚合（仅 Admin）。 */
  async roleEnforcement(options?: { signal?: AbortSignal }): Promise<RoleEnforcementReport> {
    const { data } = await http.get<RoleEnforcementReport>('/api/admin/role-enforcement', { signal: options?.signal })
    return data
  },
}

/** Owner 审计子集：独立端点，不调用 `/api/admin/*`。 */
export const ownerConsole = {
  async audit(params: AuditQuery, options?: { signal?: AbortSignal }): Promise<AuditPage> {
    const { data } = await http.get<AuditPage>('/api/owner/audit-logs', { params, signal: options?.signal })
    return data
  },
  async auditActions(options?: { signal?: AbortSignal }): Promise<AuditActionOption[]> {
    const { data } = await http.get<{ items: AuditActionOption[] }>('/api/owner/audit-actions', {
      signal: options?.signal,
    })
    return data.items
  },
}
