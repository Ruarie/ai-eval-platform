<template>
  <n-drawer :show="show" width="min(860px, 96vw)" @update:show="updateShow">
    <n-drawer-content :title="`评审工作台 · ${setName || '当前用例集'}`" closable>
      <div v-if="loading" class="rf-state">正在读取评审记录…</div>

      <div v-else-if="error" class="rf-state">
        <div class="rf-error">{{ error }}</div>
        <button class="btn btn-secondary btn-sm" @click="load">重试</button>
      </div>

      <template v-else-if="workspace">
        <p v-if="blockedReason" class="rf-error" role="status">{{ blockedReason }}</p>
        <div class="rf-summary">
          <div class="rf-summary-main">
            <span class="rf-badge" :class="`rf-badge-${workspace.review_state}`">{{ stateLabel }}</span>
            <span class="small tertiary">
              已保存修订 r{{ workspace.revision }} ·
              {{ workspace.review_assignee_name ? `负责人：${workspace.review_assignee_name}` : '未指定负责人' }}
              <template v-if="workspace.active_request?.due_at"> · 截止 {{ formatTime(workspace.active_request.due_at) }}</template>
            </span>
            <span v-if="!workspace.active_request && workspace.latest_request" class="small tertiary">
              上次评审：{{ requestLabel(workspace.latest_request.status) }} · {{ formatTime(workspace.latest_request.decided_at) }}
              <template v-if="workspace.latest_request.decision_note"> · {{ workspace.latest_request.decision_note }}</template>
            </span>
          </div>
          <span class="small tertiary">最近 {{ workspace.comments.length }} 条评论 · 最近 {{ workspace.ai_runs.length }} 次 AI 评审 · 最近 {{ workspace.versions.length }} 个版本</span>
        </div>

        <section class="rf-section">
          <div class="rf-section-head">
            <h4>人工评审</h4>
            <span v-if="workspace.active_request" class="small tertiary">
              发起于 {{ formatTime(workspace.active_request.created_at) }} · {{ workspace.active_request.created_by_name || '成员' }}
            </span>
          </div>

          <div v-for="objection in workspace.outstanding_requests" :key="objection.id" class="rf-card">
            <p class="rf-note">未解决的修改意见（{{ objection.revision === null ? '修订未知' : `r${objection.revision}` }}）：{{ objection.decision_note }}</p>
            <button class="link-btn" @click="showRequestDiff(objection.id)">查看当时与当前的差异</button>
            <div v-if="caseSetStatus === 'generated' && canWithdrawRequest(objection)" class="rf-actions">
              <n-input v-model:value="withdrawReason" :disabled="writing" placeholder="撤回修改意见的理由" maxlength="2000" />
              <button class="btn btn-secondary btn-sm" :disabled="!!blockedReason || writing || !withdrawReason.trim()" @click="withdraw(objection.id)">撤回意见</button>
            </div>
          </div>

          <div v-if="workspace.active_request" class="rf-card">
            <p class="small tertiary">请求修订：{{ workspace.active_request.revision === null ? '未知' : `r${workspace.active_request.revision}` }}</p>
            <button class="link-btn" @click="showRequestDiff(workspace.active_request.id)">查看请求与当前的差异</button>
            <p v-if="workspace.active_request.note" class="rf-note">{{ workspace.active_request.note }}</p>
            <div class="rf-field">
              <label class="rf-label">评审结论</label>
              <n-input
                v-model:value="decisionNote"
                :disabled="writing"
                type="textarea"
                :autosize="{ minRows: 3, maxRows: 7 }"
                placeholder="通过可留空；要求修改时必须说明原因"
              />
            </div>
            <div v-if="canDecideRequest(workspace.active_request)" class="rf-actions">
              <button class="btn btn-primary btn-sm" :disabled="writing || !!decisionBlockedReason" @click="decide('approved')">通过评审</button>
              <button class="btn btn-secondary btn-sm" :disabled="writing || !!decisionBlockedReason" @click="decide('changes_requested')">要求修改</button>
            </div>
            <p v-if="canDecideRequest(workspace.active_request) && decisionBlockedReason" class="rf-error">{{ decisionBlockedReason }}</p>
            <div v-if="canWithdrawRequest(workspace.active_request)" class="rf-actions">
              <n-input v-model:value="withdrawReason" :disabled="writing" placeholder="关闭请求的理由" maxlength="2000" />
              <button class="btn btn-secondary btn-sm" :disabled="!!blockedReason || writing || !withdrawReason.trim()" @click="withdraw(workspace.active_request.id)">关闭请求</button>
            </div>
            <div v-if="canReassignRequest(workspace.active_request)" class="rf-field">
              <label class="rf-label">改派负责人</label>
              <n-select
                v-model:value="reassignId"
                :disabled="writing || membersLoading || !!membersError"
                :options="reassignOptions"
                placeholder="选择不同于发起人的活跃成员"
                filterable
              />
              <div class="rf-actions">
                <button class="btn btn-secondary btn-sm" :disabled="!!decisionBlockedReason || writing || !reassignId" @click="reassign(workspace.active_request.id)">确认改派</button>
              </div>
            </div>
          </div>

          <div v-else-if="caseSetStatus === 'generated' && canEditDraft" class="rf-card">
            <div class="rf-grid">
              <div class="rf-field">
                <label class="rf-label">负责人</label>
                <n-select
                  v-model:value="assigneeId"
                  :disabled="writing || membersLoading || !!membersError"
                  :options="assigneeOptions"
                  :placeholder="viewer.enforced.value ? '留空进入负责人待处理队列' : '留空默认指派给自己'"
                  filterable
                  clearable
                />
                <p v-if="membersLoading" class="small tertiary" role="status">正在读取成员目录…</p>
                <div v-else-if="membersError" class="rf-error" role="status">
                  {{ membersError }}
                  <button class="link-btn" :disabled="writing" @click="loadMembers">重试读取成员</button>
                </div>
              </div>
              <div class="rf-field">
                <label class="rf-label">截止时间（可选）</label>
                <input v-model="dueAt" :disabled="writing" class="rf-native-input" type="datetime-local" aria-label="评审截止时间" />
              </div>
            </div>
            <div class="rf-field">
              <label class="rf-label">评审说明</label>
              <n-input
                v-model:value="requestNote"
                :disabled="writing"
                type="textarea"
                :autosize="{ minRows: 2, maxRows: 5 }"
                placeholder="例如：请重点检查边界与异常路径"
              />
            </div>
            <div class="rf-actions">
              <button class="btn btn-primary btn-sm" :disabled="writing || membersLoading || !!blockedReason" @click="startReview">
                {{ starting ? '发起中…' : '发起评审' }}
              </button>
            </div>
          </div>

          <p v-else class="small tertiary">{{ caseSetStatus === 'generated' ? '仅创建人、团队负责人或管理员可发起新的评审；历史记录仍可查看。' : '当前用例集不是草稿，不能发起新的评审；历史记录仍可查看。' }}</p>
          <button v-if="!workspace.active_request && workspace.latest_request" class="link-btn" @click="showRequestDiff(workspace.latest_request.id)">查看上次请求与当前的差异</button>
          <div v-if="requestDiff" class="rf-card">
            <button class="link-btn" @click="requestDiff = null">关闭差异</button>
            <p v-if="!requestDiff.available">历史请求缺少快照，无法比较。</p>
            <template v-else>
              <p>r{{ requestDiff.base_revision }} → r{{ requestDiff.current_revision }}：新增 {{ requestDiff.added_count }}，删除 {{ requestDiff.removed_count }}，修改 {{ requestDiff.changed_count }}。</p>
              <p v-if="JSON.stringify(requestDiff.column_schema_before) !== JSON.stringify(requestDiff.column_schema_after)">扩展列定义已变化。</p>
              <p v-for="item in requestDiff.added" :key="`ra-${item.id}`">新增：{{ item.name }}</p>
              <p v-for="item in requestDiff.removed" :key="`rr-${item.id}`">删除：{{ item.name }}</p>
              <div v-for="item in requestDiff.changed" :key="`rc-${item.id}`">
                <b>{{ item.name }}</b>
                <p v-for="field in item.fields" :key="field.field">{{ field.label }}：{{ displayValue(field.before) }} → {{ displayValue(field.after) }}</p>
              </div>
              <p v-if="requestDiff.truncated">差异明细仅显示前 500 条。</p>
            </template>
          </div>
        </section>

        <section class="rf-section">
          <div class="rf-section-head"><h4>评论</h4></div>
          <div class="rf-comment-form">
            <n-select
              v-model:value="commentCaseId"
              :disabled="writing"
              :options="caseOptions"
              placeholder="整体评论（可选关联用例）"
              clearable
              filterable
            />
            <n-input
              v-model:value="commentBody"
              :disabled="writing"
              type="textarea"
              :autosize="{ minRows: 2, maxRows: 5 }"
              placeholder="写下具体意见；关联用例后会在该用例下展示"
            />
            <div class="rf-actions">
              <button class="btn btn-secondary btn-sm" :disabled="writing || !commentBody.trim()" @click="addComment">
                {{ commenting ? '提交中…' : '添加评论' }}
              </button>
            </div>
          </div>

          <div v-if="!workspace.comments.length" class="rf-empty">还没有评论。评审意见会按时间倒序展示。</div>
          <div v-for="comment in workspace.comments" :key="comment.id" class="rf-comment">
            <div class="rf-comment-head">
              <b>{{ comment.author_name || '成员' }}</b>
              <span class="small tertiary">{{ formatTime(comment.created_at) }}</span>
              <span v-if="comment.case_item_id" class="rf-chip">{{ caseName(comment.case_item_id) }}</span>
            </div>
            <p class="rf-comment-body">{{ comment.body }}</p>
          </div>
        </section>

        <section class="rf-section">
          <div class="rf-section-head">
            <h4>AI 评审历史</h4>
            <span class="small tertiary">每次评审单独保留，不覆盖旧结果</span>
          </div>
          <div v-if="!workspace.ai_runs.length" class="rf-empty">还没有 AI 评审记录，可在用例页点击「AI 评审」。</div>
          <div v-for="run in workspace.ai_runs" :key="run.id" class="rf-run">
            <div class="rf-run-head">
              <span class="rf-score" :class="run.score >= 80 ? 'good' : run.score >= 60 ? 'warn' : 'bad'">{{ run.score }}</span>
              <span class="small">{{ verdictLabel(run.verdict) }}</span>
              <span class="small tertiary">{{ formatTime(run.created_at) }} · {{ run.case_count }} 条用例</span>
              <span v-if="run.issues.length" class="rf-chip">{{ run.issues.length }} 个问题</span>
            </div>
            <p v-if="run.summary" class="small tertiary rf-run-summary">{{ run.summary }}</p>
            <details v-if="run.issues.length" class="rf-details">
              <summary>查看问题清单</summary>
              <ul>
                <li v-for="(issue, index) in run.issues" :key="index">
                  <b>{{ issue.case || '整体' }}</b>：{{ issue.detail }}<template v-if="issue.fix">（建议：{{ issue.fix }}）</template>
                </li>
              </ul>
            </details>
          </div>
        </section>

        <section class="rf-section">
          <div class="rf-section-head">
            <h4>版本历史</h4>
            <span class="small tertiary">确认入库与评审通过会自动生成版本</span>
          </div>
          <div v-if="caseSetStatus === 'generated'" class="rf-version-create">
            <n-input v-model:value="versionReason" :disabled="writing" placeholder="本次存版说明（可选）" maxlength="200" />
            <button class="btn btn-secondary btn-sm" :disabled="writing || !!blockedReason" @click="createVersion">
              {{ versioning ? '存版中…' : '创建版本' }}
            </button>
          </div>
          <p v-else class="small tertiary">已确认/已废弃用例集不再手动存版；确认入库时已自动生成版本。</p>

          <div v-if="!workspace.versions.length" class="rf-empty">还没有版本快照。</div>
          <div v-for="version in workspace.versions" :key="version.id" class="rf-version">
            <div class="rf-version-main">
              <b>v{{ version.version }}</b>
              <span class="small">{{ version.reason || '未填写说明' }}</span>
              <span class="small tertiary">{{ version.case_count }} 条 · {{ formatTime(version.created_at) }} · {{ version.created_by_name || '成员' }}</span>
            </div>
            <div class="rf-version-actions">
              <button class="link-btn" @click="showDiff(version.version)">对比上一版</button>
              <button class="link-btn" @click="restore(version.version)">回滚为新草稿</button>
            </div>
          </div>

          <div v-if="diff" class="rf-diff">
            <div class="rf-diff-head">
              <b>v{{ diff.base_version }} → v{{ diff.target_version }}</b>
              <span class="small tertiary">新增 {{ diff.added_count }} · 删除 {{ diff.removed_count }} · 修改 {{ diff.changed_count }}</span>
              <button class="link-btn" @click="diff = null">关闭</button>
            </div>
            <p v-if="diff.truncated" class="small tertiary">明细超过 500 条，仅展示前 500 条。</p>
            <div v-if="diff.added.length" class="rf-diff-group">
              <div class="small">新增</div>
              <div v-for="item in diff.added" :key="`a-${item.id}`" class="rf-diff-row">+ {{ item.name }}</div>
            </div>
            <div v-if="diff.removed.length" class="rf-diff-group">
              <div class="small">删除</div>
              <div v-for="item in diff.removed" :key="`r-${item.id}`" class="rf-diff-row">- {{ item.name }}</div>
            </div>
            <div v-if="diff.changed.length" class="rf-diff-group">
              <div class="small">字段修改</div>
              <div v-for="item in diff.changed" :key="`c-${item.id}`" class="rf-diff-row">
                <b>{{ item.name }}</b>
                <span v-for="field in item.fields" :key="field.field" class="rf-diff-field">
                  {{ field.label }}：{{ displayValue(field.before) }} → {{ displayValue(field.after) }}
                </span>
              </div>
            </div>
          </div>
        </section>
      </template>
    </n-drawer-content>
  </n-drawer>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useDialog, useMessage } from 'naive-ui'

import { api } from '../../api/http'
import type { CaseReviewRequestDiff, CaseReviewWorkspace, CaseVersionDiff } from '../../api/types'
import { getErrorMessage } from '../../utils/error'
import { formatTimestamp } from '../../utils/format'
import { useViewer } from '../../composables/useViewer'

const props = defineProps<{
  show: boolean
  setId: string
  setName?: string
  caseSetStatus?: string
  setRevision?: number | null
  hasUnsavedChanges?: boolean
  busy?: boolean
  access?: { can_edit: boolean; can_confirm: boolean; can_cancel: boolean; can_delete: boolean }
  // 只用 id/name/module 做评论关联展示，避免绑定页面完整的可编辑行类型。
  cases?: Array<{ id: string; name: string; module?: string }>
}>()

const emit = defineEmits<{
  (event: 'update:show', value: boolean): void
  (event: 'restored', caseSetId: string): void
}>()

const message = useMessage()
const dialog = useDialog()
const viewer = useViewer()
const canEditDraft = computed(() => !viewer.enforced.value || !props.access || Boolean(props.access.can_edit))
/** 服务端仍为权威：前端仅按角色与请求关系隐藏无权限入口。 */
function canDecideRequest(request: { created_by?: string | null; assignee_id?: string | null } | null | undefined): boolean {
  if (!viewer.enforced.value) return true
  const uid = viewer.user.value?.id
  if (!uid || !request) return false
  if (request.created_by === uid) return false
  if (viewer.role.value === 'owner' || viewer.role.value === 'admin') return true
  return Boolean(request.assignee_id && request.assignee_id === uid)
}
function canWithdrawRequest(request: { status?: string; created_by?: string | null; decided_by?: string | null } | null | undefined): boolean {
  if (!viewer.enforced.value) return true
  const uid = viewer.user.value?.id
  if (!uid || !request) return false
  if (viewer.role.value === 'owner' || viewer.role.value === 'admin') return true
  if (request.status === 'pending') return request.created_by === uid
  return request.decided_by === uid
}
function canReassignRequest(request: { status?: string; created_by?: string | null } | null | undefined): boolean {
  if (!request || request.status !== 'pending') return false
  const uid = viewer.user.value?.id
  if (!uid) return false
  if (viewer.role.value === 'owner' || viewer.role.value === 'admin') return true
  return request.created_by === uid
}

const workspace = ref<CaseReviewWorkspace | null>(null)
const loading = ref(false)
const error = ref('')
const members = ref<Array<{ label: string; value: string }>>([])
const membersLoading = ref(false)
const membersError = ref('')
const membersLoaded = ref(false)
const assigneeId = ref<string | null>(null)
const reassignId = ref<string | null>(null)
const dueAt = ref('')
const requestNote = ref('')
const decisionNote = ref('')
const commentBody = ref('')
const commentCaseId = ref<string | null>(null)
const versionReason = ref('')
const diff = ref<CaseVersionDiff | null>(null)
const requestDiff = ref<CaseReviewRequestDiff | null>(null)
const withdrawReason = ref('')
const starting = ref(false)
const deciding = ref(false)
const commenting = ref(false)
const versioning = ref(false)
const withdrawing = ref(false)
const restoring = ref(false)
let generation = 0
let loadGeneration = 0
let membersGeneration = 0

const STATE_LABELS: Record<string, string> = {
  draft: '未评审',
  reviewing: '评审中',
  approved: '已通过',
  changes_requested: '待修改',
}
const VERDICT_LABELS: Record<string, string> = {
  pass: '通过',
  needs_fix: '待修改',
  reject: '不通过',
}

const stateLabel = computed(() => {
  const method = workspace.value?.confirmation_method
  if (method === 'human_review') return '人工评审通过'
  if (method === 'direct') return '直接确认入库'
  if (method === 'unknown' || props.caseSetStatus === 'confirmed') return '已入库 · 确认方式未知'
  return STATE_LABELS[workspace.value?.review_state || 'draft'] || '未评审'
})
const reassigning = ref(false)
const writing = computed(() => starting.value || deciding.value || commenting.value || versioning.value || withdrawing.value || restoring.value || reassigning.value)
const blockedReason = computed(() => {
  if (props.busy) return '正在加载、保存或确认用例，请完成后再操作。'
  if (props.hasUnsavedChanges) return '当前修改尚未保存，请先保存后再操作。'
  if (!Number.isInteger(props.setRevision)) return '尚未加载有效用例修订。'
  if (workspace.value && workspace.value.revision !== props.setRevision) return '正文已更新，请刷新用例后再操作。'
  return ''
})
const decisionBlockedReason = computed(() => {
  if (blockedReason.value) return blockedReason.value
  if (workspace.value?.active_request?.revision !== props.setRevision) return '请求对应的修订与当前正文不同，请查看差异并重新发起评审。'
  return ''
})
const assigneeOptions = computed(() => {
  const selfId = viewer.user.value?.id
  return selfId ? members.value.filter(item => item.value !== selfId) : members.value
})
const reassignOptions = computed(() => {
  const creatorId = workspace.value?.active_request?.created_by
  return members.value.filter(item => item.value !== creatorId)
})
const caseOptions = computed(() =>
  (props.cases || []).map((item) => ({
    label: `${item.module ? `[${item.module}] ` : ''}${item.name}`,
    value: item.id,
  })),
)

async function load(): Promise<void> {
  const target = props.setId
  if (!target || !props.show) return
  const epoch = generation
  const serial = ++loadGeneration
  const isCurrent = () => current(target, epoch) && serial === loadGeneration
  loading.value = true
  error.value = ''
  try {
    const data = await api.caseReviews.get(target)
    if (!isCurrent()) return
    workspace.value = data
    diff.value = null
    requestDiff.value = null
    decisionNote.value = ''
    commentBody.value = ''
    commentCaseId.value = null
    versionReason.value = ''
    reassignId.value = null
    if (!membersLoaded.value && !membersLoading.value && !membersError.value) void loadMembers()
  } catch (err: unknown) {
    if (!isCurrent()) return
    workspace.value = null
    error.value = getErrorMessage(err, '读取评审记录失败')
  } finally {
    if (isCurrent()) loading.value = false
  }
}

/** 分页读取完整成员目录；关闭或切集后迟到的结果不能覆盖新选择。 */
async function loadMembers(): Promise<void> {
  if (!props.show || !props.setId || membersLoading.value) return
  const target = props.setId
  const epoch = generation
  const serial = ++membersGeneration
  const isCurrent = () => current(target, epoch) && serial === membersGeneration
  membersLoading.value = true
  membersError.value = ''
  try {
    const users = await api.users.listAll()
    if (!isCurrent()) return
    members.value = users.filter((user) => !user.disabled)
      .map((user) => ({ label: user.username, value: user.id }))
    membersLoaded.value = true
  } catch (err: unknown) {
    if (!isCurrent()) return
    members.value = []
    membersError.value = getErrorMessage(err, '读取成员失败，请重试')
  } finally {
    if (isCurrent()) membersLoading.value = false
  }
}

// 所有异步响应只作用于发起时仍打开的同一用例集。
function current(target: string, epoch: number): boolean {
  return props.show && props.setId === target && generation === epoch
}

function updateShow(value: boolean): void {
  if (value) { emit('update:show', true); return }
  if (requestNote.value.trim() || decisionNote.value.trim() || commentBody.value.trim()
      || versionReason.value.trim() || withdrawReason.value.trim()) {
    dialog.warning({
      title: '关闭评审工作台', content: '尚有未提交的输入，关闭后将丢失。',
      positiveText: '关闭', negativeText: '继续编辑',
      onPositiveClick: () => emit('update:show', false),
    })
  } else emit('update:show', false)
}

async function startReview(): Promise<void> {
  if (!props.setId || writing.value || membersLoading.value || blockedReason.value || props.setRevision == null) return
  const target = props.setId
  const epoch = generation
  starting.value = true
  try {
    const result = await api.caseReviews.createRequest(target, {
      assignee_id: assigneeId.value || undefined,
      due_at: dueAt.value ? new Date(dueAt.value).toISOString() : undefined,
      note: requestNote.value.trim(),
      expected_revision: props.setRevision,
    })
    if (!current(target, epoch)) return
    workspace.value = result
    requestNote.value = ''
    dueAt.value = ''
    message.success('评审已发起')
  } catch (err: unknown) {
    if (current(target, epoch)) message.error(getErrorMessage(err, '发起评审失败'))
  } finally {
    if (current(target, epoch)) starting.value = false
  }
}

async function decide(decision: 'approved' | 'changes_requested'): Promise<void> {
  const request = workspace.value?.active_request
  if (!props.setId || !request || writing.value || decisionBlockedReason.value || props.setRevision == null) return
  if (!canDecideRequest(request)) {
    message.warning('仅被指派评审人或团队负责人可决策，且不能评审自己发起的请求')
    return
  }
  if (decision === 'changes_requested' && !decisionNote.value.trim()) {
    message.warning('要求修改时必须填写原因')
    return
  }
  const target = props.setId
  const epoch = generation
  deciding.value = true
  try {
    const result = await api.caseReviews.decide(target, request.id, {
      decision,
      note: decisionNote.value.trim(),
      expected_revision: props.setRevision,
    })
    if (!current(target, epoch)) return
    workspace.value = result
    decisionNote.value = ''
    message.success(decision === 'approved' ? '评审已通过' : '已要求修改')
  } catch (err: unknown) {
    if (current(target, epoch)) message.error(getErrorMessage(err, '提交评审结论失败'))
  } finally {
    if (current(target, epoch)) deciding.value = false
  }
}

async function withdraw(requestId: string): Promise<void> {
  if (!props.setId || writing.value || blockedReason.value || props.setRevision == null || !withdrawReason.value.trim()) return
  const targetRequest = workspace.value?.active_request?.id === requestId
    ? workspace.value?.active_request
    : workspace.value?.outstanding_requests.find(item => item.id === requestId)
  if (!canWithdrawRequest(targetRequest)) {
    message.warning('仅发起人、原评审人或团队负责人可撤回该请求/意见')
    return
  }
  const target = props.setId
  const epoch = generation
  withdrawing.value = true
  try {
    const result = await api.caseReviews.withdraw(target, requestId, withdrawReason.value.trim(), props.setRevision)
    if (!current(target, epoch)) return
    workspace.value = result
    withdrawReason.value = ''
    message.success('已记录撤回理由')
  } catch (err: unknown) {
    if (current(target, epoch)) message.error(getErrorMessage(err, '撤回失败'))
  } finally {
    if (current(target, epoch)) withdrawing.value = false
  }
}

async function reassign(requestId: string): Promise<void> {
  const active = workspace.value?.active_request
  if (!props.setId || !active || !reassignId.value || writing.value || decisionBlockedReason.value || props.setRevision == null) return
  const target = props.setId
  const epoch = generation
  reassigning.value = true
  try {
    const result = await api.caseReviews.reassign(target, requestId, {
      assignee_id: reassignId.value,
      expected_revision: props.setRevision,
    })
    if (!current(target, epoch)) return
    workspace.value = result
    reassignId.value = null
    message.success('评审负责人已改派')
  } catch (err: unknown) {
    if (current(target, epoch)) message.error(getErrorMessage(err, '改派评审失败'))
  } finally {
    if (current(target, epoch)) reassigning.value = false
  }
}

async function showRequestDiff(requestId: string): Promise<void> {
  if (!props.setId) return
  const target = props.setId
  const epoch = generation
  const serial = ++loadGeneration
  try {
    const result = await api.caseReviews.requestDiff(target, requestId)
    if (current(target, epoch) && serial === loadGeneration) requestDiff.value = result
  } catch (err: unknown) {
    if (current(target, epoch) && serial === loadGeneration) message.error(getErrorMessage(err, '读取评审差异失败'))
  }
}

async function addComment(): Promise<void> {
  if (!props.setId || writing.value || !commentBody.value.trim()) return
  const target = props.setId
  const epoch = generation
  commenting.value = true
  try {
    const result = await api.caseReviews.addComment(target, {
      body: commentBody.value.trim(),
      case_item_id: commentCaseId.value || undefined,
    })
    if (!current(target, epoch)) return
    workspace.value = result
    commentBody.value = ''
    commentCaseId.value = null
    message.success('评论已添加')
  } catch (err: unknown) {
    if (current(target, epoch)) message.error(getErrorMessage(err, '添加评论失败'))
  } finally {
    if (current(target, epoch)) commenting.value = false
  }
}

async function createVersion(): Promise<void> {
  if (!props.setId || writing.value || blockedReason.value) return
  if (props.caseSetStatus !== 'generated') {
    message.warning('只有草稿用例集可以手动存版')
    return
  }
  const target = props.setId
  const epoch = generation
  versioning.value = true
  try {
    await api.caseReviews.createVersion(target, versionReason.value.trim())
    if (!current(target, epoch)) return
    versionReason.value = ''
    await load()
    if (current(target, epoch)) message.success('版本已创建')
  } catch (err: unknown) {
    if (current(target, epoch)) message.error(getErrorMessage(err, '创建版本失败'))
  } finally {
    if (current(target, epoch)) versioning.value = false
  }
}

async function showDiff(version: number): Promise<void> {
  if (!props.setId) return
  const target = props.setId
  const epoch = generation
  const serial = ++loadGeneration
  try {
    const result = await api.caseReviews.diff(target, version)
    if (current(target, epoch) && serial === loadGeneration) diff.value = result
  } catch (err: unknown) {
    if (current(target, epoch) && serial === loadGeneration) message.error(getErrorMessage(err, '读取版本差异失败'))
  }
}

function restore(version: number): void {
  if (!props.setId || writing.value) return
  const target = props.setId
  const epoch = generation
  dialog.warning({
    title: `回滚到 v${version}`,
    content: '将基于该版本创建一个新草稿，不会修改当前用例集或历史版本。',
    positiveText: '创建草稿',
    negativeText: '取消',
    onPositiveClick: async () => {
      if (!current(target, epoch) || writing.value) return
      restoring.value = true
      try {
        const result = await api.caseReviews.restore(target, version)
        if (!current(target, epoch)) return
        message.success('已创建回滚草稿')
        emit('restored', result.case_set_id)
        emit('update:show', false)
      } catch (err: unknown) {
        if (current(target, epoch)) message.error(getErrorMessage(err, '回滚失败'))
      } finally {
        if (current(target, epoch)) restoring.value = false
      }
    },
  })
}

/** 时间戳展示统一走 utils/format，空值显示「—」，无法解析时原样展示。 */
const formatTime = (value?: string | null) => formatTimestamp(value)

function verdictLabel(value: string): string {
  return VERDICT_LABELS[value] || value || '—'
}

function requestLabel(status: string): string {
  const labels: Record<string, string> = {
    pending: '待评审',
    approved: '已通过',
    changes_requested: '要求修改',
    cancelled: '已取消',
  }
  return labels[status] || status || '—'
}

function caseName(caseId: string): string {
  const item = (props.cases || []).find((entry) => entry.id === caseId)
  return item ? item.name : '已删除用例'
}

function displayValue(value: unknown): string {
  if (value == null || value === '') return '空'
  if (typeof value === 'object') return JSON.stringify(value)
  return String(value)
}

watch(() => [props.show, props.setId] as const, ([visible]) => {
  generation++
  loadGeneration++
  membersGeneration++
  members.value = []
  membersLoading.value = false
  membersError.value = ''
  membersLoaded.value = false
  assigneeId.value = null
  workspace.value = null
  loading.value = false
  error.value = ''
  requestNote.value = ''
  decisionNote.value = ''
  commentBody.value = ''
  versionReason.value = ''
  withdrawReason.value = ''
  requestDiff.value = null
  diff.value = null
  starting.value = false
  deciding.value = false
  commenting.value = false
  versioning.value = false
  withdrawing.value = false
  restoring.value = false
  if (visible) void load()
}, { flush: 'sync' })
onBeforeUnmount(() => { generation++; loadGeneration++; membersGeneration++ })
</script>

<style scoped>
.rf-state {
  padding: 48px 20px;
  text-align: center;
  color: var(--text-tertiary);
  font-size: var(--font-size-md);
}

.rf-error {
  margin-bottom: 10px;
  color: var(--danger, #b91c1c);
}

.rf-summary {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
  padding: 10px 12px;
  border: 1px solid var(--border, #e5e7eb);
  border-radius: 10px;
  background: var(--bg-elevated);
  margin-bottom: 14px;
}

.rf-summary-main {
  display: flex;
  align-items: center;
  gap: 9px;
  flex-wrap: wrap;
}

.rf-badge {
  display: inline-flex;
  align-items: center;
  border-radius: 999px;
  padding: 2px 9px;
  font-size: var(--font-size-xs);
  font-weight: 600;
}

.rf-badge-draft { color: var(--text-secondary); background: rgba(107, 114, 128, 0.12); }
.rf-badge-reviewing { color: #b45309; background: rgba(245, 158, 11, 0.14); }
.rf-badge-approved { color: #15803d; background: rgba(34, 197, 94, 0.14); }
.rf-badge-changes_requested { color: #b91c1c; background: rgba(239, 68, 68, 0.12); }

.rf-section {
  border-top: 1px solid var(--border, #e5e7eb);
  padding: 14px 0;
}

.rf-section-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  margin-bottom: 10px;
}

.rf-section-head h4 {
  margin: 0;
  font-size: var(--font-size-base);
}

.rf-card {
  border: 1px solid var(--border, #e5e7eb);
  border-radius: 10px;
  padding: 12px;
  background: var(--bg-main);
}

.rf-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px;
}

.rf-field {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin-bottom: 10px;
}

.rf-label {
  font-size: var(--font-size-sm);
  color: var(--text-secondary);
}

.rf-native-input {
  height: 34px;
  padding: 0 10px;
  border: 1px solid var(--border, #d1d5db);
  border-radius: 8px;
  background: var(--bg-main);
  color: var(--text-primary);
  font-size: var(--font-size-base);
}

.rf-actions {
  display: flex;
  gap: 8px;
  justify-content: flex-end;
  margin-top: 6px;
}

.rf-note {
  margin: 0 0 10px;
  padding: 8px 10px;
  border-radius: 8px;
  background: rgba(15, 23, 42, 0.04);
  color: var(--text-secondary);
  font-size: var(--font-size-sm);
  line-height: 1.6;
}

.rf-empty {
  padding: 14px 4px;
  color: var(--text-tertiary);
  font-size: var(--font-size-sm);
}

.rf-comment-form {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-bottom: 12px;
}

.rf-comment {
  border: 1px solid var(--border, #e5e7eb);
  border-radius: 10px;
  padding: 10px 12px;
  margin-bottom: 8px;
}

.rf-comment-head {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  margin-bottom: 5px;
}

.rf-comment-body {
  margin: 0;
  font-size: var(--font-size-sm);
  line-height: 1.7;
  color: var(--text-secondary);
  white-space: pre-wrap;
}

.rf-chip {
  display: inline-flex;
  align-items: center;
  border-radius: 999px;
  background: var(--bg-elevated);
  color: var(--text-secondary);
  padding: 1px 7px;
  font-size: var(--font-size-xs);
}

.rf-run {
  border: 1px solid var(--border, #e5e7eb);
  border-radius: 10px;
  padding: 10px 12px;
  margin-bottom: 8px;
}

.rf-run-head {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.rf-score {
  font-size: 22px;
  font-weight: 700;
  line-height: 1;
}

.rf-score.good { color: #2f8f63; }
.rf-score.warn { color: #c08a2e; }
.rf-score.bad { color: #c0504d; }

.rf-run-summary {
  margin: 6px 0 0;
  line-height: 1.6;
}

.rf-details {
  margin-top: 6px;
  font-size: var(--font-size-sm);
  color: var(--text-secondary);
}

.rf-details ul {
  margin: 6px 0 0;
  padding-left: 18px;
  line-height: 1.7;
}

.rf-version-create {
  display: flex;
  gap: 8px;
  margin-bottom: 10px;
}

.rf-version {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 8px 10px;
  border: 1px solid var(--border, #e5e7eb);
  border-radius: 8px;
  margin-bottom: 6px;
}

.rf-version-main {
  display: flex;
  align-items: baseline;
  gap: 8px;
  flex-wrap: wrap;
}

.rf-version-actions {
  display: flex;
  gap: 8px;
  flex-shrink: 0;
}

.rf-diff {
  margin-top: 10px;
  padding: 10px 12px;
  border: 1px solid var(--border, #e5e7eb);
  border-radius: 10px;
  background: var(--bg-elevated);
}

.rf-diff-head {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  margin-bottom: 8px;
}

.rf-diff-group {
  margin-top: 8px;
}

.rf-diff-row {
  font-size: var(--font-size-sm);
  line-height: 1.8;
  color: var(--text-secondary);
  white-space: pre-wrap;
}

.rf-diff-field {
  display: inline-block;
  margin-left: 10px;
  color: var(--text-tertiary);
}

@media (max-width: 700px) {
  .rf-grid {
    grid-template-columns: 1fr;
  }

  .rf-version {
    align-items: flex-start;
    flex-direction: column;
  }
}
</style>
