import { defineStore } from 'pinia'

export type ThemeMode = 'light' | 'dark'

/** 读取本地存储；沙箱 iframe / 禁用存储的 WebView 会抛 SecurityError，主题不能因此阻断启动。 */
function readStorage(key: string): string | null {
  try {
    return localStorage.getItem(key)
  } catch {
    return null
  }
}

/** 写入本地存储；失败只影响持久化，不影响当前页面主题。 */
function writeStorage(key: string, value: string): void {
  try {
    localStorage.setItem(key, value)
  } catch {
    // 存储不可用时静默降级为会话内主题。
  }
}

/** 首次访问跟随系统配色；用户显式切换后以 localStorage 为准。 */
function initialMode(): ThemeMode {
  const stored = readStorage('data-theme')
  if (stored === 'light' || stored === 'dark') return stored
  return window.matchMedia?.('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'
}

export const useThemeStore = defineStore('theme', {
  state: () => ({
    mode: initialMode(),
    // 导航栏折叠态跨页持久化（键名对齐原型 ae_sidebar_fold）
    collapsed: readStorage('ae_sidebar_fold') === '1',
  }),
  actions: {
    apply() {
      document.documentElement.setAttribute('data-theme', this.mode)
      writeStorage('data-theme', this.mode)
    },
    toggle() {
      this.mode = this.mode === 'light' ? 'dark' : 'light'
      this.apply()
    },
    toggleCollapsed() {
      this.collapsed = !this.collapsed
      writeStorage('ae_sidebar_fold', this.collapsed ? '1' : '0')
    },
  },
})
