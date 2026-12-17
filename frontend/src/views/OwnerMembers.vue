<template>
  <div class="owner-members-page">
    <div class="row-between owner-head">
      <div>
        <h2 class="owner-title">成员管理</h2>
        <p class="owner-desc">团队负责人可开通、编辑、启停与重置「成员」账号；团队负责人与管理员账号仅只读展示，需由管理员维护。</p>
      </div>
      <div class="row owner-actions">
        <n-button :loading="loading" @click="loadUsers">刷新</n-button>
        <n-button type="primary" @click="openCreate">开通成员</n-button>
      </div>
    </div>

    <n-alert v-if="error" type="error" :show-icon="false">
      {{ error }}
      <n-button text type="primary" @click="loadUsers">重试</n-button>
    </n-alert>

    <div class="owner-filters panel">
      <input v-model="keyword" class="input" placeholder="搜索用户名 / 显示名 / 邮箱…" aria-label="搜索成员" />
      <select v-model="statusFilter" class="select" aria-label="账号状态筛选">
        <option value="all">全部状态</option>
        <option value="active">正常</option>
        <option value="disabled">已停用</option>
      </select>
      <select v-model="roleFilter" class="select" aria-label="角色筛选">
        <option value="all">全部角色</option>
        <option value="member">成员</option>
        <option value="owner">团队负责人</option>
        <option value="admin">管理员</option>
        <option value="unknown">未知角色</option>
      </select>
      <span class="small tertiary">共 {{ filtered.length }} 人 · 正常 {{ activeCount }} · 停用 {{ disabledCount }}</span>
    </div>

    <div class="panel owner-table-wrap">
      <div v-if="loading && !users.length" class="small tertiary">正在读取成员目录…</div>
      <div v-else-if="!filtered.length" class="small tertiary">没有符合条件的成员。</div>
      <table v-else class="ds-table owner-table">
        <thead>
          <tr>
            <th>成员</th>
            <th>角色</th>
            <th>状态</th>
            <th>邮箱</th>
            <th>最近登录</th>
            <th>开户时间</th>
            <th style="text-align: right">操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="u in paged" :key="u.id">
            <td>
              <div class="owner-name">{{ u.username }}</div>
              <div class="small tertiary">{{ u.display_name || '未完善资料' }}</div>
            </td>
            <td><span class="tag-soft">{{ roleLabel(u.role) }}</span></td>
            <td>
              <span v-if="!u.disabled" class="badge badge-succeeded"><i class="bdot"></i>正常</span>
              <span v-else class="badge badge-cancelled"><i class="bdot"></i>已停用</span>
            </td>
            <td>{{ u.email || '—' }}</td>
            <td class="small">{{ formatTime(u.last_login_at) }}</td>
            <td class="small">{{ formatTime(u.created_at) }}</td>
            <td style="text-align: right">
              <div v-if="u.role === 'member'" class="owner-row-actions">
                <button class="link-btn" type="button" @click="openEdit(u)">编辑</button>
                <button class="link-btn" type="button" @click="openReset(u)">重置密码</button>
                <button class="link-btn" :class="u.disabled ? '' : 'danger'" type="button" @click="toggleStatus(u)">
                  {{ u.disabled ? '启用' : '停用' }}
                </button>
              </div>
              <span v-else class="small tertiary">仅管理员可维护</span>
            </td>
          </tr>
        </tbody>
      </table>
      <div v-if="filtered.length > pageSize" class="row-between owner-pager">
        <span class="small tertiary">第 {{ page }} / {{ totalPages }} 页</span>
        <div class="row">
          <n-button size="small" :disabled="page <= 1" @click="page -= 1">上一页</n-button>
          <n-button size="small" :disabled="page >= totalPages" @click="page += 1">下一页</n-button>
        </div>
      </div>
    </div>

    <!-- 开通成员（仅 member） -->
    <n-modal :show="createOpen" preset="card" title="开通成员账号" style="width: 460px" @update:show="createOpen = $event">
      <div class="owner-form">
        <label class="field-label">用户名 <span class="req">*</span></label>
        <n-input v-model:value="createForm.username" placeholder="输入成员账号名称" />
        <label class="field-label">初始密码 <span class="req">*</span></label>
        <n-input v-model:value="createForm.password" type="password" show-password-on="click" placeholder="至少 8 位，包含字母与数字" />
        <label class="field-label">显示名</label>
        <n-input v-model:value="createForm.display_name" placeholder="例如：张三（可留空）" />
        <label class="field-label">邮箱</label>
        <n-input v-model:value="createForm.email" placeholder="例如：zhangsan@example.com（可留空）" />
        <p class="small tertiary">新账号角色固定为「成员」；初始密码仅本次提交使用，请线下交付给成员本人。</p>
      </div>
      <template #footer>
        <div class="owner-modal-foot">
          <n-button @click="createOpen = false">取消</n-button>
          <n-button type="primary" :loading="saving" @click="submitCreate">确认开通</n-button>
        </div>
      </template>
    </n-modal>

    <!-- 编辑成员 -->
    <n-modal :show="editOpen" preset="card" title="编辑成员资料" style="width: 440px" @update:show="editOpen = $event">
      <div class="owner-form">
        <label class="field-label">成员</label>
        <n-input :value="editTarget?.username || ''" disabled />
        <label class="field-label">显示名</label>
        <n-input v-model:value="editForm.display_name" placeholder="显示名" />
        <label class="field-label">邮箱</label>
        <n-input v-model:value="editForm.email" placeholder="邮箱（可留空）" />
      </div>
      <template #footer>
        <div class="owner-modal-foot">
          <n-button @click="editOpen = false">取消</n-button>
          <n-button type="primary" :loading="saving" @click="submitEdit">保存</n-button>
        </div>
      </template>
    </n-modal>

    <!-- 重置成员密码 -->
    <n-modal :show="resetOpen" preset="card" title="重置成员密码" style="width: 440px" @update:show="resetOpen = $event">
      <div class="owner-form">
        <p class="small">正在为 <strong>{{ resetTarget?.username }}</strong> 重置密码；确认后该成员现有登录会话将立即失效。</p>
        <label class="field-label">新密码 <span class="req">*</span></label>
        <n-input v-model:value="resetForm.password" type="password" show-password-on="click" placeholder="至少 8 位，包含字母和数字" />
        <label class="field-label">确认新密码 <span class="req">*</span></label>
        <n-input v-model:value="resetForm.confirm" type="password" show-password-on="click" placeholder="再次输入新密码" />
        <label class="field-label">你的登录密码 <span class="req">*</span></label>
        <n-input v-model:value="resetForm.current_password" type="password" show-password-on="click" placeholder="重置他人密码需再次验证你的登录密码" />
      </div>
      <template #footer>
        <div class="owner-modal-foot">
          <n-button @click="resetOpen = false">取消</n-button>
          <n-button type="primary" :loading="saving" @click="submitReset">确认重置</n-button>
        </div>
      </template>
    </n-modal>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useDialog, useMessage } from 'naive-ui'
import { api } from '../api/http'
import type { AuthUser } from '../api/types'
import { roleLabel } from '../utils/roleAccess'
import { getErrorMessage } from '../utils/error'

const message = useMessage()
const dialog = useDialog()
const users = ref<AuthUser[]>([])
const loading = ref(false)
const saving = ref(false)
const error = ref('')
const keyword = ref('')
const statusFilter = ref<'all' | 'active' | 'disabled'>('all')
const roleFilter = ref<'all' | 'member' | 'owner' | 'admin' | 'unknown'>('all')
const page = ref(1)
const pageSize = 20
let loadSeq = 0

const createOpen = ref(false)
const createForm = reactive({ username: '', password: '', display_name: '', email: '' })
const editOpen = ref(false)
const editTarget = ref<AuthUser | null>(null)
const editForm = reactive({ display_name: '', email: '' })
const resetOpen = ref(false)
const resetTarget = ref<AuthUser | null>(null)
const resetForm = reactive({ password: '', confirm: '', current_password: '' })

const activeCount = computed(() => users.value.filter(u => !u.disabled).length)
const disabledCount = computed(() => users.value.length - activeCount.value)
const filtered = computed(() => {
  const kw = keyword.value.trim().toLowerCase()
  return users.value.filter(u => {
    if (kw && !`${u.username} ${u.display_name || ''} ${u.email || ''}`.toLowerCase().includes(kw)) return false
    if (statusFilter.value === 'active' && u.disabled) return false
    if (statusFilter.value === 'disabled' && !u.disabled) return false
    if (roleFilter.value !== 'all' && u.role !== roleFilter.value) return false
    return true
  })
})
const totalPages = computed(() => Math.max(1, Math.ceil(filtered.value.length / pageSize)))
const paged = computed(() => filtered.value.slice((page.value - 1) * pageSize, page.value * pageSize))
watch([keyword, statusFilter, roleFilter], () => { page.value = 1 })
watch(totalPages, (total) => { if (page.value > total) page.value = total })

function formatTime(value?: string | null): string {
  if (!value) return '—'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return date.toLocaleString('zh-CN', { hour12: false })
}

async function loadUsers() {
  const seq = ++loadSeq
  loading.value = true
  error.value = ''
  try {
    const rows = await api.users.listAll()
    if (seq === loadSeq) users.value = rows
  } catch (err: unknown) {
    if (seq === loadSeq) error.value = getErrorMessage(err, '加载成员目录失败')
  } finally {
    if (seq === loadSeq) loading.value = false
  }
}

function openCreate() {
  createForm.username = ''
  createForm.password = ''
  createForm.display_name = ''
  createForm.email = ''
  createOpen.value = true
}

async function submitCreate() {
  if (!createForm.username.trim() || !createForm.password) {
    message.warning('请填写用户名和初始密码')
    return
  }
  if (createForm.password.length < 8 || !/[A-Za-z]/.test(createForm.password) || !/\d/.test(createForm.password)) {
    message.warning('密码至少 8 位且包含字母和数字')
    return
  }
  saving.value = true
  try {
    await api.users.create({
      username: createForm.username.trim(),
      password: createForm.password,
      display_name: createForm.display_name.trim() || undefined,
      email: createForm.email.trim() || undefined,
      role: 'member',
    })
    message.success('成员账号已开通，请线下交付初始密码')
    createOpen.value = false
    createForm.password = ''
    void loadUsers()
  } catch (err: unknown) {
    message.error(getErrorMessage(err, '开通成员失败'))
  } finally {
    saving.value = false
  }
}

function openEdit(u: AuthUser) {
  editTarget.value = u
  editForm.display_name = u.display_name || ''
  editForm.email = u.email || ''
  editOpen.value = true
}

async function submitEdit() {
  if (!editTarget.value) return
  saving.value = true
  try {
    await api.users.update(editTarget.value.id, {
      display_name: editForm.display_name.trim() || null,
      email: editForm.email.trim() || null,
    })
    message.success('成员资料已更新')
    editOpen.value = false
    void loadUsers()
  } catch (err: unknown) {
    message.error(getErrorMessage(err, '更新成员资料失败'))
  } finally {
    saving.value = false
  }
}

function openReset(u: AuthUser) {
  resetTarget.value = u
  resetForm.password = ''
  resetForm.confirm = ''
  resetForm.current_password = ''
  resetOpen.value = true
}

async function submitReset() {
  if (!resetTarget.value) return
  if (resetForm.password.length < 8 || !/[A-Za-z]/.test(resetForm.password) || !/\d/.test(resetForm.password)) {
    message.warning('密码至少 8 位且包含字母和数字')
    return
  }
  if (resetForm.password !== resetForm.confirm) {
    message.warning('两次输入的新密码不一致')
    return
  }
  if (!resetForm.current_password) {
    message.warning('请输入你的登录密码确认')
    return
  }
  saving.value = true
  try {
    await api.users.resetPassword(resetTarget.value.id, resetForm.password, resetForm.current_password)
    message.success('密码已重置，该成员旧会话已失效')
    resetOpen.value = false
    resetForm.password = ''
    resetForm.confirm = ''
    resetForm.current_password = ''
  } catch (err: unknown) {
    message.error(getErrorMessage(err, '重置密码失败'))
  } finally {
    saving.value = false
  }
}

function toggleStatus(u: AuthUser) {
  const targetDisabled = !u.disabled
  const actionText = targetDisabled ? '停用' : '启用'
  dialog.warning({
    title: `${actionText}成员「${u.username}」？`,
    content: targetDisabled
      ? '停用后该成员将无法登录平台，已有会话会立即失效。'
      : '启用后该成员可恢复正常登录。',
    positiveText: `确认${actionText}`,
    negativeText: '取消',
    onPositiveClick: async () => {
      try {
        await api.users.toggleStatus(u.id, targetDisabled)
        message.success(`已${actionText}该成员`)
        void loadUsers()
      } catch (err: unknown) {
        message.error(getErrorMessage(err, `${actionText}失败`))
      }
    },
  })
}

onMounted(loadUsers)
</script>

<style scoped>
.owner-members-page { display: flex; flex-direction: column; gap: 16px; min-width: 0; }
.owner-head { align-items: flex-start; gap: 16px; flex-wrap: wrap; }
.owner-title { margin: 0 0 6px; font-size: 22px; }
.owner-desc { margin: 0; color: var(--text-secondary); font-size: 16px; line-height: 1.6; max-width: 760px; }
.owner-actions { gap: 8px; flex-wrap: wrap; }
.owner-filters { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; padding: 12px 14px; }
.owner-filters .input { width: 240px; }
.owner-filters .select { width: 140px; }
.owner-table-wrap { overflow-x: auto; padding: 8px 12px; }
.owner-table { width: 100%; min-width: 860px; }
.owner-name { font-weight: 600; }
.owner-row-actions { display: inline-flex; gap: 10px; flex-wrap: wrap; justify-content: flex-end; }
.owner-pager { margin-top: 12px; gap: 12px; flex-wrap: wrap; }
.owner-form { display: flex; flex-direction: column; gap: 10px; }
.field-label { font-size: 16px; font-weight: 500; color: var(--text-secondary); }
.field-label .req { color: var(--accent-error); }
.owner-modal-foot { display: flex; justify-content: flex-end; gap: 8px; }
@media (max-width: 640px) {
  .owner-filters .input { width: 100%; }
}
</style>
