<template>
  <div class="app" :class="{ folded }" @keydown.esc="closeMobileNavigation">
    <button
      v-if="mobileNavOpen"
      class="mobile-nav-backdrop"
      aria-label="关闭导航菜单"
      tabindex="-1"
      @click="closeMobileNavigation"
    ></button>
    <aside id="app-sidebar" ref="sidebar" class="sidebar glass-specular" :class="{ 'mobile-open': mobileNavOpen }" :inert="isPhone && !mobileNavOpen">
      <div class="brand">
        <BrandMark />
        <div class="brand-text">
          <div class="brand-name">AI Eval</div>
          <div class="brand-sub">测试与评估平台</div>
        </div>
        <button
          ref="foldControl"
          class="sidebar-fold"
          :title="folded ? '展开导航' : '收起导航'"
          :aria-label="folded ? '展开导航' : '收起导航'"
          :aria-expanded="!folded"
          @click="toggleNavigation"
        >
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
            <rect x="3" y="4" width="18" height="16" rx="3" />
            <path d="M9 4v16m6-11-3 3 3 3" />
          </svg>
        </button>
      </div>

      <nav class="nav" aria-label="主导航">
        <!-- 分组导航保留权限过滤，折叠时仍提供可读名称。 -->
        <template v-for="group in visibleNavGroups" :key="group.title">
          <div class="nav-group">{{ group.title }}</div>
          <router-link
            v-for="item in group.items"
            :key="item.path"
            :to="item.path"
            :aria-label="item.label"
            :title="folded ? item.label : undefined"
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

      <div class="sidebar-foot">
        <div class="user-card">
          <div class="avatar">{{ userInitial }}</div>
          <div class="user-meta">
            <div class="user-name">{{ auth.user?.username || '' }}</div>
            <div class="user-role">{{ roleLabel }}</div>
          </div>
          <button v-if="isPhone" class="logout-btn" title="修改密码" aria-label="修改密码" @click="closeMobileNavigation(); showChangePwd = true">
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true">
              <rect x="4" y="11" width="16" height="10" rx="2" />
              <path d="M7 11V7a5 5 0 0 1 10 0v4" />
            </svg>
          </button>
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

    <main class="main" :inert="mobileNavOpen">
      <header ref="topbarRef" class="topbar">
        <div class="topbar-left">
          <button ref="phoneControl" class="mobile-nav-toggle" aria-controls="app-sidebar" :aria-expanded="mobileNavOpen" title="打开导航菜单" aria-label="打开导航菜单" @click="toggleNavigation">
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
          <button class="topbar-search-btn" :title="'全局搜索 (' + searchShortcut + ')'" aria-label="全局搜索" @click="searchRef?.open($event.currentTarget)">
            <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round">
              <circle cx="11" cy="11" r="7"></circle>
              <path d="m20 20-3.5-3.5"></path>
            </svg>
            <span class="topbar-search-text">搜索</span>
            <kbd class="topbar-search-kbd">{{ searchShortcut }}</kbd>
          </button>

          <span
            class="data-source-badge"
            :class="api.isMock() ? 'mock' : 'live'"
            :title="api.isMock() ? 'Mock 模式：使用本地数据' : '实时模式：真实连接后端 API'"
          >
            {{ api.isMock() ? '示例 Mock' : '实时 API' }}
          </span>

          <NotificationBell />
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

          <button v-if="!isPhone" class="topbar-icon-btn" title="修改密码" aria-label="修改密码" @click="showChangePwd = true">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
              <rect x="3" y="11" width="18" height="11" rx="2" ry="2"></rect>
              <path d="M7 11V7a5 5 0 0 1 10 0v4"></path>
            </svg>
          </button>
        </div>

        <!-- 长页面阅读进度 -->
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
import { modifierKey } from '../utils/keyboard'
import { computed, ref, h, nextTick, onBeforeUnmount, onMounted, watch, type VNode } from 'vue'
import { isNavigationFailure, useRoute, useRouter } from 'vue-router'
import { useMessage, useDialog } from 'naive-ui'
import { useAuthStore } from '../stores/auth'
import { useThemeStore } from '../stores/theme'
import { api } from '../api/http'
import BrandMark from '../components/common/BrandMark.vue'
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
// 中屏临时展开，手机使用抽屉。只有桌面的显式选择才改变持久化偏好。
const phone = window.matchMedia('(max-width: 768px)')
const compact = window.matchMedia('(max-width: 1200px)')
const isPhone = ref(phone.matches)
const isCompact = ref(compact.matches)
const mobileNavOpen = ref(false)
const folded = computed(() => isCompact.value ? !isPhone.value && !mobileNavOpen.value : theme.collapsed)
const sidebar = ref<HTMLElement>()
const foldControl = ref<HTMLButtonElement>()
const phoneControl = ref<HTMLButtonElement>()
const searchShortcut = modifierKey + ' K'

function syncNavigation() {
  isPhone.value = phone.matches
  isCompact.value = compact.matches
  mobileNavOpen.value = false
}
phone.addEventListener('change', syncNavigation)
compact.addEventListener('change', syncNavigation)
onBeforeUnmount(() => {
  phone.removeEventListener('change', syncNavigation)
  compact.removeEventListener('change', syncNavigation)
})

function revealActiveLink() {
  sidebar.value?.querySelector('.nav-item.active')?.scrollIntoView({ block: 'nearest' })
}
onMounted(revealActiveLink)
watch(() => route.path, revealActiveLink, { flush: 'post' })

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
        'stroke-width': 1.75,
        'stroke-linecap': 'round',
        'stroke-linejoin': 'round',
      },
      [
        h('g', { class: 'ico-duotone', fill: 'currentColor', stroke: 'none' }, fillNodes),
        ...strokeNodes,
      ],
    )
}

const IconPilot = duotoneIcon(
  [h('path', { d: 'M6 4.5h11.5l-2.2 4 2.2 4H6z' })],
  [
    h('path', { d: 'M6 21V4.5M4 21h6' }),
    h('path', { d: 'M6 4.5h11.5l-2.2 4 2.2 4H6z' }),
  ],
)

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
      { path: '/pilot', label: '受控试点', icon: IconPilot },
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
      { path: '/datasets/catalog', label: '数据集目录', icon: IconDatasets },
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
      { path: '/owner/audit', label: '团队审计', icon: IconAudit, roles: OWNER_ROLES },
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
  if (itemPath === '/datasets') return route.path === '/datasets'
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

function toggleNavigation() {
  if (!isCompact.value) {
    theme.toggleCollapsed()
    return
  }
  if (mobileNavOpen.value) return closeMobileNavigation()
  mobileNavOpen.value = true
  void nextTick(() => {
    foldControl.value?.focus({ preventScroll: true })
    revealActiveLink()
  })
}

function closeMobileNavigation() {
  if (!mobileNavOpen.value) return
  mobileNavOpen.value = false
  void nextTick(() => (isPhone.value ? phoneControl : foldControl).value?.focus({ preventScroll: true }))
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
/* 固定主导航，内容区与各工作台独立滚动。 */
.app {
  display: grid;
  grid-template-columns: var(--sidebar-w) minmax(0, 1fr);
  height: 100dvh;
  background: transparent;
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
  position: relative;
  isolation: isolate;
  display: flex;
  flex-direction: column;
  min-height: 0;
  margin: 8px;
  padding: 0 10px 10px;
  overflow: hidden;
  white-space: nowrap;
  background:
    linear-gradient(132deg, color-mix(in srgb, var(--glass-rim-a) 26%, transparent) 0%, transparent 38%),
    var(--glass-sidebar);
  -webkit-backdrop-filter: blur(28px) saturate(175%);
  backdrop-filter: blur(28px) saturate(175%);
  border: 1px solid var(--glass-stroke);
  border-radius: var(--radius-xl);
  box-shadow: var(--glass-shadow);
}
.sidebar::before {
  content: '';
  position: absolute;
  inset: 0;
  z-index: -1;
  pointer-events: none;
  background:
    radial-gradient(72% 32% at 12% 0%, var(--mesh-1) 0%, transparent 72%),
    radial-gradient(64% 34% at 88% 100%, var(--mesh-2) 0%, transparent 76%);
  opacity: 0.40;
}
[data-theme='dark'] .sidebar::before {
  opacity: 0.78;
}
.brand {
  display: flex;
  flex-shrink: 0;
  align-items: center;
  gap: 10px;
  padding: 8px 6px 16px;
}
.brand-name {
  color: var(--text-primary);
  font-size: var(--font-size-xl);
  font-weight: 680;
  line-height: 1.2;
  letter-spacing: -.03em;
}
.brand-sub {
  color: var(--text-secondary);
  font-size: var(--font-size-xs);
}
.app.folded .brand { flex-direction: column; gap: 8px; padding-bottom: 4px; }
.app.folded .brand-text { display: none; }

.nav {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  overflow-x: clip;
  overscroll-behavior: contain;
  padding: 0 3px 10px;
  display: flex;
  flex-direction: column;
  gap: 1px;
}
.nav-group {
  flex-shrink: 0;
  margin: 14px 12px 4px;
  font-size: var(--font-size-sm);
  color: var(--text-tertiary);
}
.nav-group:first-child { margin-top: 0; }
.app.folded .nav-group { margin: 8px; font-size: 0; border-bottom: 1px solid var(--border-default); }

.nav-item {
  position: relative;
  display: flex;
  align-items: center;
  gap: 11px;
  height: 44px;
  flex-shrink: 0;
  padding: 0 12px;
  border-radius: var(--radius-md);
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
  width: 20px;
  height: 20px;
}
.nav-item .nav-ico :deep(.ico-duotone) {
  fill-opacity: .08;
  transition: fill-opacity 0.18s ease;
}
/* 图标按业务分色，当前路由统一以实线、字重和底色标明。 */
.nav-item[href="/agent"], .nav-item[href="/cases"], .nav-item[href="/case-assets"] { --icon-color: var(--c-cases); }
.nav-item[href="/model-compare"], .nav-item[href="/reports"], .nav-item[href="/my-models"] { --icon-color: var(--c-reports); }
.nav-item[href="/case-quality"], .nav-item[href="/datasets"], .nav-item[href="/workspaces"] { --icon-color: var(--c-datasets); }
.nav-item[href="/usage"], .nav-item[href="/memories"] { --icon-color: var(--c-profiles); }
.nav-item[href="/dispatch"], .nav-item[href="/kb"] { --icon-color: var(--c-kb); }
.nav-item:not(.active) .nav-ico { color: var(--icon-color, var(--text-secondary)); }
.nav-item.active::before {
  content: '';
  position: absolute;
  left: 0;
  height: 24px;
  width: 3px;
  border-radius: 0 3px 3px 0;
  background: linear-gradient(180deg, var(--beam-c1), var(--beam-c2), var(--beam-c3));
}
.nav-item.active {
  background: var(--nav-active);
  color: var(--accent-ai);
  font-weight: 600;
  box-shadow: inset 0 1px 0 var(--glass-rim-a), 0 8px 20px -16px rgba(15, 32, 48, 0.32);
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
  padding-top: 8px;
  border-top: 1px solid var(--border-default);
}
.sidebar-fold {
  display: grid;
  place-items: center;
  margin-left: auto;
  width: 32px;
  height: 32px;
  padding: 0;
  border: 0;
  border-radius: var(--radius-md);
  background: transparent;
  color: var(--text-secondary);
}
.sidebar-fold:hover { color: var(--accent-ai); background: var(--fill-hover); }
.folded .sidebar-fold { margin: 0; }
.folded .sidebar-fold svg { transform: scaleX(-1); }

.user-card {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 10px;
  border-radius: var(--radius-lg);
  background: var(--glass-bg);
  border: 1px solid var(--glass-stroke);
  box-shadow: var(--glass-shadow), inset 0 1px 0 var(--glass-rim-a);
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
  background: var(--nav-active);
  color: var(--accent-ai);
  border: 1px solid var(--primary-border);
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
.app.folded .avatar { display: none; }
.app.folded .logout-btn { width: 40px; height: 40px; }

/* 侧栏与主工作区各为独立悬浮玻璃面板，内部卡片继续承担层级。 */
.main {
  position: relative;
  isolation: isolate;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  min-width: 0;
  min-height: 0;
  margin: 8px 8px 8px 0;
  background:
    linear-gradient(132deg, color-mix(in srgb, var(--glass-rim-a) 16%, transparent) 0%, transparent 38%),
    radial-gradient(120% 90% at 100% 0%, color-mix(in srgb, var(--mesh-4) 10%, transparent), transparent 62%),
    var(--bg-main);
  -webkit-backdrop-filter: blur(28px) saturate(175%);
  backdrop-filter: blur(28px) saturate(175%);
  border: 1px solid var(--glass-stroke);
  border-radius: var(--radius-xl);
  box-shadow: var(--glass-shadow);
}
.topbar {
  position: relative;
  height: var(--topbar-h);
  flex: 0 0 var(--topbar-h);
  display: flex;
  align-items: center;
  gap: 14px;
  padding: 0 20px;
  background: var(--glass-bg);
  -webkit-backdrop-filter: blur(24px) saturate(170%);
  backdrop-filter: blur(24px) saturate(170%);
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
  font-weight: 640;
  letter-spacing: -0.025em;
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
  gap: 4px;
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
  height: 2px;
  background: linear-gradient(90deg, var(--beam-c1), var(--beam-c2), var(--beam-c3));
  transform: scaleX(0);
  transform-origin: left center;
  opacity: 0.88;
  pointer-events: none;
}

@media (prefers-reduced-motion: reduce) {
  .topbar-scroll-progress { display: none; }
}

.topbar-search-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 34px;
  padding: 0 8px 0 10px;
  border-radius: var(--radius-pill);
  border: 1px solid var(--border-subtle);
  background: var(--glass-bg);
  color: var(--text-secondary);
  font-size: var(--font-size-sm);
  cursor: pointer;
  box-shadow: inset 0 1px 0 var(--glass-rim-a), 0 6px 18px -16px rgba(15, 32, 48, 0.30);
  transition: border-color 0.15s ease, color 0.15s ease, background-color 0.15s ease;
}
.topbar-search-btn:hover {
  border-color: var(--border-strong);
  color: var(--text-primary);
  background: var(--bg-elevated);
}
.topbar-search-kbd {
  padding: 1px 5px;
  margin-left: 12px;
  border: 1px solid var(--border-subtle);
  border-radius: 6px;
  background: var(--glass-bg-strong);
  color: var(--text-tertiary);
  font: 600 var(--font-size-xs) / 1.4 var(--font-mono);
}

.data-source-badge {
  display: inline-flex;
  align-items: center;
  height: 26px;
  padding: 0 9px;
  margin: 0 8px;
  border-radius: var(--radius-pill);
  border: 1px solid var(--glass-stroke);
  font: 500 var(--font-size-xs) / 1 var(--font-mono);
  white-space: nowrap;
  box-shadow: inset 0 1px 0 var(--glass-rim-a);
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

@supports not ((backdrop-filter: blur(1px)) or (-webkit-backdrop-filter: blur(1px))) {
  .sidebar { background: var(--sidebar-bg); }
  .main { background: var(--bg-canvas); }
  .topbar { background: var(--bg-surface); }
}

/* 中屏展开为覆盖层，保留工作台宽度。手机收起后整栏离开焦点顺序。 */
@media (max-width: 1200px) {
  .app { grid-template-columns: var(--sidebar-w-fold) minmax(0, 1fr); }
  .main { grid-column: 2; }
  .mobile-nav-backdrop {
    display: block;
    position: fixed;
    inset: 0;
    z-index: 40;
    border: 0;
    background: var(--scrim);
  }
  .sidebar.mobile-open {
    position: fixed;
    inset: 8px auto 8px 8px;
    z-index: 41;
    width: min(300px, calc(100vw - 16px));
    margin: 0;
    background: var(--sidebar-bg);
    box-shadow: var(--glass-shadow-float);
  }
  .sidebar.mobile-open .sidebar-fold,
  .sidebar.mobile-open .logout-btn { width: 44px; height: 44px; }
}

@media (max-width: 768px) {
  .app { display: block; }
  .main { height: calc(100% - 16px); margin: 8px; }
  .sidebar:not(.mobile-open) { display: none; }
  .topbar { padding: 0 8px; gap: 4px; }
  .topbar-left { gap: 4px; }
  .topbar-title { font-size: var(--font-size-lg); }
  .topbar-page-actions { flex-shrink: 0; }
  .topbar-page-actions :deep(.btn) { padding: 4px 7px; min-height: 38px; font-size: var(--font-size-sm); }
  .topbar-actions { margin-left: auto; gap: 0; }
  .topbar-search-btn, .mobile-nav-toggle {
    display: grid;
    width: 38px;
    height: 44px;
    flex-shrink: 0;
    padding: 0;
    place-items: center;
    border: 0;
    border-radius: var(--radius-md);
    background: transparent;
    color: var(--text-secondary);
  }
  .topbar-search-btn { box-shadow: none; }
  .topbar-search-btn svg { width: 18px; height: 18px; }
  .topbar-search-text, .topbar-search-kbd, .data-source-badge { display: none; }
  .content {
    padding: 14px 12px;
    padding-bottom: max(16px, env(safe-area-inset-bottom));
  }
  .content.flush { padding: 0; }
}
</style>

<style scoped>
/* 壳层动效增强：背景光晕流动、导航光束巡航、主工作区顶部光带与图标悬停反馈。 */
@keyframes shell-aura-drift {
  0% { transform: translate3d(-1%, -1%, 0) scale(1); opacity: 0.32; }
  50% { transform: translate3d(2%, 2%, 0) scale(1.08); opacity: 0.58; }
  100% { transform: translate3d(-1%, 3%, 0) scale(1.03); opacity: 0.40; }
}

@keyframes shell-progress-flow {
  0% { background-position: 0% 50%; filter: saturate(1); }
  50% { background-position: 100% 50%; filter: saturate(1.3) brightness(1.08); }
  100% { background-position: 0% 50%; filter: saturate(1); }
}

.sidebar::before {
  inset: -18% -8%;
  transform-origin: 30% 20%;
  animation: shell-aura-drift 11s ease-in-out infinite alternate;
  will-change: transform, opacity;
}

.main {
  animation: shell-main-enter 560ms var(--ease-out) both;
}

@keyframes shell-main-enter {
  from { opacity: 0.86; }
  to { opacity: 1; }
}

.main::before {
  content: '';
  position: absolute;
  z-index: 16;
  top: 0;
  right: 0;
  left: 0;
  height: 2px;
  pointer-events: none;
  border-radius: 0;
  background: linear-gradient(
    90deg,
    transparent 0%,
    color-mix(in srgb, var(--beam-c1) 88%, transparent) 24%,
    color-mix(in srgb, var(--beam-c2) 92%, transparent) 50%,
    color-mix(in srgb, var(--beam-c3) 88%, transparent) 76%,
    transparent 100%
  );
  filter: drop-shadow(0 0 8px color-mix(in srgb, var(--beam-c2) 46%, transparent));
  opacity: 0.72;
}

.nav-item {
  isolation: isolate;
}

.nav-item .nav-label,
.nav-item .nav-ico {
  position: relative;
  z-index: 1;
}

.nav-item:not(.active)::after {
  content: '';
  position: absolute;
  inset: 0;
  z-index: 0;
  pointer-events: none;
  border-radius: inherit;
  background: linear-gradient(
    112deg,
    transparent 16%,
    rgba(255, 255, 255, 0.42) 42%,
    rgba(255, 255, 255, 0.10) 56%,
    transparent 76%
  );
  background-size: 220% 100%;
  background-position: 150% 0;
  opacity: 0;
  mix-blend-mode: soft-light;
  transition: opacity 180ms ease, background-position 520ms var(--ease-out);
}

.nav-item:not(.active):hover::after {
  opacity: 0.62;
  background-position: -30% 0;
}

[data-theme='dark'] .nav-item:not(.active)::after {
  background-image: linear-gradient(
    112deg,
    transparent 16%,
    rgba(255, 255, 255, 0.13) 42%,
    rgba(226, 212, 183, 0.08) 56%,
    transparent 76%
  );
  opacity: 0;
}
[data-theme='dark'] .nav-item:not(.active):hover::after { opacity: 0.9; }

.nav-item.active::before {
  box-shadow: 0 0 14px color-mix(in srgb, var(--beam-c2) 42%, transparent);
}

.nav-item.active {
  box-shadow:
    inset 0 1px 0 var(--glass-rim-a),
    0 8px 20px -16px rgba(15, 32, 48, 0.32),
    0 0 18px -12px var(--beam-c1);
}

.topbar-scroll-progress {
  background-size: 220% 100%;
  box-shadow: 0 0 12px color-mix(in srgb, var(--beam-c2) 38%, transparent);
}
.topbar.is-scrolled .topbar-scroll-progress {
  animation: shell-progress-flow 3.8s ease-in-out infinite;
}

.topbar-icon-btn svg,
.topbar-search-btn svg {
  transition: transform 220ms var(--ease-out), color 180ms ease;
}

.topbar-icon-btn:hover:not(:disabled) svg {
  transform: scale(1.1) rotate(-6deg);
}

.topbar-icon-btn:active:not(:disabled) svg {
  transform: scale(0.92);
}

.topbar-search-btn {
  transition: border-color 180ms ease, color 180ms ease, background-color 180ms ease, box-shadow 220ms ease;
}

.topbar-search-btn:hover {
  box-shadow: var(--shadow-sm), 0 0 22px -10px var(--accent-info);
}

.user-card {
  transition: border-color 200ms ease, box-shadow 220ms ease, transform 220ms var(--ease-out);
}

.user-card:hover {
  border-color: color-mix(in srgb, var(--glass-rim-a) 80%, var(--accent-ai) 20%);
  box-shadow: var(--glass-shadow-float);
  transform: translateY(-1px);
}

.data-source-badge.live {
  background-image: linear-gradient(100deg, transparent 20%, rgba(255, 255, 255, 0.46) 48%, transparent 74%);
  background-size: 220% 100%;
  animation: shell-progress-flow 4.2s ease-in-out infinite;
}

@media (prefers-reduced-motion: reduce) {
  .sidebar::before,
  .main,
  .topbar-scroll-progress,
  .data-source-badge.live {
    animation: none !important;
  }

  .nav-item::after,
  .topbar-icon-btn svg,
  .topbar-search-btn,
  .user-card {
    transition: none !important;
  }

  .user-card:hover,
  .topbar-icon-btn:hover svg {
    transform: none !important;
  }
}
</style>
