/** 三端角色（Admin / Owner / member）前端访问配置与展示文案的单一来源。 */
import type { AuthUser, Role } from '../api/types'

export type KnownRole = 'admin' | 'owner' | 'member'
export type EnforcementMode = 'off' | 'audit' | 'enforce'

export const ROLE_LABELS: Record<Role, string> = {
  admin: '管理员',
  owner: '团队负责人',
  member: '成员',
  unknown: '未知角色',
}

/** 服务端返回的任意角色值归一为白名单；未知值一律输出 unknown（fail-closed）。 */
export function normalizeRole(value: unknown): Role {
  return value === 'admin' || value === 'owner' || value === 'member' ? value : 'unknown'
}

export function isKnownRole(role: unknown): role is KnownRole {
  return role === 'admin' || role === 'owner' || role === 'member'
}

export function roleLabel(role: unknown): string {
  return ROLE_LABELS[normalizeRole(role)]
}

/** 登录后默认落地页：Admin→管理概览、Owner→团队概览、User→智能体、未知→无权页。 */
export function roleHome(role: unknown): string {
  const normalized = normalizeRole(role)
  if (normalized === 'admin') return '/admin'
  if (normalized === 'owner') return '/owner'
  if (normalized === 'member') return '/agent'
  return '/forbidden'
}

export function roleHasAccess(role: unknown, allowed?: readonly Role[] | null): boolean {
  if (!allowed || allowed.length === 0) return isKnownRole(role)
  return isKnownRole(role) && allowed.includes(role)
}

/** 未知/缺失的灰度模式按 enforce 处理，避免绕过前端门控。 */
export function enforcementMode(user?: Pick<AuthUser, 'role_enforcement_mode'> | null): EnforcementMode {
  const mode = user?.role_enforcement_mode
  return mode === 'off' || mode === 'audit' || mode === 'enforce' ? mode : 'enforce'
}

export function isRoleEnforced(user?: Pick<AuthUser, 'role_enforcement_mode'> | null): boolean {
  return enforcementMode(user) === 'enforce'
}

/** 仅用于 returnTo 与客户端导航预检的路径归属；权威判定始终在服务端。 */
export function pathAllowedForRole(path: string, role: unknown): boolean {
  const pathname = path.split(/[?#]/, 1)[0] || '/'
  const normalized = normalizeRole(role)
  if (pathname === '/forbidden') return true
  if (!isKnownRole(normalized)) return false
  if (pathname === '/admin' || pathname.startsWith('/admin/')) return normalized === 'admin'
  if (pathname === '/mcp' || pathname.startsWith('/mcp/')) return normalized === 'admin'
  if (pathname === '/owner' || pathname.startsWith('/owner/')) {
    return normalized === 'owner' || normalized === 'admin'
  }
  if (pathname === '/dispatch' || pathname.startsWith('/dispatch/')) {
    return normalized === 'owner' || normalized === 'admin'
  }
  return true
}
