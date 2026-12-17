<template>
  <div class="app" :class="{ folded: theme.collapsed }">
    <!-- 侧边栏（S1 液态镜面玻璃侧轨 + I3 双色微填图标） -->
    <button
      v-if="mobileNavOpen"
      class="mobile-nav-backdrop"
      aria-label="关闭导航菜单"
      @click="closeMobileNavigation"
    ></button>
    <aside class="sidebar" :class="{ 'mobile-open': mobileNavOpen }">
      <div class="brand" title="点击折叠/展开侧栏" @click="theme.toggleCollapsed()">
        <div class="brand-mark">A</div>
        <div class="brand-text">
          <div class="brand-name">AI Eval</div>
          <div class="brand-sub">TEST &amp; EVAL</div>
        </div>
      </div>

      <nav class="nav" aria-label="主导航">
        <!-- 分组导航：覆盖全部业务路由，统一使用低饱和青瓷激活态 -->
        <template v-for="group in visibleNavGroups" :key="group.title">
          <div class="nav-group">{{ group.title }}</div>
          <router-link
            v-for="item in group.items"
            :key="item.path"
            :to="item.path"
            class="nav-item"
            :class="{ active: isRouteActive(item.path) }"
            @click="closeMobileNavigation"
          >
            <span class="nav-ico" aria-hidden="true">
              <component :is="item.icon" />
            </span>
            <span class="nav-label">{{ item.label }}</span>
          </router-link>
        </template>
      </nav>

      <!-- 侧边栏底部：折叠开关 + 液态用户卡 -->
      <div class="sidebar-foot">
        <button class="sidebar-fold" title="折叠 / 展开导航栏（248px ⇄ 72px）" @click="theme.toggleCollapsed()">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="m14 6-6 6 6 6" />
          </svg>
          <span class="fold-label">收起导航</span>
        </button>
        <div class="user-card">
          <div class="avatar">{{ userInitial }}</div>
          <div class="user-meta">
            <div class="user-name">{{ auth.user?.username || '' }}</div>
            <div class="user-role">{{ roleLabel }}</div>
          </div>
          <button class="logout-btn" title="退出登录" aria-label="退出登录" @click="handleLogout">
            <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
              <path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"></path>
              <polyline points="16 17 21 12 16 7"></polyline>
              <line x1="21" y1="12" x2="9" y2="12"></line>
            </svg>
          </button>
        </div>
      </div>
    </aside>

    <!-- S1 无缝主视口 + H2 56px 功能型液态玻璃顶栏 -->
    <main class="main">
      <header ref="topbarRef" class="topbar">
        <div class="topbar-left">
          <button class="mobile-nav-toggle" title="打开导航菜单" aria-label="打开导航菜单" @click="toggleMobileNavigation">
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round">
              <line x1="4" y1="6" x2="20" y2="6" />
              <line x1="4" y1="12" x2="20" y2="12" />
              <line x1="4" y1="18" x2="20" y2="18" />
            </svg>
          </button>
          <h1 class="topbar-title">{{ currentTitle }}</h1>
        </div>

        <!-- H2 页级动作插槽（由业务视图通过 Teleport 安全引用注入，零重复 H1） -->
        <div id="app-topbar-actions" ref="topbarActionsRef" class="topbar-page-actions"></div>

        <!-- 右侧全局工具组 -->
        <div class="topbar-actions">
          <NotificationBell />

          <button class="topbar-search-btn" title="全局搜索 (Ctrl/Cmd+K)" aria-label="全局搜索" @click="searchRef?.open()">
            <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round">
              <circle cx="11" cy="11" r="7"></circle>
              <path d="m20 20-3.5-3.5"></path>
            </svg>
            <span class="topbar-search-text">搜索</span>
            <kbd class="topbar-search-kbd">⌘K</kbd>
          </button>

          <span
            class="data-source-badge"
            :class="api.isMock() ? 'mock' : 'live'"
            :title="api.isMock() ? 'Mock 模式：使用本地数据' : '实时模式：真实连接后端 API'"
          >
            {{ api.isMock() ? '示例 Mock' : '实时 API' }}
          </span>

          <button
            class="topbar-icon-btn"
            :title="theme.mode === 'light' ? '切换深色模式' : '切换浅色模式'"
            :aria-label="theme.mode === 'light' ? '切换深色模式' : '切换浅色模式'"
            @click="theme.toggle()"
          >
            <svg v-if="theme.mode === 'light'" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
              <path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"></path>
            </svg>
            <svg v-else width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
              <circle cx="12" cy="12" r="5"></circle>
              <line x1="12" y1="1" x2="12" y2="3"></line>
              <line x1="12" y1="21" x2="12" y2="23"></line>
              <line x1="4.22" y1="4.22" x2="5.64" y2="5.64"></line>
              <line x1="18.36" y1="18.36" x2="19.78" y2="19.78"></line>
              <line x1="1" y1="12" x2="3" y2="12"></line>
              <line x1="21" y1="12" x2="23" y2="12"></line>
              <line x1="4.22" y1="19.78" x2="5.64" y2="18.36"></line>
              <line x1="18.36" y1="5.64" x2="19.78" y2="4.22"></line>
            </svg>
          </button>

          <button class="topbar-icon-btn" title="修改密码" aria-label="修改密码" @click="showChangePwd = true">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
              <rect x="3" y="11" width="18" height="11" rx="2" ry="2"></rect>
              <path d="M7 11V7a5 5 0 0 1 10 0v4"></path>
            </svg>
          </button>
        </div>

        <!-- M1 GSAP 滚动进度细线 -->
        <div ref="progressRef" class="topbar-scroll-progress" aria-hidden="true"></div>
      </header>

      <!-- 视图内容区：flush 用于全高双栏工作台；标准页统一 1280px 居中版心 -->
      <section ref="contentRef" class="content" :class="{ flush: isFlushView }">
        <div :key="route.path" class="page-motion" :class="{ 'page-contained': !isFlushView }">
          <router-view />
        </div>
      </section>
    </main>

    <!-- 修改密码弹窗 -->
    <n-modal v-model:show="showChangePwd" preset="card" title="修改登录密码" style="width: 440px">
      <n-form ref="pwdFormRef" :model="pwdForm" label-placement="top">
        <n-form-item label="原密码">
          <n-input v-model:value="pwdForm.oldPassword" type="password" show-password-on="click" placeholder="输入当前密码" />
        </n-form-item>
        <n-form-item label="新密码">
          <n-input v-model:value="pwdForm.newPassword" type="password" show-password-on="click" placeholder="至少 8 位，包含字母与数字" />
        </n-form-item>
        <n-form-item label="确认密码">
          <n-input v-model:value="pwdForm.confirmPassword" type="password" show-password-on="click" placeholder="再次输入新密码" />
        </n-form-item>
      </n-form>
      <template #footer>
        <div style="display: flex; justify-content: flex-end; gap: 8px">
          <n-button @click="showChangePwd = false">取消</n-button>
          <n-button type="primary" :loading="pwdLoading" @click="submitChangePassword">确认修改</n-button>
        </div>
      </template>
    </n-modal>

    <GlobalSearch ref="searchRef" />
  </div>
</template>

<script setup lang="ts">
import { computed, ref, h, type VNode } from 'vue'
import { isNavigationFailure, useRoute, useRouter } from 'vue-router'
import { useMessage, useDialog } from 'naive-ui'
import { useAuthStore } from '../stores/auth'
import { useThemeStore } from '../stores/theme'
import { api } from '../api/http'
import GlobalSearch from '../components/search/GlobalSearch.vue'
import NotificationBell from '../components/notifications/NotificationBell.vue'
import { getErrorMessage } from '../utils/error'
import { markLoggingOut } from '../utils/logoutState'
import { provideTopbarContext } from '../composables/useTopbar'
import { useShellScrollChrome } from '../composables/useScrollTimeline'
import { roleHasAccess, roleLabel as formatRoleLabel } from '../utils/roleAccess'
import type { Role } from '../api/types'

const route = useRoute()
const router = useRouter()
const message = useMessage()
const dialog = useDialog()
const auth = useAuthStore()
const theme = useThemeStore()
const searchRef = ref<InstanceType<typeof GlobalSearch> | null>(null)
const contentRef = ref<HTMLElement | null>(null)
const topbarRef = ref<HTMLElement | null>(null)
const topbarActionsRef = ref<HTMLElement | null>(null)
const progressRef = ref<HTMLElement | null>(null)

const topbarCtx = provideTopbarContext(topbarActionsRef)
useShellScrollChrome(contentRef, topbarRef, progressRef, () => route.path)

const showChangePwd = ref(false)
const pwdLoading = ref(false)
const mobileNavOpen = ref(false)
const pwdForm = ref({
  oldPassword: '',
  newPassword: '',
  confirmPassword: '',
})

/** I3 双色微填 SVG 构造器：常态单色线框，激活态叠加 18% 强调色微填充。 */
function duotoneIcon(fillNodes: VNode[], strokeNodes: VNode[]) {
  return () =>
    h(
      'svg',
      {
        viewBox: '0 0 24 24',
        fill: 'none',
        stroke: 'currentColor',
        strokeWidth: 1.65,
        strokeLinecap: 'round',
        strokeLinejoin: 'round',
      },
      [
        h('g', { class: 'ico-duotone', fill: 'currentColor', stroke: 'none' }, fillNodes),
        ...strokeNodes,
      ],
    )
}

const IconAgent = duotoneIcon(
  [h('path', { d: 'M12 3a4.8 4.8 0 0 1 4.8 4.8v.9A4.8 4.8 0 0 1 12 13.5a4.8 4.8 0 0 1-4.8-4.8v-.9A4.8 4.8 0 0 1 12 3Z' })],
  [
    h('path', { d: 'M12 3a4.8 4.8 0 0 1 4.8 4.8v.9A4.8 4.8 0 0 1 12 13.5a4.8 4.8 0 0 1-4.8-4.8v-.9A4.8 4.8 0 0 1 12 3Z' }),
    h('path', { d: 'M5 20.5c.3-3.2 3.2-5.3 7-5.3s6.7 2.1 7 5.3' }),
  ],
)

const IconCases = duotoneIcon(
  [h('rect', { x: '4', y: '4', width: '16', height: '16', rx: '3.5' })],
  [
    h('rect', { x: '4', y: '4', width: '16', height: '16', rx: '3.5' }),
    h('path', { d: 'm8.5 12 2.4 2.4 4.8-4.9' }),
  ],
)

const IconCompare = duotoneIcon(
  [h('rect', { x: '4', y: '5', width: '16', height: '14', rx: '3' })],
  [
    h('path', { d: 'M4 8h11M4 8l3-3M4 8l3 3' }),
    h('path', { d: 'M20 16H9M20 16l-3-3M20 16l-3 3' }),
  ],
)

const IconQuality = duotoneIcon(
  [
    h('rect', { x: '7.5', y: '12', width: '2.8', height: '7', rx: '0.8' }),
    h('rect', { x: '12.5', y: '7.5', width: '2.8', height: '11.5', rx: '0.8' }),
    h('rect', { x: '17.5', y: '10', width: '2.8', height: '9', rx: '0.8' }),
  ],
  [
    h('path', { d: 'M4 19.5V5.5M4 19.5h16.5' }),
    h('path', { d: 'M8.9 19v-6.5M13.9 19V8M18.9 19v-8.5' }),
  ],
)

const IconUsage = duotoneIcon(
  [h('path', { d: 'M4.5 18a7.5 7.5 0 1 1 15 0z' })],
  [
    h('path', { d: 'M4.5 18a7.5 7.5 0 1 1 15 0' }),
    h('path', { d: 'M12 14.2 15.8 9.4M8 18h8' }),
    h('circle', { cx: '12', cy: '14.2', r: '1.2' }),
  ],
)

const IconDispatch = duotoneIcon(
  [
    h('circle', { cx: '12', cy: '12', r: '2.6' }),
    h('circle', { cx: '5.5', cy: '5.5', r: '1.8' }),
    h('circle', { cx: '18.5', cy: '5.5', r: '1.8' }),
    h('circle', { cx: '5.5', cy: '18.5', r: '1.8' }),
    h('circle', { cx: '18.5', cy: '18.5', r: '1.8' }),
  ],
  [
    h('circle', { cx: '12', cy: '12', r: '2.5' }),
    h('circle', { cx: '5.5', cy: '5.5', r: '1.7' }),
    h('circle', { cx: '18.5', cy: '5.5', r: '1.7' }),
    h('circle', { cx: '5.5', cy: '18.5', r: '1.7' }),
    h('circle', { cx: '18.5', cy: '18.5', r: '1.7' }),
    h('path', { d: 'M6.8 6.8 10.1 10.1M13.9 10.1l3.3-3.3M6.8 17.2 10.1 13.9M13.9 13.9l3.3 3.3' }),
  ],
)

const IconAsset = duotoneIcon(
  [h('path', { d: 'M4 7.5h16v11a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2z' })],
  [
    h('path', { d: 'M4 7.5h16v11a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2z' }),
    h('path', { d: 'M4 7.5 6 3.5h12l2 4M9.5 12h5' }),
  ],
)

const IconDatasets = duotoneIcon(
  [h('rect', { x: '3.5', y: '4.5', width: '17', height: '4.5', rx: '1.5' })],
  [
    h('rect', { x: '3.5', y: '4.5', width: '17', height: '15', rx: '2.5' }),
    h('path', { d: 'M3.5 9.2h17M9.2 9.2v10.3M14.8 9.2v10.3' }),
  ],
)

const IconKnowledge = duotoneIcon(
  [h('ellipse', { cx: '12', cy: '6.2', rx: '7', ry: '2.8' })],
  [
    h('ellipse', { cx: '12', cy: '6.2', rx: '7', ry: '2.8' }),
    h('path', { d: 'M5 6.2v5.8c0 1.6 3.1 2.8 7 2.8s7-1.2 7-2.8V6.2' }),
    h('path', { d: 'M5 12v5.8c0 1.6 3.1 2.8 7 2.8s7-1.2 7-2.8V12' }),
  ],
)

const IconReports = duotoneIcon(
  [
    h('rect', { x: '4.5', y: '11', width: '3.2', height: '8.5', rx: '1' }),
    h('rect', { x: '10.4', y: '5', width: '3.2', height: '14.5', rx: '1' }),
    h('rect', { x: '16.3', y: '13', width: '3.2', height: '6.5', rx: '1' }),
  ],
  [
    h('path', { d: 'M6 19.5V11M12 19.5V5M18 19.5V13' }),
  ],
)

const IconWorkspaces = duotoneIcon(
  [h('path', { d: 'M4 19.5h16a2 2 0 0 0 2-2V8.5a2 2 0 0 0-2-2h-7.8l-1.9-2H4a2 2 0 0 0-2 2v11a2 2 0 0 0 2 2Z' })],
  [
    h('path', { d: 'M4 19.5h16a2 2 0 0 0 2-2V8.5a2 2 0 0 0-2-2h-7.8l-1.9-2H4a2 2 0 0 0-2 2v11a2 2 0 0 0 2 2Z' }),
    h('path', { d: 'M9.5 13h5M12 10.5v5' }),
  ],
)

const IconMemories = duotoneIcon(
  [h('rect', { x: '5.5', y: '3.5', width: '14', height: '17', rx: '2.2' })],
  [
    h('rect', { x: '5.5', y: '3.5', width: '14', height: '17', rx: '2.2' }),
    h('path', { d: 'M9.5 3.5v17M12.5 8.5h4.2M12.5 12.5h4.2M3.5 7.5h3.5M3.5 16.5h3.5' }),
  ],
)

const IconProfiles = duotoneIcon(
  [h('rect', { x: '3.5', y: '5', width: '17', height: '14', rx: '3' })],
  [
    h('rect', { x: '3.5', y: '5', width: '17', height: '14', rx: '3' }),
    h('path', { d: 'M7.5 10h4M7.5 14h7.5' }),
  ],
)

const IconOverview = duotoneIcon(
  [
    h('rect', { x: '3.8', y: '3.8', width: '7', height: '7', rx: '1.8' }),
    h('rect', { x: '13.2', y: '13.2', width: '7', height: '7', rx: '1.8' }),
  ],
  [
    h('rect', { x: '3.8', y: '3.8', width: '7', height: '7', rx: '1.8' }),
    h('rect', { x: '13.2', y: '3.8', width: '7', height: '7', rx: '1.8' }),
    h('rect', { x: '3.8', y: '13.2', width: '7', height: '7', rx: '1.8' }),
    h('rect', { x: '13.2', y: '13.2', width: '7', height: '7', rx: '1.8' }),
  ],
)

const IconAudit = duotoneIcon(
  [h('path', { d: 'M6 3.5h8.8L19 7.7v12.8H6z' })],
  [
    h('path', { d: 'M6 3.5h8.8L19 7.7v12.8H6z' }),
    h('path', { d: 'M9.2 12h5.8M9.2 16h3.8' }),
  ],
)

const IconMcp = duotoneIcon(
  [h('path', { d: 'M6.5 8.5h11v2.6a5.5 5.5 0 0 1-11 0z' })],
  [
    h('path', { d: 'M9.2 3.5v5M14.8 3.5v5' }),
    h('path', { d: 'M6.5 8.5h11v2.6a5.5 5.5 0 0 1-11 0z' }),
    h('path', { d: 'M12 16.6v3.9' }),
  ],
)

const IconUsers = duotoneIcon(
  [h('circle', { cx: '9.2', cy: '8.2', r: '3.4' })],
  [
    h('circle', { cx: '9.2', cy: '8.2', r: '3.4' }),
    h('path', { d: 'M3.8 19.8c.5-3.1 2.8-4.8 5.4-4.8s4.8 1.7 5.4 4.8' }),
    h('path', { d: 'M16 8.5h4.8M18.4 6.1v4.8' }),
  ],
)

const OWNER_ROLES: Role[] = ['owner', 'admin']
const ADMIN_ROLES: Role[] = ['admin']

const navGroups = [
  {
    title: '工作台',
    items: [
      { path: '/agent', label: '智能体', icon: IconAgent },
      { path: '/cases', label: '用例', icon: IconCases },
      { path: '/model-compare', label: '模型对比', icon: IconCompare },
      { path: '/case-quality', label: '用例质量', icon: IconQuality },
      { path: '/usage', label: '用量中心', icon: IconUsage },
    ],
  },
  {
    title: '资产与历史',
    items: [
      { path: '/case-assets', label: '用例资产', icon: IconAsset },
      { path: '/datasets', label: '历史数据集', icon: IconDatasets },
      { path: '/kb', label: '知识库', icon: IconKnowledge },
      { path: '/reports', label: '历史报告', icon: IconReports },
    ],
  },
  {
    title: '个人域',
    items: [
      { path: '/workspaces', label: '我的工作区', icon: IconWorkspaces },
      { path: '/memories', label: '我的记忆', icon: IconMemories },
      { path: '/my-models', label: '我的模型', icon: IconProfiles },
    ],
  },
  {
    title: '团队管理',
    items: [
      { path: '/owner', label: '团队概览', icon: IconOverview, roles: OWNER_ROLES },
      { path: '/owner/members', label: '成员管理', icon: IconUsers, roles: OWNER_ROLES },
      { path: '/dispatch', label: '调度中心', icon: IconDispatch, roles: OWNER_ROLES },
    ],
  },
  {
    title: '管理',
    items: [
      { path: '/admin', label: '平台概览', icon: IconOverview, roles: ADMIN_ROLES },
      { path: '/admin/audit', label: '审计日志', icon: IconAudit, roles: ADMIN_ROLES },
      { path: '/mcp', label: 'MCP 中心', icon: IconMcp, roles: ADMIN_ROLES },
      { path: '/admin/profiles', label: '模型管理', icon: IconProfiles, roles: ADMIN_ROLES },
      { path: '/admin/users', label: '账号', icon: IconUsers, roles: ADMIN_ROLES },
    ],
  },
]

const visibleNavGroups = computed(() =>
  navGroups
    .map((group) => ({
      ...group,
      items: group.items.filter((item) => roleHasAccess(auth.user?.role, 'roles' in item ? (item.roles as Role[]) : undefined)),
    }))
    .filter((group) => group.items.length > 0),
)

function isRouteActive(itemPath: string): boolean {
  if (itemPath === '/agent') return route.path === '/agent' || route.path.startsWith('/agent/')
  if (itemPath === '/admin' || itemPath === '/owner') return route.path === itemPath
  return route.path === itemPath || route.path.startsWith(itemPath + '/')
}

const currentTitle = computed(() => topbarCtx.titleOverride.value || (route.meta.title as string) || 'AI 测试与评估平台')

/** S1 全高双栏工作台一律走 flush 无缝铺满，消除套娃外框与双留白。 */
const isFlushView = computed(() =>
  ['/agent', '/cases', '/datasets', '/workspaces'].some((prefix) =>
    route.path === prefix || route.path.startsWith(prefix + '/'),
  ),
)

const userInitial = computed(() => (auth.user?.username || 'A').charAt(0).toUpperCase())

const roleLabel = computed(() => formatRoleLabel(auth.user?.role))

function toggleMobileNavigation() {
  mobileNavOpen.value = !mobileNavOpen.value
}
function closeMobileNavigation() {
  mobileNavOpen.value = false
}

function handleLogout() {
  dialog.warning({
    title: '退出登录？',
    content: '退出登录后，正在运行的用例生成任务不会停止。',
    positiveText: '确认退出',
    negativeText: '取消',
    onPositiveClick: async () => {
      try {
        await auth.logout()
        message.success('已退出登录')
      } catch {
        message.warning('退出请求失败，已清除本地登录状态')
      }
      // 本地登录状态已清空：标记登出流程，让未保存表单守卫放行并卸载敏感页面，
      // 避免已被注销的用户在“留在本页”后继续查看原页面内容。
      markLoggingOut()
      try {
        const failure = await router.replace('/login')
        // 导航被中止或取消时使用整页跳转兜底，确保敏感内容离开屏幕。
        if (isNavigationFailure(failure)) window.location.replace('/login')
      } catch {
        window.location.replace('/login')
      }
    },
  })
}

async function submitChangePassword() {
  if (!pwdForm.value.newPassword || pwdForm.value.newPassword.length < 8) {
    message.warning('新密码长度不能少于 8 位')
    return
  }
  if (pwdForm.value.newPassword !== pwdForm.value.confirmPassword) {
    message.warning('两次输入的新密码不一致')
    return
  }
  pwdLoading.value = true
  try {
    await auth.changePassword(pwdForm.value.newPassword, pwdForm.value.oldPassword)
    message.success('密码修改成功')
    showChangePwd.value = false
    pwdForm.value = { oldPassword: '', newPassword: '', confirmPassword: '' }
  } catch (err: unknown) {
    message.error(getErrorMessage(err, '密码修改失败'))
  } finally {
    pwdLoading.value = false
  }
}
</script>

<style scoped>
/* ── S1 一体化无缝液态玻璃壳（100dvh · 统一 1200/768 断点） ── */
.app {
  display: grid;
  grid-template-columns: var(--sidebar-w) minmax(0, 1fr);
  height: 100dvh;
  transition: grid-template-columns var(--ease-shell);
}
.app.folded {
  grid-template-columns: var(--sidebar-w-fold) minmax(0, 1fr);
}
.mobile-nav-backdrop,
.mobile-nav-toggle {
  display: none;
}

.sidebar {
  display: flex;
  flex-direction: column;
  padding: 16px 12px;
  background: var(--sidebar-bg);
  -webkit-backdrop-filter: blur(var(--glass-blur)) saturate(var(--glass-sat));
  backdrop-filter: blur(var(--glass-blur)) saturate(var(--glass-sat));
  border-right: 1px solid var(--border-subtle);
  overflow: hidden;
  white-space: nowrap;
}

.brand {
  display: flex;
  flex-shrink: 0;
  align-items: center;
  gap: 11px;
  padding: 2px 8px 16px;
  cursor: pointer;
}
.brand-mark {
  width: 34px;
  height: 34px;
  flex: 0 0 34px;
  display: grid;
  place-items: center;
  border-radius: 10px;
  background: var(--btn-primary-bg);
  color: var(--btn-primary-fg);
  font-family: var(--font-display);
  font-weight: 700;
  font-size: 18px;
  transition: transform 0.2s cubic-bezier(0.22, 1, 0.36, 1);
}
.brand:hover .brand-mark {
  transform: scale(1.04);
}
.brand-name {
  font-weight: 700;
  font-size: var(--font-size-base);
  letter-spacing: -0.015em;
  line-height: 1.25;
}
.brand-sub {
  font-family: var(--font-mono);
  font-size: var(--font-size-xs);
  letter-spacing: 0.12em;
  color: var(--text-tertiary);
}
.app.folded .brand-text {
  display: none;
}

.nav {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.nav-group {
  flex-shrink: 0;
  margin: 14px 10px 6px;
  font-family: var(--font-mono);
  font-size: var(--font-size-sm);
  letter-spacing: 0.1em;
  text-transform: uppercase;
  color: var(--text-tertiary);
}
.nav-group:first-child {
  margin-top: 4px;
}
.app.folded .nav-group {
  text-align: center;
  margin-inline: 0;
  font-size: 0;
}
.app.folded .nav-group::after {
  content: '·';
  font-size: 14px;
}

.nav-item {
  position: relative;
  display: flex;
  align-items: center;
  gap: 11px;
  height: 44px;
  flex-shrink: 0;
  padding: 0 12px;
  border-radius: var(--radius-pill);
  color: var(--text-secondary);
  font-size: var(--font-size-base);
  font-weight: 500;
  transition: background-color 0.16s ease, color 0.16s ease, transform 0.12s ease;
  overflow: hidden;
}
.nav-item:hover {
  background: var(--row-hover);
  color: var(--text-primary);
}
.nav-item:active {
  transform: scale(0.985);
}
.nav-item .nav-ico {
  width: 20px;
  height: 20px;
  flex: 0 0 20px;
  display: grid;
  place-items: center;
}
.nav-item .nav-ico svg {
  width: 18px;
  height: 18px;
}
.nav-item .nav-ico :deep(.ico-duotone) {
  fill-opacity: 0;
  transition: fill-opacity 0.18s ease;
}
.nav-item.active {
  background: var(--primary-weak);
  color: var(--accent-ai);
  font-weight: 600;
  box-shadow: inset 0 1px 0 var(--glass-rim-a);
}
.nav-item.active .nav-ico :deep(.ico-duotone) {
  fill-opacity: 0.2;
}
.app.folded .nav-item {
  justify-content: center;
  padding: 0;
}
.app.folded .nav-item .nav-label {
  display: none;
}

.sidebar-foot {
  flex-shrink: 0;
  padding-top: 12px;
  border-top: 1px solid var(--border-subtle);
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.sidebar-fold {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
  padding: 7px 12px;
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-pill);
  background: var(--glass-bg);
  color: var(--text-secondary);
  font-size: var(--font-size-sm);
  font-weight: 500;
  transition: border-color 0.15s ease, color 0.15s ease, background-color 0.15s ease;
}
.sidebar-fold:hover {
  border-color: var(--border-strong);
  color: var(--text-primary);
  background: var(--bg-elevated);
}
.sidebar-fold svg {
  width: 15px;
  height: 15px;
  flex: 0 0 15px;
  transition: transform var(--ease-shell);
}
.app.folded .sidebar-fold {
  justify-content: center;
  padding: 7px 0;
}
.app.folded .sidebar-fold .fold-label {
  display: none;
}
.app.folded .sidebar-fold svg {
  transform: rotate(180deg);
}

.user-card {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 10px;
  border-radius: var(--radius-lg);
  background: var(--glass-bg);
  border: 1px solid var(--border-subtle);
  box-shadow: inset 0 1px 0 var(--glass-rim-a);
}
.app.folded .user-card {
  justify-content: center;
  padding: 6px 0;
  background: transparent;
  border-color: transparent;
  box-shadow: none;
}
.avatar {
  width: 30px;
  height: 30px;
  flex: 0 0 30px;
  border-radius: 50%;
  display: grid;
  place-items: center;
  background: var(--btn-primary-bg);
  color: var(--btn-primary-fg);
  font-size: var(--font-size-sm);
  font-weight: 600;
}
.user-meta {
  min-width: 0;
  flex: 1;
}
.app.folded .user-meta {
  display: none;
}
.user-name {
  font-size: var(--font-size-md);
  font-weight: 600;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.user-role {
  font-size: var(--font-size-xs);
  color: var(--text-tertiary);
}
.logout-btn {
  background: none;
  border: 0;
  color: var(--text-tertiary);
  display: grid;
  place-items: center;
  padding: 5px;
  border-radius: var(--radius-pill);
  transition: color 0.15s ease, background-color 0.15s ease;
}
.logout-btn:hover {
  color: var(--accent-error);
  background: var(--t-error);
}
.app.folded .logout-btn {
  display: none;
}

/* ── S1 无缝主视口 + H2 56px 液态玻璃功能顶栏 ── */
.main {
  display: flex;
  flex-direction: column;
  overflow: hidden;
  min-width: 0;
  background: transparent;
}
.topbar {
  position: relative;
  height: var(--topbar-h);
  flex: 0 0 var(--topbar-h);
  display: flex;
  align-items: center;
  gap: 14px;
  padding: 0 24px;
  background: var(--glass-bg);
  -webkit-backdrop-filter: blur(var(--glass-blur)) saturate(var(--glass-sat));
  backdrop-filter: blur(var(--glass-blur)) saturate(var(--glass-sat));
  border-bottom: 1px solid var(--border-subtle);
  z-index: 12;
  transition: background-color 0.2s ease, box-shadow 0.2s ease;
}
.topbar-left {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
  flex: 0 1 auto;
}
.topbar-title {
  margin: 0;
  font-size: var(--font-size-xl);
  font-weight: 600;
  letter-spacing: -0.015em;
  color: var(--text-primary);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.topbar-page-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
  margin-left: auto;
}
.topbar-page-actions:empty {
  display: none;
}
.topbar-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}
.topbar-page-actions:empty + .topbar-actions {
  margin-left: auto;
}

.topbar-scroll-progress {
  position: absolute;
  left: 0;
  right: 0;
  bottom: -1px;
  height: 1.5px;
  background: var(--accent-ai);
  transform: scaleX(0);
  transform-origin: left center;
  opacity: 0.65;
  pointer-events: none;
}

.topbar-search-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 34px;
  padding: 0 12px;
  border-radius: var(--radius-pill);
  border: 1px solid var(--border-subtle);
  background: var(--glass-bg);
  color: var(--text-secondary);
  font-size: var(--font-size-sm);
  cursor: pointer;
  box-shadow: inset 0 1px 0 var(--glass-rim-a);
  transition: border-color 0.15s ease, color 0.15s ease, background-color 0.15s ease;
}
.topbar-search-btn:hover {
  border-color: var(--border-strong);
  color: var(--text-primary);
  background: var(--bg-elevated);
}
.topbar-search-kbd {
  padding: 1px 6px;
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-pill);
  background: var(--bg-surface);
  color: var(--text-tertiary);
  font: 600 var(--font-size-xs) / 1.4 var(--font-mono);
}

.data-source-badge {
  display: inline-flex;
  align-items: center;
  height: 26px;
  padding: 0 10px;
  border-radius: var(--radius-pill);
  border: 1px solid var(--border-subtle);
  font: 500 var(--font-size-xs) / 1 var(--font-mono);
  white-space: nowrap;
}
.data-source-badge.live {
  color: var(--c-agent);
  background: var(--t-agent);
}
.data-source-badge.mock {
  color: var(--c-warning);
  background: var(--t-warning);
}

.content {
  flex: 1;
  overflow-y: auto;
  overflow-x: clip;
  padding: 24px 28px;
  min-height: 0;
}
.content.flush {
  padding: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}
.page-contained {
  width: 100%;
  max-width: var(--page-max-w);
  margin: 0 auto;
  height: auto;
  min-height: 100%;
}

/* ── 统一三档响应式断点：1200px 折叠 / 768px 移动端 ── */
@media (max-width: 1200px) and (min-width: 769px) {
  .app,
  .app.folded {
    grid-template-columns: var(--sidebar-w-fold) minmax(0, 1fr);
  }
  .app .brand-text,
  .app .nav-item .nav-label,
  .app .user-meta,
  .app .logout-btn,
  .app .sidebar-fold .fold-label {
    display: none;
  }
  .app .nav-group {
    text-align: center;
    margin-inline: 0;
    font-size: 0;
  }
  .app .nav-group::after {
    content: '·';
    font-size: 14px;
  }
  .app .nav-item {
    justify-content: center;
    padding: 0;
  }
  .app .sidebar-fold {
    justify-content: center;
    padding: 7px 0;
  }
  .app .sidebar-fold svg {
    transform: rotate(180deg);
  }
  .app .user-card {
    justify-content: center;
    padding: 6px 0;
    background: transparent;
    border-color: transparent;
    box-shadow: none;
  }
}

@media (max-width: 768px) {
  .app,
  .app.folded {
    display: block;
    height: 100dvh;
  }
  .topbar {
    height: 54px;
    flex-basis: 54px;
    padding: 0 12px;
    gap: 8px;
  }
  .topbar-title {
    font-size: var(--font-size-lg);
  }
  .topbar-page-actions {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    flex-shrink: 0;
  }
  .topbar-page-actions :deep(.btn) {
    min-height: 30px;
    padding: 4px 10px;
    font-size: var(--font-size-xs);
  }
  .topbar-actions {
    margin-left: auto;
    gap: 6px;
  }
  .topbar-search-btn {
    width: 34px;
    padding: 0;
    justify-content: center;
  }
  .topbar-search-text,
  .topbar-search-kbd,
  .data-source-badge {
    display: none;
  }
  .mobile-nav-toggle {
    display: grid;
    width: 34px;
    height: 34px;
    flex: 0 0 34px;
    place-items: center;
    border: 1px solid var(--border-subtle);
    border-radius: var(--radius-pill);
    background: var(--glass-bg);
    color: var(--text-secondary);
  }
  .mobile-nav-backdrop {
    display: block;
    position: fixed;
    inset: 0;
    z-index: 40;
    border: 0;
    background: rgba(19, 18, 16, 0.42);
    -webkit-backdrop-filter: blur(4px);
    backdrop-filter: blur(4px);
  }
  .sidebar {
    position: fixed;
    inset: 0 auto 0 0;
    z-index: 41;
    width: min(276px, calc(100vw - 52px));
    padding: 14px 12px;
    transform: translateX(-105%);
    transition: transform 0.24s cubic-bezier(0.22, 1, 0.36, 1);
    box-shadow: 16px 0 40px rgba(0, 0, 0, 0.22);
  }
  .sidebar.mobile-open {
    transform: translateX(0);
  }
  .app .brand-text,
  .app .nav-item .nav-label,
  .app .user-meta,
  .app.folded .brand-text,
  .app.folded .nav-item .nav-label,
  .app.folded .user-meta {
    display: block !important;
  }
  .app .nav-group,
  .app.folded .nav-group {
    margin: 14px 10px 6px;
    text-align: left;
    font-size: var(--font-size-sm);
  }
  .app .nav-group::after,
  .app.folded .nav-group::after {
    content: none;
  }
  .app .nav-item,
  .app.folded .nav-item {
    justify-content: flex-start !important;
    padding: 0 12px !important;
  }
  .app .user-card,
  .app.folded .user-card {
    justify-content: flex-start;
    padding: 8px 10px;
    background: var(--glass-bg);
    border-color: var(--border-subtle);
  }
  .app .logout-btn,
  .app.folded .logout-btn {
    display: grid;
  }
  .main {
    height: 100dvh;
  }
  .content {
    padding: 14px 12px;
    padding-bottom: max(16px, env(safe-area-inset-bottom));
  }
  .content.flush {
    padding: 0;
  }
}
</style>
