<template>
  <div class="profiles-page">
    <!-- 顶部 Tab 导航栏 -->
    <div class="tabs-nav-bar">
      <button
        v-for="t in tabs"
        :key="t.key"
        class="profile-tab-btn"
        :class="{ active: activeTab === t.key }"
        @click="switchTab(t.key)"
      >
        {{ t.label }}
      </button>
    </div>

    <!-- ═══════════════════════════════════════════════════════════════
         Tab 1：大模型协议档 (Profiles)
         ═══════════════════════════════════════════════════════════════ -->
    <template v-if="activeTab === 'profiles'">
      <AgentProfilesPanel
        @agent-profile-change="applyAgentProfile"
        @open-agent-prompt="handleOpenAgentPrompt"
      />
    </template>

    <!-- ═══════════════════════════════════════════════════════════════
         Tab 2：向量与重排模型 (RAG)
         ═══════════════════════════════════════════════════════════════ -->
    <template v-else-if="activeTab === 'rag_models'">
      <GlobalModelSettings />
    </template>

    <!-- ═══════════════════════════════════════════════════════════════
         Tab 3：MCP 服务器与工具清单 (MCP)
         ═══════════════════════════════════════════════════════════════ -->
    <template v-else-if="activeTab === 'mcp'">
      <McpToolsPanel />
    </template>

    <!-- ═══════════════════════════════════════════════════════════════
         Tab 4：Agent 技能编排 (Skills)
         ═══════════════════════════════════════════════════════════════ -->
    <template v-else-if="activeTab === 'skills'">
      <AgentSkillsPanel :agent-profile="defaultAgentProfile" @open-agent-prompt="handleOpenAgentPrompt(defaultAgentProfile)" />
    </template>

    <!-- ═══════════════════════════════════════════════════════════════
         Tab 5：运行时与主机治理 (Runtime)
         ═══════════════════════════════════════════════════════════════ -->
    <template v-else>
      <RuntimeGovernancePanel />
    </template>

    <!-- 模态弹窗 -->
    <AgentPromptModal
      v-model:show="showAgentPromptModal"
      :profile-id="promptProfile?.id || null"
      :profile-name="promptProfile?.name || ''"
    />
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useMessage } from 'naive-ui'

import { api } from '../api/http'
import type { Profile } from '../api/types'
import { safeBlur } from '../utils/dom'
import AgentProfilesPanel from '../components/admin/AgentProfilesPanel.vue'
import AgentSkillsPanel from '../components/admin/AgentSkillsPanel.vue'
import GlobalModelSettings from '../components/admin/GlobalModelSettings.vue'
import McpToolsPanel from '../components/admin/McpToolsPanel.vue'
import RuntimeGovernancePanel from '../components/admin/RuntimeGovernancePanel.vue'
import AgentPromptModal from '../components/modals/AgentPromptModal.vue'

const message = useMessage()

// 5 Tab 架构：profiles / rag_models / mcp / skills / runtime
type TabKey = 'profiles' | 'rag_models' | 'mcp' | 'skills' | 'runtime'
// 提示词弹窗与默认 Agent 协议档：协议档面板通过事件回传，技能面板复用同一份。
const showAgentPromptModal = ref(false)
const promptProfile = ref<Profile | null>(null)
const defaultAgentProfile = ref<Profile | null>(null)
// 请求代数：协议档面板的任何回传（含挂载时的 immediate null）都会作废父级在途读取，
// 防止深链下迟到的默认档响应覆盖管理员刚选定的新档。
let defaultAgentProfileRequest = 0

/** 协议档是否可作为默认 Agent 档：公共且支持 agent 用途（与协议档面板一致）。 */
function isUsableAgentProfile(profile: Profile | null): profile is Profile {
  return !!profile && profile.visibility !== 'personal' && Boolean(profile.usages?.includes('agent'))
}

/** 接收协议档面板回传的默认档；每次回传都递增代数，不可用档按未指定处理。 */
function applyAgentProfile(profile: Profile | null) {
  defaultAgentProfileRequest++
  defaultAgentProfile.value = isUsableAgentProfile(profile) ? profile : null
}

/**
 * 解析默认 Agent 协议档。
 *
 * 直达或刷新 `/admin/profiles?tab=skills` 时协议档面板未挂载，不会回传默认档；
 * 这里读取管理员设置与可访问协议档，按与协议档面板一致的规则（公共且支持 agent）
 * 解析。已有默认档时直接返回；读取失败或找不到时保持 null，按钮禁用且不弹提示。
 */
async function resolveDefaultAgentProfile() {
  if (defaultAgentProfile.value) return
  const request = ++defaultAgentProfileRequest
  try {
    const [profiles, settings] = await Promise.all([api.profiles.list(), api.admin.getSettings()])
    if (request !== defaultAgentProfileRequest) return
    const targetId = settings?.agent_profile_id
    if (!targetId) return
    const found = (profiles || []).find(profile =>
      profile.id === targetId && isUsableAgentProfile(profile)) || null
    defaultAgentProfile.value = found
  } catch {
    // 读取失败保持未指定；无需打扰管理员，技能目录仍可正常浏览。
  }
}

function handleOpenAgentPrompt(profile: Profile | null) {
  if (!profile) {
    message.warning('请先指定 Agent 协议档')
    return
  }
  safeBlur()
  promptProfile.value = profile
  showAgentPromptModal.value = true
}

const tabs: { key: TabKey; label: string }[] = [
  { key: 'profiles', label: '模型协议档' },
  { key: 'rag_models', label: '向量与重排 (RAG)' },
  { key: 'mcp', label: 'MCP 与工具' },
  { key: 'skills', label: 'Agent 技能' },
  { key: 'runtime', label: '运行时治理' },
]
const route = useRoute()
const router = useRouter()

/** 只接受既有面板的单值深链，未知值仍显示模型页，不扩展配置入口。 */
function tabFromQuery(value: unknown): TabKey {
  return typeof value === 'string' && tabs.some(tab => tab.key === value) ? value as TabKey : 'profiles'
}
const activeTab = ref<TabKey>(tabFromQuery(route.query.tab))
watch(() => route.query.tab, value => { activeTab.value = tabFromQuery(value) })
// 深链进入或切到技能页时解析默认 Agent 档，覆盖刷新与从其它 Tab 切入的场景。
onMounted(() => { if (activeTab.value === 'skills') void resolveDefaultAgentProfile() })
watch(activeTab, tab => { if (tab === 'skills') void resolveDefaultAgentProfile() })

/** 切换 Tab：各面板自行加载数据，这里只切换视图。 */
function switchTab(key: TabKey) {
  activeTab.value = key
  void router.replace({ query: { ...route.query, tab: key } })
}

// ═══════════════════════════════════════════════════════════════
// 运行时治理
// ═══════════════════════════════════════════════════════════════

</script>

<style scoped>
/* C1 液态胶囊分段导航栏（已清理旧拆分残留死 CSS） */
.profiles-page {
  display: flex;
  flex-direction: column;
  gap: 16px;
  width: 100%;
  max-width: 100%;
  box-sizing: border-box;
}

.tabs-nav-bar {
  display: inline-flex;
  align-items: center;
  align-self: flex-start;
  max-width: 100%;
  gap: 4px;
  overflow-x: auto;
  white-space: nowrap;
  padding: 4px;
  background: var(--glass-bg);
  -webkit-backdrop-filter: blur(16px) saturate(150%);
  backdrop-filter: blur(16px) saturate(150%);
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-pill);
  box-shadow: var(--shadow-glass);
  box-sizing: border-box;
  -webkit-overflow-scrolling: touch;
}
.tabs-nav-bar::-webkit-scrollbar {
  height: 0;
}
.profile-tab-btn {
  padding: 7px 16px;
  border-radius: var(--radius-pill);
  border: 1px solid transparent;
  background: transparent;
  color: var(--text-secondary);
  font-size: var(--font-size-md);
  font-weight: 500;
  cursor: pointer;
  transition: background-color var(--t-fast) var(--ease-out), color var(--t-fast) var(--ease-out), border-color var(--t-fast) var(--ease-out);
  user-select: none;
  white-space: nowrap;
}
.profile-tab-btn:hover {
  color: var(--text-primary);
  background: var(--bg-hover);
}
.profile-tab-btn.active {
  background: var(--bg-surface);
  border-color: var(--primary-border);
  color: var(--accent-ai);
  font-weight: 600;
  box-shadow: var(--shadow-sm);
}
</style>
