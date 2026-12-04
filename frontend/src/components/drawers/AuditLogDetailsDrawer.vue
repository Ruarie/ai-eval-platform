<template>
  <n-drawer :show="show" :width="'min(720px, 100vw)'" placement="right" @update:show="$emit('update:show', $event)">
    <n-drawer-content title="日志详情" closable>
      <div v-if="entry" class="aa-detail-body">
        <header class="aa-detail-head">
          <span class="aa-detail-number">记录 #{{ entry.id }}</span>
          <h2>{{ auditActionLabel(entry.action) }}</h2>
          <code>{{ entry.action }}</code>
        </header>
        <p class="aa-detail-note">
          只读日志 · 列表读取于 {{ auditTime(readAt).full }}。
          <span v-if="stale">列表已更新，当前保留打开时的记录快照。</span>
          <span v-else-if="uncertain">列表查询尚未成功，当前来自上次成功结果。</span>
        </p>
        <dl class="aa-detail-meta">
          <div><dt>发生时间（{{ timezone }}）</dt><dd>{{ auditTime(entry.at || entry.ts).full }}</dd></div>
          <div><dt>原始时间</dt><dd><code>{{ entry.at || entry.ts || '未记录' }}</code></dd></div>
          <div><dt>操作人</dt><dd>{{ auditActor(entry) }}</dd></div>
          <div><dt>操作人 ID</dt><dd><code>{{ entry.actor_id || '未记录' }}</code></dd></div>
          <div><dt>对象类型</dt><dd>{{ auditTargetLabel(target.type) }}<code v-if="target.type">（{{ target.type }}）</code></dd></div>
          <div><dt>来源 IP</dt><dd><code>{{ entry.ip || '未记录' }}</code></dd></div>
          <div class="aa-detail-wide"><dt>完整对象 ID</dt><dd><code>{{ target.id || '未记录' }}</code></dd></div>
        </dl>
        <section class="aa-detail-section">
          <h3>操作明细</h3>
          <p class="aa-detail-help">明细为记录原值，不从操作名称推断执行结果。明确的凭据字段仅在展示副本中脱敏。</p>
          <dl v-if="fields.length" class="aa-detail-fields">
            <div v-for="[key, value] in fields" :key="key"><dt><code>{{ key }}</code></dt><dd><pre>{{ auditValue(value) }}</pre></dd></div>
          </dl>
          <p v-else class="aa-detail-empty">{{ emptyDetailText }}</p>
        </section>
        <details class="aa-detail-json">
          <summary>完整记录 JSON（凭据已脱敏）</summary>
          <pre tabindex="0" aria-label="完整日志 JSON">{{ JSON.stringify(entry, null, 2) }}</pre>
        </details>
      </div>
    </n-drawer-content>
  </n-drawer>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import type { AuditEntry } from '../../api/adminConsole'
import { auditActionLabel } from '../../utils/auditActions'
import { auditActor, auditTarget, auditTargetLabel, auditTime, auditValue } from '../../utils/adminAudit'

/** 仅消费打开时的深复制展示快照；没有详情请求、修改、删除或工具执行入口。 */
const props = defineProps<{ show: boolean; entry: AuditEntry | null; readAt: string; timezone: string;
  stale: boolean; uncertain: boolean }>()
defineEmits<{ (event: 'update:show', value: boolean): void }>()
const target = computed(() => props.entry ? auditTarget(props.entry) : { type: null, id: null })
const fields = computed(() => Object.entries(props.entry?.detail || {}))
/** 区分服务端明确空对象、null 与缺失字段，不能把已返回的空明细说成未提供。 */
const emptyDetailText = computed(() => props.entry?.detail === null ? '这条记录的明细为 null。'
  : props.entry?.detail === undefined ? '这条记录未提供明细字段。' : '这条记录的明细为空对象（{}）。')
</script>

<style scoped>
/* 明细与长 ID 始终可读；完整 JSON 在抽屉内部滚动，不压缩手机字阶。 */
.aa-detail-body { display: flex; flex-direction: column; gap: var(--space-5); min-width: 0; color: var(--text-primary); font-size: var(--font-size-base); line-height: 1.65; }
.aa-detail-head h2 { margin: 6px 0; font-size: var(--font-size-xl); overflow-wrap: anywhere; }
.aa-detail-body code { font: var(--font-size-base)/1.65 var(--font-mono); overflow-wrap: anywhere; }
.aa-detail-number, .aa-detail-head > code, .aa-detail-meta dt, .aa-detail-help { color: var(--text-secondary); }
.aa-detail-note { margin: 0; padding: var(--space-3) var(--space-4); border: 1px solid var(--border-subtle); border-radius: var(--radius-lg); background: var(--bg-elevated); color: var(--text-secondary); overflow-wrap: anywhere; }
.aa-detail-meta { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--space-4) var(--space-5); margin: 0; }
.aa-detail-meta dd { margin: var(--space-1) 0 0; overflow-wrap: anywhere; }
.aa-detail-wide { grid-column: 1 / -1; }
.aa-detail-section h3 { margin: 0; font-size: var(--font-size-lg); }
.aa-detail-help { margin: var(--space-2) 0 var(--space-4); }
.aa-detail-fields { margin: 0; display: grid; gap: var(--space-3); }
.aa-detail-fields > div { padding: var(--space-3) var(--space-4); border: 1px solid var(--border-subtle); border-radius: var(--radius-lg); min-width: 0; }
.aa-detail-fields dt { color: var(--text-secondary); }
.aa-detail-fields dd { margin: var(--space-2) 0 0; min-width: 0; }
.aa-detail-fields pre { margin: 0; color: var(--text-primary); font: var(--font-size-base)/1.65 var(--font-mono); white-space: pre-wrap; overflow-wrap: anywhere; }
.aa-detail-empty { margin: 0; color: var(--text-secondary); }
.aa-detail-json { min-width: 0; }
.aa-detail-json summary { width: fit-content; color: var(--primary); cursor: pointer; }
.aa-detail-json summary:focus-visible { outline: 2px solid var(--primary); outline-offset: 4px; border-radius: var(--radius-sm); }
.aa-detail-json > pre { margin: var(--space-3) 0 0; padding: var(--space-4); max-width: 100%; max-height: 360px; overflow: auto; border: 1px solid var(--border-subtle); border-radius: var(--radius-lg); background: var(--bg-elevated); color: var(--text-primary); font: var(--font-size-base)/1.65 var(--font-mono); white-space: pre; tab-size: 2; }
@media (max-width: 600px) { .aa-detail-meta { grid-template-columns: minmax(0, 1fr); } }
</style>
