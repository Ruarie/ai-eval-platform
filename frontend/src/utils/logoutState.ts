/**
 * 退出登录流程的全局标记。
 *
 * 登出接口成功后若被未保存表单的路由守卫拦截，已注销的用户仍会停留在敏感页面。
 * 该助手不依赖 Pinia（未安装 Pinia 的页面夹具与路由守卫也能共用），
 * 默认值为 false，不影响普通的未保存离开确认。
 */
let loggingOut = false

/** 标记已进入退出登录流程；路由离开守卫与 beforeunload 据此直接放行。 */
export function markLoggingOut(): void {
  loggingOut = true
}

/** 登录成功或成功读取当前用户后复位标记，恢复正常离开确认。 */
export function clearLoggingOut(): void {
  loggingOut = false
}

/** 当前是否正在退出登录。 */
export function isLoggingOut(): boolean {
  return loggingOut
}
