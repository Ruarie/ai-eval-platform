/** 登录回跳只保留已登记的站内路径和无凭据业务参数。 */
const routeParams: Record<string, Record<string, RegExp>> = {
  '/cases': { set_id: /^[A-Za-z0-9_-]{1,128}$/, task_id: /^[A-Za-z0-9_-]{1,128}$/,
    record_task_id: /^[A-Za-z0-9_-]{1,128}$/, view: /^records$/, history: /^1$/, generate: /^1$/ },
  '/model-compare': { job_id: /^[A-Za-z0-9_-]{1,128}$/, view: /^history$/ },
  '/agent': {}, '/case-quality': {}, '/notifications': {}, '/case-assets': {},
  '/usage': {}, '/dispatch': {}, '/datasets': {}, '/kb': {}, '/workspaces': {},
  '/memories': {}, '/my-models': {}, '/reports': {},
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
  const allowed = routeParams[url.pathname]
  if (!allowed) return null
  const params = new URLSearchParams()
  for (const [key, pattern] of Object.entries(allowed)) {
    const values = url.searchParams.getAll(key)
    if (values.length === 1 && pattern.test(values[0])) params.set(key, values[0])
  }
  const query = params.toString()
  return url.pathname + (query ? `?${query}` : '')
}
