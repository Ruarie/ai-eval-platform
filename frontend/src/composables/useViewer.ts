import { computed, getCurrentInstance } from 'vue'
import { getActivePinia } from 'pinia'
import { useAuthStore } from '../stores/auth'
import { enforcementMode, isKnownRole, isRoleEnforced, roleHasAccess } from '../utils/roleAccess'
import type { Role } from '../api/types'

/**
 * 安全读取当前登录用户与灰度模式的组合式函数。
 * 隔离单测/旧夹具可能未安装 Pinia：此时返回 user=null、enforced=false，保持旧交互不变；
 * 生产应用始终由 main.ts 安装 Pinia，按 /api/auth/me 的角色与模式判定。
 */
export function useViewer() {
  const pinia = getActivePinia()
  const auth = pinia ? useAuthStore(pinia) : null
  const available = computed(() => Boolean(auth?.user))
  const user = computed(() => auth?.user ?? null)
  const role = computed<Role | null>(() => auth?.user?.role ?? null)
  const knownRole = computed(() => isKnownRole(role.value))
  const mode = computed(() => (auth?.user ? enforcementMode(auth!.user) : 'audit'))
  const enforced = computed(() => Boolean(auth?.user) && isRoleEnforced(auth?.user))
  function hasRole(allowed?: readonly Role[] | null): boolean {
    if (!available.value) return true
    return roleHasAccess(role.value, allowed)
  }
  function isOwnerOrAdmin(): boolean {
    if (!available.value) return true
    if (!enforced.value) return true
    return role.value === 'owner' || role.value === 'admin'
  }
  function isAdmin(): boolean {
    if (!available.value) return true
    if (!enforced.value) return true
    return role.value === 'admin'
  }
  try {
    // 触发依赖收集：在组件 setup 中使用时随用户变化更新。
    if (getCurrentInstance()) void user.value
  } catch {
    /* 非组件上下文下按静态值读取。 */
  }
  return { auth, available, user, role, knownRole, mode, enforced, hasRole, isOwnerOrAdmin, isAdmin }
}
