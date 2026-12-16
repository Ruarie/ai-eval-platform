/**
 * 真实环境测试脚本的公共参数守卫（不联网、不启动浏览器）。
 *
 * 这些脚本会以真实账号登录并可能调用真实模型；因此要求显式传入目标地址与口令，
 * 不再内置公网地址、不再从仓库 .env 或 docker inspect 读取生产凭据，
 * 默认也不发起真实模型对话写入。
 */

/**
 * 解析并校验目标站点地址：去除首尾空白与末尾斜杠，仅允许 http/https。
 * @param {string | undefined} raw 环境变量原始值
 * @param {string} name 环境变量名，用于中文错误提示
 * @returns {string} 规范化后的地址
 */
export function resolveRealBaseUrl(raw, name) {
  const text = typeof raw === 'string' ? raw.trim() : ''
  if (!text) {
    throw new Error(`缺少 ${name}：请显式传入目标环境地址（http:// 或 https://）`)
  }
  if (!/^https?:\/\//i.test(text)) {
    throw new Error(`${name} 仅允许 http:// 或 https:// 地址`)
  }
  try {
    // 仅用于校验 URL 结构，避免畸形地址等到浏览器导航时才报错。
    new URL(text)
  } catch {
    throw new Error(`${name} 不是合法 URL`)
  }
  return text.replace(/\/+$/, '')
}

/**
 * 校验显式传入的登录口令；不读取 .env、Docker 容器或任何默认口令。
 * @param {string | undefined} raw 环境变量原始值
 * @param {string} name 环境变量名，用于中文错误提示
 * @returns {string} 去除首尾空白后的口令
 */
export function requireRealPassword(raw, name) {
  const text = typeof raw === 'string' ? raw.trim() : ''
  if (!text) {
    throw new Error(`缺少 ${name}：请显式传入登录口令（不再读取 .env 或容器环境变量）`)
  }
  return text
}

/**
 * 是否允许执行真实模型对话：仅显式传入 '1' 才为真，其余（含缺省）一律关闭。
 * @param {string | undefined} raw UI_AGENT_CHAT 原始值
 * @returns {boolean}
 */
export function realChatEnabled(raw) {
  return typeof raw === 'string' && raw.trim() === '1'
}
