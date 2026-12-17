/** 登录回跳只保留已登记的站内路径和无凭据业务参数。 */
const reportParams: Record<string, RegExp> = {
  kind: /^(benchmark|rag|stress|testcase)$/,
  task_id: /^[A-Za-z0-9_-]{1,128}$/,
  page: /^[1-9][0-9]{0,5}$/,
}
const routeParams: Record<string, Record<string, RegExp>> = {
  '/cases': { set_id: /^[A-Za-z0-9_-]{1,128}$/, task_id: /^[A-Za-z0-9_-]{1,128}$/,
    record_task_id: /^[A-Za-z0-9_-]{1,128}$/, view: /^records$/, history: /^1$/, generate: /^1$/ },
  '/model-compare': { job_id: /^[A-Za-z0-9_-]{1,128}$/, view: /^history$/ },
  // /agent?session_id= 来自用量中心与全局搜索；/kb?kb_id= 来自全局搜索；
  // /tasks?id= 与 /tasks?task_id= 来自旧书签与历史失败通知，路由守卫会转成生成记录深链。
  '/agent': { session_id: /^[A-Za-z0-9_-]{1,128}$/ },
  '/tasks': { id: /^[A-Za-z0-9_-]{1,128}$/, task_id: /^[A-Za-z0-9_-]{1,128}$/ },
  '/case-quality': {}, '/notifications': {}, '/case-assets': {},
  '/usage': {}, '/dispatch': {}, '/datasets': {},
  '/kb': { kb_id: /^[A-Za-z0-9_-]{1,128}$/ },
  '/workspaces': {},
  '/memories': {}, '/my-models': {}, '/reports': reportParams,
  '/mcp': {}, '/admin': {}, '/admin/audit': {}, '/admin/users': {},
  '/owner': {}, '/owner/members': {}, '/owner/audit': {}, '/forbidden': {},
  '/datasets/catalog': {},
  '/admin/profiles': { tab: /^[a-z0-9_-]{1,32}$/ },
}
/** 报告详情路径只允许安全 ID，并保留列表筛选和分享令牌白名单参数。 */
const reportDetail = {
  path: /^\/reports\/([A-Za-z0-9_-]{1,128})$/,
  params: { ...reportParams, share: /^[A-Za-z0-9_-]{1,256}$/ },
}

export function safeLoginReturn(value: unknown): string | null {
  if (typeof value !== 'string' || !value.startsWith('/') || value.startsWith('//')
      || Array.from(value).some(char => {
        const code = char.charCodeAt(0)
        return code <= 0x1f || code === 0x7f || code === 0x5c
      }) || value.length > 2048) return null
  let url: URL
  try { url = new URL(value, 'https://return.invalid') } catch { return null }
  if (url.origin !== 'https://return.invalid') return null
  const detail = reportDetail.path.exec(url.pathname)
  const allowed = routeParams[url.pathname] ?? (detail ? reportDetail.params : null)
  if (!allowed) return null
  const params = new URLSearchParams()
  for (const [key, pattern] of Object.entries(allowed)) {
    const values = url.searchParams.getAll(key)
    if (values.length === 1 && pattern.test(values[0])) params.set(key, values[0])
  }
  const pathname = detail ? `/reports/${detail[1]}` : url.pathname
  const query = params.toString()
  return pathname + (query ? `?${query}` : '')
}
