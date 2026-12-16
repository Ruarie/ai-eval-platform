<template>
  <div class="panel runtime-governance-panel">
    <!-- 仅保留实际有消费方的全局默认权限等级；WS v2 心跳/超时由客户端固定，会话占槽由服务端强制。 -->
    <div class="runtime-section">
      <div class="panel-section-title">全局默认权限等级</div>
      <div class="small tertiary mt2 mb10">
        控制 Agent 会话执行写操作、联网与命令调用的授权策略；单会话可在此基础上自定义调整。
      </div>
      <div class="runtime-tier-select-wrap">
        <n-select
          v-model:value="runtimeForm.permission_tier_default"
          :options="permissionTierOptions"
          style="width: 380px; max-width: 100%;"
        />
      </div>
      <div class="small tertiary mt10">
        此页仅配置全局默认权限等级。WebSocket 心跳与超时由客户端固定，会话占槽由服务端强制，不在此页调整。
      </div>
    </div>

    <div class="runtime-footer mt20">
      <button
        class="btn btn-primary btn-sm"
        :disabled="runtimeSaving"
        @click="saveRuntime"
      >
        {{ runtimeSaving ? '保存中…' : '保存运行时治理参数' }}
      </button>
    </div>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useMessage } from 'naive-ui'

import { api } from '../../api/http'
import type { AdminSettings } from '../../api/types'
import { getErrorMessage } from '../../utils/error'

const message = useMessage()

/** 全局默认权限等级取值，与后端设置校验保持一致。 */
type PermissionTierDefault = NonNullable<AdminSettings['permission_tier_default']>

// 表单只保存权限等级：runtime.ws_ping_s 仅旧 /ws/agent 心跳读取，ws_timeout_s 与
// strict_session_slot 无消费方，界面不再展示也不提交，后端保留兼容字段。
const runtimeForm = ref<{ permission_tier_default: PermissionTierDefault }>({
  permission_tier_default: 'tier1',
})
const runtimeSaving = ref(false)

const permissionTierOptions = [
  { label: '档1 请求批准（每次写操作与命令需逐次确认）', value: 'tier1' },
  { label: '档2 帮我批准（工作区写入自动，破坏性命令需确认）', value: 'tier2' },
  { label: '档3 完全访问（全部自动，灾难性命令一律拦截）', value: 'tier3' },
]

/** 把服务端返回的权限档收敛到已知取值，未知或缺省时回退 tier1。 */
function permissionTierFromSettings(value: unknown): PermissionTierDefault {
  return value === 'tier1' || value === 'tier2' || value === 'tier3' ? value : 'tier1'
}

/** 读取管理员设置中的全局默认权限等级；旧 runtime 兼容字段不进入表单。 */
async function loadRuntimeSettings() {
  try {
    const settings = await api.admin.getSettings()
    runtimeForm.value.permission_tier_default = permissionTierFromSettings(settings?.permission_tier_default)
  } catch (err: unknown) {
    message.error(getErrorMessage(err, '运行时参数加载失败'))
  }
}

/** 只提交全局默认权限等级，不再发送界面已隐藏的旧 runtime 字段。 */
async function saveRuntime() {
  runtimeSaving.value = true
  try {
    await api.admin.updateSettings({ permission_tier_default: runtimeForm.value.permission_tier_default })
    message.success('全局默认权限等级已更新')
  } catch (err: unknown) {
    message.error(getErrorMessage(err, '运行时参数保存失败'))
  } finally {
    runtimeSaving.value = false
  }
}

onMounted(loadRuntimeSettings)
</script>

<style scoped>
/* ═══════════════════════════════════════════════════════════════
   运行时与主机治理
   ═══════════════════════════════════════════════════════════════ */
.runtime-governance-panel {
  padding: 22px 26px;
  display: flex;
  flex-direction: column;
}

.runtime-section {
  display: flex;
  flex-direction: column;
}
.runtime-tier-select-wrap {
  max-width: 380px;
}
.runtime-footer {
  padding-top: 16px;
  border-top: 1px solid var(--border-subtle, rgba(0, 0, 0, 0.06));
}

/* 间距工具类：父视图 scoped 样式不作用到子组件，随组件携带。 */
.mt2 { margin-top: 2px; }
.mt10 { margin-top: 10px; }
.mt20 { margin-top: 20px; }
.mb10 { margin-bottom: 10px; }
</style>
