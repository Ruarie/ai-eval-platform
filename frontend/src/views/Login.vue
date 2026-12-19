<template>
  <div class="login-wrapper">
    <!-- 顶部状态栏浮动健康指示（保留免密健康探测） -->
    <div class="login-status-floating" role="status" :class="healthState">
      <span class="status-badge">
        <span class="status-dot"></span>
        API
      </span>
      <span class="status-text">{{ agentStatusText }}</span>
    </div>

    <!-- 登录表单与平台介绍 -->
    <div
      class="login-main-card glass-specular"
      :class="{
        'is-shaking': isShaking,
        'is-success-exit': isSuccessExit,
      }"
    >
      <!-- 左侧：AI 品牌介绍与科技插画区域（桌面端展示） -->
      <div class="login-left-pane">
        <!-- 品牌标识与版本 -->
        <div class="left-brand-row stagger-item stagger-1">
          <div class="brand-badge-box">
            <BrandMark />
            <span class="brand-name">AI Eval</span>
          </div>
          <span class="brand-ver-tag" :title="buildTooltip">{{ buildTag }}</span>
        </div>

        <!-- 主标题 -->
        <h1 class="left-hero-title stagger-item stagger-2">
          <span class="ai-text">AI</span> 测试与评估平台
        </h1>

        <!-- 平台工作流简述 -->
        <p class="left-hero-desc stagger-item stagger-3">
          从需求文档生成测试用例，人工审核后确认入库。
        </p>

        <div class="login-flow-rail stagger-item stagger-3" aria-label="用例生成闭环">
          <span class="login-flow-step"><i class="login-flow-dot emerald"></i>需求解析</span>
          <span class="login-flow-line" aria-hidden="true"></span>
          <span class="login-flow-step"><i class="login-flow-dot amber"></i>用例生成</span>
          <span class="login-flow-line" aria-hidden="true"></span>
          <span class="login-flow-step"><i class="login-flow-dot rose"></i>人工入库</span>
        </div>

        <!-- 需求文档、用例清单与审核标记，使用主题色适配明暗模式。 -->
        <svg class="login-illustration" viewBox="0 0 420 256" fill="none" aria-hidden="true">
          <defs>
            <linearGradient id="review-badge" x1="0" y1="0" x2=".85" y2="1">
              <stop stop-color="var(--brand-light)" />
              <stop offset="1" stop-color="var(--accent-solid)" />
            </linearGradient>
            <pattern id="review-grid" width="18" height="18" patternUnits="userSpaceOnUse">
              <circle cx="2" cy="2" r="1" fill="var(--primary-border)" />
            </pattern>
          </defs>
          <rect x="4" y="10" width="412" height="222" fill="url(#review-grid)" />
          <g stroke="var(--primary-border)" stroke-width="1.4">
            <path d="M29 183h127m169-93h63V55m-19 107h26v27" stroke-dasharray="4 5" />
            <circle cx="24" cy="183" r="5" fill="var(--bg-main)" />
            <circle cx="388" cy="50" r="5" fill="var(--bg-main)" />
          </g>
          <g transform="translate(56 70) rotate(-11 73 78)" class="login-sheet">
            <rect width="136" height="158" rx="13" fill="var(--bg-main)" stroke="var(--primary-border)" />
            <path d="M22 22h26v29H22zM27 31h16m-16 6h16m-16 6h10" stroke="var(--accent-ai)" stroke-width="2.4" stroke-linejoin="round" />
            <path d="M24 72h76M24 91h81m-81 19h56m-56 19h68" stroke="var(--border-strong)" stroke-width="6" stroke-linecap="round" />
          </g>
          <g class="login-sheet">
            <rect x="137" y="29" width="202" height="191" rx="17" fill="var(--bg-card)" stroke="var(--primary-border)" />
            <path d="M137 46q0-17 17-17h168q17 0 17 17v23H137z" fill="var(--accent-solid)" />
            <g fill="var(--brand-light)"><circle cx="158" cy="49" r="4" /><circle cx="172" cy="49" r="4" opacity=".7" /><circle cx="186" cy="49" r="4" opacity=".45" /></g>
            <path d="M270 49h46" stroke="var(--brand-ink)" opacity=".65" stroke-width="4" stroke-linecap="round" />
            <g v-for="i in 3" :key="i" :transform="'translate(158 ' + (90 + (i-1)*40) + ')'">
              <rect width="22" height="22" rx="6" fill="var(--primary-weak)" />
              <path d="m6 11 3.5 3.5L16 8" stroke="var(--accent-ai)" stroke-width="2.4" stroke-linejoin="round" stroke-linecap="round" />
              <rect x="34" y="3" :width="i === 2 ? 76 : 103" height="6" rx="3" fill="var(--text-secondary)" opacity=".8" />
              <rect x="34" y="15" :width="i === 1 ? 62 : 82" height="4" rx="2" fill="var(--border-strong)" />
            </g>
          </g>
          <g class="login-sheet">
            <circle cx="331" cy="191" r="43" fill="url(#review-badge)" stroke="var(--bg-surface)" stroke-width="6" />
            <path d="m312 191 13 13 25-26" stroke="var(--brand-ink)" stroke-width="7" stroke-linecap="round" stroke-linejoin="round" />
          </g>
          <path d="M93 13q2 21 23 23-21 2-23 23-2-21-23-23 21-2 23-23Z" fill="var(--accent-ai)" />
          <path d="M65 7q1 10 11 11-10 1-11 11-1-10-11-11 10-1 11-11Z" fill="var(--c-kb)" />
        </svg>
      </div>

      <!-- 右侧：本地账号登录 -->
      <div class="login-right-pane">
        <!-- 移动端专属品牌顶部栏（仅在窄屏下展示，保持平台品牌识别度） -->
        <div class="mobile-brand-header">
          <div class="mobile-brand-row">
            <div class="brand-badge-box">
              <BrandMark />
              <span class="brand-name">AI Eval</span>
            </div>
            <span class="brand-ver-tag" :title="buildTooltip">{{ buildTag }}</span>
          </div>
          <h1 class="mobile-brand-title">
            <span class="ai-text">AI</span> 测试与评估平台
          </h1>
          <p class="mobile-brand-desc">
            需求解析 · 用例生成 · 草稿审核
          </p>
        </div>

        <!-- 欢迎标语 -->
        <div class="right-header">
          <h2 class="right-title">欢迎回来</h2>
          <p class="right-subtitle">使用平台账号登录工作台</p>
        </div>

        <!-- 账号密码登录：平台当前仅提供本地账号，不展示未接入的 SSO 入口。 -->
        <div class="tab-content-wrapper">
          <!-- 账号密码表单视图 -->
          <div class="tab-panel tab-panel-enter">
            <form class="login-form" @submit.prevent="submitLogin">
              <!-- 用户名输入框 -->
              <div class="form-field" :class="{ 'has-error': inputErrors.username }">
                <label class="field-label" for="login-username">用户名</label>
                <div class="input-shell" :class="{ 'is-focused': isUserFocused, 'is-filled': !!username }">
                  <span class="input-prefix-icon">
                    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                      <path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"></path>
                      <circle cx="12" cy="7" r="4"></circle>
                    </svg>
                  </span>
                  <input
                    id="login-username"
                    ref="usernameInputRef"
                    v-model="username"
                    type="text"
                    class="native-input"
                    placeholder="请输入用户名"
                    autocomplete="username"
                    :disabled="loading"
                    @focus="handleFieldFocus('user')"
                    @blur="handleFieldBlur('user')"
                    @input="clearFieldError('username')"
                  />
                </div>
                <div v-if="inputErrors.username" class="field-error-text">
                  {{ inputErrors.username }}
                </div>
              </div>

              <!-- 密码输入框 -->
              <div class="form-field" :class="{ 'has-error': inputErrors.password }">
                <label class="field-label" for="login-password">密码</label>
                <div class="input-shell" :class="{ 'is-focused': isPassFocused, 'is-filled': !!password }">
                  <span class="input-prefix-icon">
                    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                      <rect x="3" y="11" width="18" height="11" rx="2" ry="2"></rect>
                      <path d="M7 11V7a5 5 0 0 1 10 0v4"></path>
                    </svg>
                  </span>
                  <input
                    id="login-password"
                    ref="passwordInputRef"
                    v-model="password"
                    :type="showPassword ? 'text' : 'password'"
                    class="native-input"
                    placeholder="请输入密码"
                    autocomplete="current-password"
                    :disabled="loading"
                    @focus="handleFieldFocus('pass')"
                    @blur="handleFieldBlur('pass')"
                    @input="clearFieldError('password')"
                  />
                  <button
                    type="button"
                    class="password-toggle-btn"
                    title="显示/隐藏密码"
                    :aria-pressed="showPassword"
                    :aria-label="showPassword ? '隐藏密码' : '显示密码'"
                    @click="togglePasswordVisible"
                  >
                    <svg v-if="showPassword" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                      <path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8z"></path>
                      <circle cx="12" cy="12" r="3"></circle>
                    </svg>
                    <svg v-else width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                      <path d="M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-11-8-11-8a18.45 18.45 0 0 1 5.06-5.94M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 3.19m-6.72-1.07a3 3 0 1 1-4.24-4.24"></path>
                      <line x1="1" y1="1" x2="23" y2="23"></line>
                    </svg>
                  </button>
                </div>
                <div v-if="inputErrors.password" class="field-error-text">
                  {{ inputErrors.password }}
                </div>
              </div>

              <!-- 记住我与忘记密码 -->
              <div class="form-aux-row">
                <label
                  class="remember-label"
                  title="勾选后关闭浏览器仍保持本次登录，直到登录过期；取消后关闭浏览器即需要重新登录。只记住用户名，不保存密码。"
                >
                  <input v-model="rememberMe" type="checkbox" class="native-checkbox" />
                  <span class="custom-checkbox" :class="{ 'is-checked': rememberMe }">
                    <svg width="10" height="10" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3.5" stroke-linecap="round" stroke-linejoin="round">
                      <polyline points="20 6 9 17 4 12"></polyline>
                    </svg>
                  </span>
                  <span class="checkbox-text">记住我</span>
                </label>

                <button
                  type="button"
                  class="forgot-link-btn"
                  @click="showForgotModal = true"
                >
                  忘记密码？
                </button>
              </div>

              <!-- 统一全局登录错误提示 -->
              <div v-if="globalErrorMsg" class="login-error-banner" role="alert">
                <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                  <circle cx="12" cy="12" r="10"></circle>
                  <line x1="12" y1="8" x2="12" y2="12"></line>
                  <line x1="12" y1="16" x2="12.01" y2="16"></line>
                </svg>
                <span>{{ globalErrorMsg }}</span>
              </div>

              <!-- 核心登录提交按钮 -->
              <button
                type="submit"
                class="login-submit-btn"
                :class="{
                  'is-loading': loading,
                  'is-success': isLoginSuccess,
                }"
                :disabled="loading || isLoginSuccess"
              >
                <span v-if="!loading && !isLoginSuccess" class="btn-inner-text">
                  登 录
                </span>
                <span v-else-if="loading" class="btn-inner-loading">
                  <svg class="spinner-icon" viewBox="0 0 24 24" fill="none">
                    <circle cx="12" cy="12" r="10" stroke="rgba(255, 255, 255, 0.25)" stroke-width="3"></circle>
                    <path d="M12 2a10 10 0 0 1 10 10" stroke="currentColor" stroke-width="3" stroke-linecap="round"></path>
                  </svg>
                  <span>{{ aiStepText }}</span>
                </span>
                <span v-else-if="isLoginSuccess" class="btn-inner-success">
                  <svg class="success-check-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round">
                    <polyline points="20 6 9 17 4 12"></polyline>
                  </svg>
                  <span>登录成功</span>
                </span>
              </button>
            </form>
          </div>

        </div>

        <!-- 注册引导入口 -->
        <div class="register-prompt-row">
          <span>还没有账号？</span>
          <button type="button" class="register-link-btn" @click="showRegisterModal = true">如何申请账号</button>
        </div>
      </div>
    </div>

    <!-- 底部版权说明 -->
    <div class="login-page-footer">
      © 2024–{{ new Date().getFullYear() }} AI Eval
    </div>

    <!-- 弹窗 1：忘记密码 / 重置说明 -->
    <n-modal
      v-model:show="showForgotModal"
      preset="card"
      title="找回密码 / 账号指引"
      class="custom-dialog-modal"
      style="width: 480px; max-width: calc(100vw - 32px);"
    >
      <div class="dialog-content-body">
        <!-- 不在前端源码或生产产物中保留任何演示账号/明文口令；由管理员线下发放。 -->
        <p class="dialog-sub-tip">如您已修改过个人密码并遗忘，请联系系统管理员或通过团队内部审批流申请重置。</p>
      </div>
      <template #footer>
        <div style="display: flex; justify-content: flex-end">
          <n-button type="primary" @click="showForgotModal = false">知道了</n-button>
        </div>
      </template>
    </n-modal>

    <!-- 弹窗 2：账号申请说明 -->
    <n-modal
      v-model:show="showRegisterModal"
      preset="card"
      title="账号申请"
      class="custom-dialog-modal"
      style="width: 440px; max-width: calc(100vw - 32px);"
    >
      <div class="dialog-content-body">
        <p class="dialog-p">AI 测试与评估平台采用内部安全接入授权机制，不开放公网自助注册。</p>
        <p class="dialog-sub-tip">新成员请联系所在项目组负责人或平台管理员申请账号。</p>
      </div>
      <template #footer>
        <div style="display: flex; justify-content: flex-end">
          <n-button type="primary" @click="showRegisterModal = false">好的</n-button>
        </div>
      </template>
    </n-modal>

  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted, nextTick } from 'vue'
import BrandMark from '../components/common/BrandMark.vue'
import { useRoute, useRouter } from 'vue-router'
import { safeLoginReturn } from '../utils/loginReturn'
import { pathAllowedForRole, roleHome } from '../utils/roleAccess'
import { useMessage, NModal, NButton } from 'naive-ui'
import { useAuthStore } from '../stores/auth'
import { ApiError } from '../api/http'

/** 路由与状态管理 */
const router = useRouter()
const route = useRoute()
const message = useMessage()
const auth = useAuthStore()

/** 构建版本标识：短哈希 + 构建日期（北京时间），悬停查看完整信息 */
const buildCommit = __BUILD_VERSION__
const buildDate = new Date(__BUILD_TIME__)
const buildTimeLabel = Number.isNaN(buildDate.getTime())
  ? ''
  : buildDate.toLocaleString('zh-CN', {
      timeZone: 'Asia/Shanghai',
      hour12: false,
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
    })
const buildTag = buildTimeLabel ? `${buildCommit.slice(0, 8)} · ${buildTimeLabel.slice(5, 10)}` : buildCommit.slice(0, 8)
const buildTooltip = `前端构建\n版本：${buildCommit}\n构建时间：${buildTimeLabel || '未知'}（北京时间）`

/** 只在本机记住用户名，密码绝不写入存储。 */
const REMEMBERED_USERNAME_KEY = 'aieval_remembered_username'

function readRememberedUsername(): string {
  try {
    return (localStorage.getItem(REMEMBERED_USERNAME_KEY) || '').trim()
  } catch {
    return ''
  }
}

function persistRememberedUsername(name: string, remember: boolean) {
  try {
    if (remember) localStorage.setItem(REMEMBERED_USERNAME_KEY, name)
    else localStorage.removeItem(REMEMBERED_USERNAME_KEY)
  } catch {
    // 隐私模式或存储被禁用时仍允许本次登录。
  }
}

/** 表单输入数据 */
// 仅开发环境、且没有已记住用户名时预填默认账号，避免生产登录页公开默认凭据。
const isDev = import.meta.env.DEV
const rememberedUsername = readRememberedUsername()
const username = ref(rememberedUsername || (isDev ? 'admin' : ''))
const password = ref(isDev && !rememberedUsername ? 'admin123' : '')
const rememberMe = ref(true)
const showPassword = ref(false)

/** Focus 焦点状态 */
const isUserFocused = ref(false)
const isPassFocused = ref(false)

/** 验证与加载状态机 */
const loading = ref(false)
const isLoginSuccess = ref(false)
const isShaking = ref(false)
const isSuccessExit = ref(false)
const globalErrorMsg = ref('')
const aiStepText = ref('正在登录...')

/** 输入错误字段映射 */
const inputErrors = reactive({
  username: '',
  password: '',
})

/** DOM 引用 */
const usernameInputRef = ref<HTMLInputElement | null>(null)
const passwordInputRef = ref<HTMLInputElement | null>(null)

/** 弹窗控制 */
const showForgotModal = ref(false)
const showRegisterModal = ref(false)

/** 状态行：免密健康探测状态；探测完成前显示检测中，不能用预设文案伪装已连通 */
const agentStatusText = ref('正在检测服务状态…')

const healthState = ref<'checking' | 'online' | 'offline'>('checking')

/** 焦点处理 */
function handleFieldFocus(type: 'user' | 'pass') {
  if (type === 'user') isUserFocused.value = true
  if (type === 'pass') isPassFocused.value = true
}

function handleFieldBlur(type: 'user' | 'pass') {
  if (type === 'user') isUserFocused.value = false
  if (type === 'pass') isPassFocused.value = false
}

/** 清理单个字段错误 */
function clearFieldError(field: 'username' | 'password') {
  inputErrors[field] = ''
  globalErrorMsg.value = ''
}

/** 密码显隐切换动画 */
function togglePasswordVisible() {
  showPassword.value = !showPassword.value
}

/** 登录页健康探测：未登录状态下调用免密健康接口；/api/health 只证明 API 可服务，不宣称调度器状态 */
async function loadAgentStatus() {
  try {
    const res = await fetch('/api/health')
    healthState.value = res.ok ? 'online' : 'offline'
    agentStatusText.value = res.ok ? '后端服务连接正常' : `后端服务异常（HTTP ${res.status}）`
  } catch {
    healthState.value = 'offline'
    agentStatusText.value = '无法连接后端服务'
  }
}

/** 触发轻量震动反馈 */
function triggerShake() {
  isShaking.value = true
  setTimeout(() => {
    isShaking.value = false
  }, 220)
}

/** 阶段式 AI 验证模拟延时辅助函数 */
function wait(ms: number) {
  return new Promise((resolve) => setTimeout(resolve, ms))
}

/** 核心登录提交。回车由表单统一触发，进行中再次调用直接忽略。 */
async function submitLogin() {
  if (loading.value || isLoginSuccess.value) return
  let hasError = false
  const trimmedUser = username.value.trim()

  if (!trimmedUser) {
    inputErrors.username = '请输入用户名'
    hasError = true
  }
  if (!password.value) {
    inputErrors.password = '请输入密码'
    hasError = true
  }

  if (hasError) {
    triggerShake()
    nextTick(() => {
      if (!trimmedUser && usernameInputRef.value) {
        usernameInputRef.value.focus()
      } else if (!password.value && passwordInputRef.value) {
        passwordInputRef.value.focus()
      }
    })
    return
  }

  globalErrorMsg.value = ''
  loading.value = true
  isLoginSuccess.value = false
  // 只展示真实登录请求，不再插入「连接 Agent / 加载工作空间」这类尚未发生的步骤。
  aiStepText.value = '正在登录...'

  try {
    const user = await auth.login(trimmedUser, password.value, rememberMe.value)
    // 失败时保留原记住的用户名，避免一次输错就把本机记录清掉。
    persistRememberedUsername(trimmedUser, rememberMe.value)

    loading.value = false
    isLoginSuccess.value = true
    message.success(`欢迎回来，${user.username}`)

    // 成功勾与离场过渡仍保留，时长对齐卡片 opacity 过渡，不再额外空等。
    await wait(160)
    isSuccessExit.value = true
    await wait(300)
    const requested = safeLoginReturn(route.query.returnTo)
    const destination = requested && pathAllowedForRole(requested, user.role)
      ? requested
      : roleHome(user.role)
    void router.push(destination)
  } catch (error) {
    loading.value = false
    isLoginSuccess.value = false
    globalErrorMsg.value = loginErrorMessage(error)
    triggerShake()
  }
}

/** 登录失败文案：区分凭据错误、账号禁用与服务不可达，避免网络故障被误报成「密码错误」。 */
function loginErrorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 401) return '用户名或密码错误，请重新输入'
    if (error.status === 403) return '账号已被禁用或无权登录，请联系管理员'
    if (error.status === 429) return '尝试过于频繁，请稍后再试'
    if (error.status && error.status >= 500) return '服务暂时不可用，请稍后重试'
    return error.message || '登录失败，请稍后重试'
  }
  return '网络异常，无法连接服务端，请检查网络后重试'
}

onMounted(loadAgentStatus)
</script>

<style scoped>
/* ==========================================================================
   登录页在矮窗口及软键盘弹起时独立滚动
   ========================================================================== */
.login-wrapper {
  position: relative;
  isolation: isolate;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: safe center;
  height: 100dvh;
  overflow-y: auto;
  padding: 72px 16px 30px;
  background: transparent;
  animation: page-fade-in 360ms var(--ease-out) forwards;
  overflow-x: clip;
  box-sizing: border-box;
}
.login-wrapper::before {
  content: '';
  position: fixed;
  inset: 0;
  z-index: 0;
  pointer-events: none;
  background-image:
    linear-gradient(var(--grid-line) 1px, transparent 1px),
    linear-gradient(90deg, var(--grid-line) 1px, transparent 1px);
  background-size: 44px 44px;
  -webkit-mask-image: radial-gradient(ellipse 82% 78% at 50% 46%, #000 12%, transparent 82%);
  mask-image: radial-gradient(ellipse 82% 78% at 50% 46%, #000 12%, transparent 82%);
}

@keyframes page-fade-in {
  from {
    opacity: 0;
  }
  to {
    opacity: 1;
  }
}

/* 顶部状态浮条 */
.login-status-floating {
  position: absolute;
  top: 20px;
  right: 28px;
  z-index: 10;
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 5px 14px;
  background: var(--glass-bg);
  -webkit-backdrop-filter: blur(22px) saturate(170%);
  backdrop-filter: blur(22px) saturate(170%);
  border: 1px solid var(--glass-stroke);
  border-radius: var(--radius-pill);
  box-shadow: var(--glass-shadow), inset 0 1px 0 var(--glass-rim-a);
}

.status-badge {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: var(--font-size-xs);
  font-weight: 600;
  color: var(--text-secondary);
  letter-spacing: 0.04em;
}

.status-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: currentColor;
}
.online .status-badge { color: var(--c-success); }
.offline .status-badge, .offline .status-text { color: var(--c-danger); }

.status-text {
  font-family: var(--font-mono);
  font-size: var(--font-size-xs);
  color: var(--text-secondary);
}

/* ==========================================================================
   登录卡片
   ========================================================================== */
.login-main-card {
  position: relative;
  z-index: 2;
  display: grid;
  flex: none;
  grid-template-columns: minmax(0, 0.84fr) minmax(0, 1.16fr);
  width: 1080px;
  max-width: 100%;
  min-height: 610px;
  background: var(--glass-fill);
  -webkit-backdrop-filter: blur(38px) saturate(185%);
  backdrop-filter: blur(38px) saturate(185%);
  border: 1px solid var(--glass-stroke);
  border-radius: var(--r-glass);
  box-shadow:
    0 44px 112px -38px rgba(15, 32, 48, 0.44),
    0 8px 26px -12px rgba(15, 32, 48, 0.12),
    inset 0 1.5px 1px rgba(255, 255, 255, 0.94),
    inset 0 -1.5px 2px var(--glass-rim-bottom);
  overflow: hidden;
  animation: card-enter 560ms var(--ease-cinema) 60ms both;
  transition: transform 180ms var(--ease-out), opacity 300ms ease;
  box-sizing: border-box;
}
[data-theme='dark'] .login-main-card {
  box-shadow:
    0 46px 120px -34px rgba(0, 0, 0, 0.86),
    inset 0 1px 0 rgba(255, 255, 255, 0.28),
    inset 0 -1px 0 rgba(0, 0, 0, 0.62);
}

@keyframes card-enter {
  from {
    opacity: 0;
    filter: blur(12px);
    transform: translateY(12px) scale(0.992);
  }
  to {
    opacity: 1;
    filter: blur(0);
    transform: translateY(0) scale(1);
  }
}

.login-main-card.is-success-exit {
  opacity: 0;
  transform: translateY(-8px) scale(0.99);
}

.login-main-card.is-shaking {
  animation: card-shake 180ms cubic-bezier(0.36, 0.07, 0.19, 0.97) both;
}

@keyframes card-shake {
  0%, 100% { transform: translateX(0); }
  25% { transform: translateX(-3px); }
  75% { transform: translateX(3px); }
}

/* ==========================================================================
   左侧品牌与特性展示区 (桌面端)
   ========================================================================== */
.login-left-pane {
  position: relative;
  isolation: isolate;
  overflow: hidden;
  display: flex;
  flex-direction: column;
  padding: 44px 34px 32px 46px;
  background:
    radial-gradient(60% 48% at 8% 8%, var(--mesh-1) 0%, transparent 72%),
    radial-gradient(52% 44% at 94% 94%, var(--mesh-2) 0%, transparent 74%),
    linear-gradient(155deg, rgba(255, 255, 255, 0.26) 0%, rgba(255, 255, 255, 0.035) 100%);
  border-right: 1px solid var(--glass-stroke);
}
.login-left-pane::before {
  content: '';
  position: absolute;
  inset: 0;
  z-index: -1;
  pointer-events: none;
  background: linear-gradient(132deg, rgba(255, 255, 255, 0.38) 0%, rgba(255, 255, 255, 0.07) 34%, transparent 62%);
}
[data-theme='dark'] .login-left-pane::before {
  background: linear-gradient(135deg, rgba(255, 255, 255, 0.075) 0%, transparent 48%);
}

.stagger-item {
  animation: stagger-in 340ms var(--ease-out) both;
}

.stagger-1 { animation-delay: 50ms; }
.stagger-2 { animation-delay: 110ms; }
.stagger-3 { animation-delay: 170ms; }
@keyframes stagger-in {
  from {
    opacity: 0;
    transform: translateX(-12px);
  }
  to {
    opacity: 1;
    transform: translateX(0);
  }
}

.left-brand-row {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 34px;
}

.brand-badge-box {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}

.brand-name {
  font-size: var(--font-size-xl);
  font-weight: 700;
  letter-spacing: -0.025em;
}

.brand-ver-tag {
  display: inline-block;
  padding: 2px 9px;
  font-family: var(--font-mono);
  font-size: var(--font-size-xs);
  font-weight: 600;
  color: var(--accent-ai);
  background: var(--primary-weak);
  border: 1px solid var(--primary-border);
  border-radius: var(--radius-pill);
}

.left-hero-title {
  max-width: 8.6em;
  font-size: clamp(32px, 3.5vw, 48px);
  font-weight: 300;
  color: var(--text-primary);
  margin: 0 0 14px 0;
  letter-spacing: -0.03em;
  line-height: 1.16;
  text-wrap: balance;
}

.ai-text {
  color: var(--accent-ai);
  font-weight: 700;
}

.left-hero-desc {
  font-size: var(--font-size-base);
  color: var(--text-secondary);
  margin: 0 0 18px 0;
  line-height: 1.6;
  max-width: 28em;
}

.login-flow-rail {
  display: flex;
  align-items: center;
  gap: 7px;
  margin: 0 0 14px;
  color: var(--text-secondary);
  font-size: var(--font-size-xs);
  white-space: nowrap;
}

.login-flow-step {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-height: 28px;
  padding: 3px 10px;
  border: 1px solid var(--glass-stroke);
  border-radius: var(--radius-pill);
  background: var(--glass-bg);
  box-shadow: inset 0 1px 0 var(--glass-rim-a);
}

.login-flow-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: currentColor;
  box-shadow: 0 0 10px currentColor;
}
.login-flow-dot.emerald { color: var(--beam-c1); }
.login-flow-dot.amber { color: var(--beam-c2); }
.login-flow-dot.rose { color: var(--beam-c3); }

.login-flow-line {
  flex: 1 1 8px;
  min-width: 8px;
  height: 1px;
  background: linear-gradient(90deg, var(--hairline), transparent);
}

.login-illustration {
  width: 100%;
  max-width: 460px;
  margin: auto auto -4px;
  animation: lens-focus 760ms var(--ease-cinema) 180ms both;
}
@keyframes lens-focus {
  from {
    opacity: 0;
    filter: blur(14px);
    transform: translateY(12px) scale(0.955);
  }
  to {
    opacity: 1;
    filter: blur(0);
    transform: none;
  }
}
.login-sheet { filter: drop-shadow(0 9px 10px var(--border-subtle)); }

.login-right-pane {
  display: flex;
  flex-direction: column;
  justify-content: center;
  padding: 48px 54px;
  background: var(--glass-fill-strong);
  -webkit-backdrop-filter: blur(30px) saturate(170%);
  backdrop-filter: blur(30px) saturate(170%);
  box-sizing: border-box;
}

.mobile-brand-header {
  display: none;
  flex-direction: column;
  align-items: center;
  text-align: center;
  margin-bottom: 20px;
  padding-bottom: 16px;
  border-bottom: 1px dashed var(--border-subtle);
}

.mobile-brand-row {
  display: inline-flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 8px;
}

.mobile-brand-title {
  font-size: 20px;
  font-weight: 750;
  color: var(--text-primary);
  margin: 0 0 4px 0;
  letter-spacing: -0.015em;
}

.mobile-brand-desc {
  font-size: var(--font-size-xs);
  color: var(--text-secondary);
  margin: 0;
}

.right-header {
  margin-bottom: 24px;
}

.right-title {
  font-size: 28px;
  font-weight: 650;
  color: var(--text-primary);
  margin: 0 0 8px 0;
  letter-spacing: -0.03em;
}

.right-subtitle {
  font-size: var(--font-size-md);
  color: var(--text-secondary);
  margin: 0;
}

.tab-content-wrapper {
  position: relative;
}

.tab-panel-enter {
  animation: panel-fade-in 200ms var(--ease-out) both;
}

@keyframes panel-fade-in {
  from {
    opacity: 0;
    transform: translateX(8px);
  }
  to {
    opacity: 1;
    transform: translateX(0);
  }
}

.login-form {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.form-field {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.field-label {
  font-size: var(--font-size-md);
  font-weight: 500;
  color: var(--text-secondary);
}

.input-shell {
  position: relative;
  display: flex;
  align-items: center;
  height: 48px;
  padding: 0 13px;
  background: var(--glass-bg-strong);
  border: 1px solid var(--border-strong);
  border-radius: 12px;
  box-shadow: inset 0 1px 0 var(--glass-rim-a);
  transition: border-color 160ms ease, box-shadow 160ms ease, background-color 160ms ease;
}

.input-shell:hover {
  border-color: var(--border-strong);
}

.input-shell.is-focused {
  background: var(--glass-strong);
  border-color: var(--accent-ai);
  box-shadow: var(--focus-ring);
}

.form-field.has-error .input-shell {
  border-color: var(--c-danger);
  box-shadow: 0 0 0 3px var(--t-danger);
}

.input-prefix-icon {
  display: grid;
  place-items: center;
  color: var(--text-tertiary);
  margin-right: 8px;
  transition: color 160ms ease, transform 160ms ease;
  flex-shrink: 0;
}

.input-shell.is-focused .input-prefix-icon {
  color: var(--accent-ai);
  transform: scale(1.04);
}

.native-input {
  flex: 1;
  width: 100%;
  height: 100%;
  border: none;
  outline: none;
  background: transparent;
  font-size: var(--font-size-base);
  color: var(--text-primary);
}

.native-input:focus-visible { box-shadow: none; }
.native-input::placeholder {
  color: var(--text-tertiary);
}

.password-toggle-btn {
  display: grid;
  place-items: center;
  background: transparent;
  border: none;
  color: var(--text-tertiary);
  min-width: 36px;
  min-height: 36px;
  cursor: pointer;
  border-radius: var(--radius-pill);
  transition: color 150ms ease, transform 160ms var(--ease-out);
  -webkit-tap-highlight-color: transparent;
  flex-shrink: 0;
}

.password-toggle-btn:hover {
  color: var(--text-primary);
}

.password-toggle-btn:active {
  transform: scale(0.92);
}

.field-error-text {
  font-size: var(--font-size-sm);
  color: var(--c-danger);
  animation: error-slip-in 160ms var(--ease-out) both;
}

@keyframes error-slip-in {
  from {
    opacity: 0;
    transform: translateY(-3px);
  }
  to {
    opacity: 1;
    transform: translateY(0);
  }
}

.form-aux-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-top: -2px;
}

.remember-label {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  cursor: pointer;
  user-select: none;
  padding: 4px 0;
  -webkit-tap-highlight-color: transparent;
}

.native-checkbox {
  position: absolute;
  opacity: 0;
  pointer-events: none;
}

.custom-checkbox {
  display: grid;
  place-items: center;
  width: 16px;
  height: 16px;
  border: 1px solid var(--border-strong);
  border-radius: 5px;
  background: var(--bg-surface);
  color: var(--btn-primary-fg);
  transition: transform 180ms var(--ease-out), background-color 150ms ease, border-color 150ms ease;
  flex-shrink: 0;
}

.native-checkbox:focus-visible + .custom-checkbox { box-shadow: var(--focus-ring); }
.custom-checkbox:not(.is-checked) svg { visibility: hidden; }
.custom-checkbox.is-checked {
  background: var(--btn-primary-bg);
  border-color: var(--btn-primary-bg);
}

.checkbox-text {
  font-size: var(--font-size-sm);
  color: var(--text-secondary);
}

.forgot-link-btn {
  font-size: var(--font-size-sm);
  color: var(--accent-ai);
  background: transparent;
  border: none;
  cursor: pointer;
  padding: 4px 0;
  transition: opacity 150ms ease;
  -webkit-tap-highlight-color: transparent;
}

.forgot-link-btn:hover {
  opacity: 0.78;
}

.login-error-banner {
  display: flex;
  align-items: center;
  gap: 6px;
  color: var(--c-danger);
  font-size: var(--font-size-sm);
  padding: 9px 12px;
  background: var(--t-danger);
  border: 1px solid color-mix(in srgb, var(--c-danger) 28%, transparent);
  border-radius: 10px;
  animation: error-slip-in 160ms var(--ease-out) both;
}

/* 登录按钮 */
.login-submit-btn {
  position: relative;
  overflow: hidden;
  width: 100%;
  height: 48px;
  font-size: var(--font-size-base);
  font-weight: 600;
  letter-spacing: 0.14em;
  margin-top: 6px;
  border-radius: 12px;
  background: var(--ink-btn);
  color: var(--ink-btn-fg);
  border: 1px solid color-mix(in srgb, var(--ink-btn) 82%, var(--glass-stroke));
  cursor: pointer;
  display: flex;
  align-items: center;
  justify-content: center;
  box-shadow:
    0 18px 38px -22px rgba(15, 32, 48, 0.58),
    inset 0 1px 0 rgba(255, 255, 255, 0.26);
  transition: transform 160ms var(--ease-out), filter 160ms ease, box-shadow 160ms ease;
  -webkit-tap-highlight-color: transparent;
}
.login-submit-btn::before {
  content: '';
  position: absolute;
  inset: 0;
  pointer-events: none;
  background: linear-gradient(132deg, rgba(255, 255, 255, 0.24) 0%, rgba(255, 255, 255, 0.04) 36%, transparent 62%);
}

.login-submit-btn:hover:not(:disabled) {
  transform: translateY(-1px);
  filter: brightness(1.06);
  box-shadow:
    0 22px 44px -22px rgba(15, 32, 48, 0.62),
    inset 0 1px 0 rgba(255, 255, 255, 0.34);
}

.login-submit-btn:active:not(:disabled) {
  transform: scale(0.985);
}

.login-submit-btn:disabled {
  cursor: not-allowed;
  opacity: 0.85;
}

.btn-inner-loading,
.btn-inner-success {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  letter-spacing: normal;
  font-size: var(--font-size-md);
}

.spinner-icon {
  width: 16px;
  height: 16px;
  animation: spin 700ms linear infinite;
}

@keyframes spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}

.success-check-icon {
  width: 18px;
  height: 18px;
  stroke: currentColor;
  animation: check-scale-in 260ms var(--ease-out) both;
}

@keyframes check-scale-in {
  0% { transform: scale(0); }
  60% { transform: scale(1.12); }
  100% { transform: scale(1); }
}

.register-prompt-row {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 4px;
  font-size: var(--font-size-sm);
  color: var(--text-secondary);
  margin-top: 20px;
}

.register-link-btn {
  background: transparent;
  border: none;
  color: var(--accent-ai);
  font-weight: 600;
  cursor: pointer;
  padding: 4px;
  transition: opacity 150ms ease;
  -webkit-tap-highlight-color: transparent;
}

.register-link-btn:hover {
  opacity: 0.78;
}

.login-page-footer {
  position: relative;
  z-index: 1;
  margin-top: 24px;
  font-size: var(--font-size-sm);
  color: var(--text-tertiary);
  text-align: center;
}

.custom-dialog-modal {
  border-radius: 16px;
}

.dialog-content-body {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.dialog-p {
  font-size: var(--font-size-md);
  color: var(--text-primary);
  margin: 0;
  line-height: 1.6;
}

.dialog-sub-tip {
  font-size: var(--font-size-sm);
  color: var(--text-secondary);
  margin: 0;
  line-height: 1.5;
}

@media (max-width: 900px) {
  .login-main-card {
    grid-template-columns: 1fr;
    width: 500px;
    max-width: 100%;
    min-height: auto;
    border-radius: 26px;
  }
  .login-left-pane {
    display: none;
  }
  .mobile-brand-header {
    display: flex;
  }
  .login-right-pane {
    padding: 34px 34px 30px;
  }
  .login-status-floating {
    top: 16px;
    right: 20px;
  }
}

@media (max-width: 640px) {
  .login-wrapper {
    padding: 16px 12px;
    justify-content: safe center;
  }
  .login-status-floating {
    position: static;
    margin-bottom: 14px;
    align-self: center;
    padding: 4px 12px;
  }
  .login-main-card {
    width: 100%;
    max-width: 440px;
    border-radius: 24px;
  }
  .login-right-pane {
    padding: 26px 20px 24px;
  }
  .mobile-brand-header {
    margin-bottom: 16px;
    padding-bottom: 14px;
  }
  .mobile-brand-title {
    font-size: 19px;
  }
  .right-header {
    margin-bottom: 16px;
    text-align: center;
  }
  .right-title {
    font-size: 22px;
  }
  .input-shell {
    height: 48px;
  }
  .login-submit-btn {
    height: 48px;
  }
  .register-prompt-row {
    margin-top: 16px;
  }
  .login-page-footer {
    margin-top: 18px;
    font-size: var(--font-size-xs);
  }
}

@media (max-width: 380px) {
  .login-wrapper {
    padding: 12px 8px;
  }
  .login-right-pane {
    padding: 20px 14px 18px;
  }
  .mobile-brand-title {
    font-size: 17.5px;
  }
  .right-title {
    font-size: 20px;
  }
}

/* 横屏或软键盘压缩高度时，优先展示登录字段和服务状态。 */
@media (max-height: 620px) and (max-width: 900px) {
  .login-wrapper { padding-block: 10px 14px; }
  .login-status-floating { position: static; margin-bottom: 8px; }
  .mobile-brand-header { margin-bottom: 12px; padding-bottom: 8px; }
  .right-header, .mobile-brand-desc { display: none; }
  .login-right-pane { padding-block: 16px; }
  .login-form { gap: 10px; }
  .register-prompt-row, .login-page-footer { margin-top: 10px; }
}

@media (prefers-reduced-motion: reduce) {
  .login-wrapper,
  .login-main-card,
  .stagger-item,
  .login-illustration {
    animation: none !important;
    transition: none !important;
  }
}
</style>

<style scoped>
/* 光学舞台增强：边缘轨道光、流程脉冲、插画悬浮与按钮流光。 */
@keyframes login-rim-orbit {
  to { --beam-angle: 360deg; }
}

@keyframes login-art-float {
  0%, 100% { transform: translate3d(0, 0, 0) rotate(0deg); }
  50% { transform: translate3d(0, -7px, 0) rotate(-0.7deg); }
}

@keyframes login-button-sheen {
  from { background-position: 150% 0; }
  to { background-position: -150% 0; }
}

.login-main-card::before {
  content: '';
  position: absolute;
  inset: -1px;
  z-index: 6;
  padding: 1.6px;
  border-radius: inherit;
  pointer-events: none;
  background: conic-gradient(
    from var(--beam-angle),
    transparent 0deg 248deg,
    color-mix(in srgb, var(--beam-c1) 82%, transparent) 282deg,
    color-mix(in srgb, var(--beam-c2) 92%, transparent) 314deg,
    color-mix(in srgb, var(--beam-c3) 86%, transparent) 338deg,
    transparent 356deg
  );
  -webkit-mask: linear-gradient(#fff 0 0) content-box, linear-gradient(#fff 0 0);
  -webkit-mask-composite: xor;
  mask: linear-gradient(#fff 0 0) content-box, linear-gradient(#fff 0 0);
  mask-composite: exclude;
  opacity: 0.72;
  animation: login-rim-orbit 7.5s linear infinite;
  filter: saturate(1.18);
}

[data-theme='dark'] .login-main-card::before {
  opacity: 0.48;
}

.login-left-pane::before {
  opacity: 0.9;
}

.login-flow-dot {
  opacity: 0.92;
}

.login-flow-line {
  height: 2px;
  border-radius: 2px;
  background-image: linear-gradient(
    90deg,
    transparent 0%,
    color-mix(in srgb, var(--beam-c1) 72%, transparent) 24%,
    color-mix(in srgb, var(--beam-c2) 82%, transparent) 50%,
    color-mix(in srgb, var(--beam-c3) 72%, transparent) 76%,
    transparent 100%
  );
}

.login-illustration {
  animation:
    lens-focus 760ms var(--ease-cinema) 180ms both,
    login-art-float 6.8s ease-in-out 1.05s infinite;
  will-change: transform, opacity;
}

.ai-text {
  text-shadow: 0 0 28px color-mix(in srgb, var(--accent-ai) 28%, transparent);
}

.online .status-dot,
.offline .status-dot {
  box-shadow: 0 0 10px currentColor;
}

.login-submit-btn:hover:not(:disabled) {
  background-image: linear-gradient(
    110deg,
    transparent 16%,
    rgba(255, 255, 255, 0.28) 40%,
    rgba(255, 255, 255, 0.08) 52%,
    transparent 68%
  );
  background-size: 230% 100%;
  animation: login-button-sheen 950ms var(--ease-out);
}

@media (prefers-reduced-motion: reduce) {
  .login-main-card::before,
  .login-illustration,
  .login-submit-btn:hover:not(:disabled) {
    animation: none !important;
  }
}
</style>
