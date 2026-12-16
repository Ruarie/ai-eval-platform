import { defineStore } from 'pinia'
import { api } from '../api/http.ts'
import type { AuthUser, Role } from '../api/types'
import { clearLoggingOut } from '../utils/logoutState.ts'

export type { Role }

export const useAuthStore = defineStore('auth', {
  state: () => ({
    user: null as AuthUser | null,
    loaded: false,
  }),
  getters: {
    isLoggedIn: (state) => !!state.user,
  },
  actions: {
    async fetchMe() {
      try {
        const user = await api.auth.getMe()
        this.user = user
        // 已正常读取当前用户，说明不是退出登录流程，恢复正常离开确认。
        clearLoggingOut()
      } catch {
        // 读取失败时保持原登出标记，避免登出后的 401 误复位守卫状态。
        this.user = null
      } finally {
        this.loaded = true
      }
    },
    async login(username: string, password: string, remember = true) {
      const user = await api.auth.login({ username, password, remember })
      this.user = user
      // 重新登录成功后清除登出标记，恢复普通路由守卫行为。
      clearLoggingOut()
      return user
    },
    async logout() {
      try {
        await api.auth.logout()
      } finally {
        this.user = null
      }
    },
    async changePassword(newPassword: string, oldPassword?: string) {
      await api.auth.changePassword({ old_password: oldPassword, new_password: newPassword })
    },
  },
})
