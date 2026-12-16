/**
 * AI 测试与评估平台 — 路由配置
 * 依据：docs/AI测试与评估平台-PRD.md (PRD 5.8 路由表，禁止增减业务路由)
 */
import { createRouter, createWebHistory, type RouteRecordRaw } from 'vue-router'
import { useAuthStore } from '../stores/auth.ts'
import { legacyTasksLocation } from '../utils/generationRecords.ts'
import { safeLoginReturn } from '../utils/loginReturn.ts'
import { readStorage, removeStorage, writeStorage } from '../utils/storage.ts'

declare module 'vue-router' {
  interface RouteMeta {
    title?: string
    public?: boolean
    /** 管理端路由：仅 role=admin 可进入，路由守卫统一拦截。 */
    adminOnly?: boolean
  }
}

const APP_NAME = 'AI 测试与评估平台'

// 路由表 = PRD 5.8
const routes: RouteRecordRaw[] = [
  {
    path: '/login',
    component: () => import('../views/Login.vue'),
    meta: { public: true, title: '登录' },
  },
  {
    path: '/',
    component: () => import('../layouts/MainLayout.vue'),
    children: [
      { path: '', redirect: '/agent' },
      { path: 'agent', component: () => import('../views/Agent.vue'), meta: { title: '智能体' } },
      { path: 'dispatch', component: () => import('../views/Dispatch.vue'), meta: { title: '调度中心' } },
      { path: 'model-compare', component: () => import('../views/ModelCompare.vue'), meta: { title: '模型对比' } },
      // 保留历史通知与书签；任务详情参数不再触发用例集 task_id 选择。
      { path: 'tasks', redirect: to => legacyTasksLocation(to.query, to.hash) },
      { path: 'case-quality', component: () => import('../views/CasegenQuality.vue'), meta: { title: '用例质量' } },
      { path: 'notifications', component: () => import('../views/NotificationCenter.vue'), meta: { title: '通知中心' } },
      { path: 'usage', component: () => import('../views/UsageCenter.vue'), meta: { title: '用量中心' } },
      // 能力中心资源 CRUD 已下线；MCP 中心保留为管理端只读工具目录。
      { path: 'mcp', component: () => import('../views/McpCenter.vue'), meta: { title: 'MCP 中心', adminOnly: true } },
      // benchmark / RAG 已停止新建，页面文案统一为「历史」；标题只在本表维护。
      { path: 'reports', component: () => import('../views/Report.vue'), meta: { title: '历史报告' } },
      { path: 'reports/:id', component: () => import('../views/Report.vue'), meta: { title: '历史报告' } },
      { path: 'datasets', component: () => import('../views/Datasets.vue'), meta: { title: '历史数据集' } },
      { path: 'cases', component: () => import('../views/Cases.vue'), meta: { title: '用例' } },
      { path: 'case-assets', component: () => import('../views/CaseAssets.vue'), meta: { title: '用例资产' } },
      { path: 'kb', component: () => import('../views/Kb.vue'), meta: { title: '知识库' } },
      // F1（工作区与沙箱设计方案 G1）：用户工作区——PRD 5.8 增补随 F1 契约修订登记
      { path: 'workspaces', component: () => import('../views/UserWorkspaces.vue'), meta: { title: '我的工作区' } },
      { path: 'memories', component: () => import('../views/UserMemories.vue'), meta: { title: '我的记忆' } },
      { path: 'my-models', component: () => import('../views/MyModels.vue'), meta: { title: '我的模型' } },
      // 管理后台：概览聚合、审计查询与平台配置；账号与协议档沿用既有页面。
      { path: 'admin', component: () => import('../views/AdminOverview.vue'), meta: { title: '平台概览', adminOnly: true } },
      { path: 'admin/audit', component: () => import('../views/AdminAudit.vue'), meta: { title: '审计日志', adminOnly: true } },
      { path: 'admin/profiles', component: () => import('../views/AdminProfiles.vue'), meta: { title: '模型管理', adminOnly: true } },
      { path: 'admin/users', component: () => import('../views/AdminUsers.vue'), meta: { title: '账号', adminOnly: true } },
      // 兜底放在布局内：未知地址不再白屏，且保留侧边导航便于回到正常页面。
      {
        path: ':pathMatch(.*)*',
        name: 'not-found',
        component: () => import('../views/NotFound.vue'),
        meta: { title: '页面不存在' },
      },
    ],
  },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
})

const DYNAMIC_IMPORT_RETRY_KEY = 'ai-eval:dynamic-import-retry'

/** 判断路由懒加载分包是否因发布切换或临时网络中断而获取失败。 */
function isDynamicImportFailure(error: unknown): boolean {
  return error instanceof TypeError && /Failed to fetch dynamically imported module|Importing a module script failed/i.test(error.message)
}

// 已打开页面可能仍引用上一版带哈希的分包；仅刷新一次以获取最新入口，防止网络异常时无限重载。
router.onError((error, to) => {
  if (!isDynamicImportFailure(error) || readStorage('session', DYNAMIC_IMPORT_RETRY_KEY) === to.fullPath) {
    console.error('路由懒加载失败', error)
    return
  }

  // 无法写入重试标记（如禁用 Web Storage）时不能刷新，否则每次失败都会无限重载。
  if (!writeStorage('session', DYNAMIC_IMPORT_RETRY_KEY, to.fullPath)) {
    console.error('路由懒加载失败', error)
    return
  }
  window.location.assign(to.fullPath)
})

router.beforeEach(async (to) => {
  const auth = useAuthStore()
  if (!auth.loaded) {
    await auth.fetchMe()
  }

  // 报告分享链接免登录支持 (?share=...)
  if (to.path.startsWith('/reports/') && to.query.share) {
    return true
  }

  // 公开页（/login）
  if (to.meta.public) {
    if (to.path === '/login' && auth.user) {
      return '/agent'
    }
    return true
  }

  // 受保护路由：未登录跳 /login
  if (!auth.user) {
    const target = safeLoginReturn(to.fullPath)
    return target ? { path: '/login', query: { returnTo: target } } : '/login'
  }

  // 管理端页面仅 admin 可见；普通成员访问时回到对话页，不暴露管理导航。
  if (to.meta.adminOnly && auth.user.role !== 'admin') {
    return '/agent'
  }

  return true
})

// 路由已成功渲染，移除本次重试标记，后续真实的版本切换仍可自动恢复。
router.afterEach((to) => {
  removeStorage('session', DYNAMIC_IMPORT_RETRY_KEY)
  const title = (to.meta.title as string) || ''
  document.title = title ? `${title} · ${APP_NAME}` : APP_NAME
})

export default router
