<template>
  <n-drawer :show="show" :width="'min(760px, 100vw)'" placement="right" @update:show="$emit('update:show', $event)">
    <n-drawer-content title="工具契约详情" closable>
      <div v-if="tool" class="mc-detail-body">
        <header class="mc-detail-head"><h2>{{ tool.display_name || tool.name }}</h2><code>{{ tool.name }}</code><p>{{ tool.desc || '接口未返回工具说明' }}</p></header>
        <div class="mc-detail-notice"><strong>{{ stale ? '打开时的旧目录快照' : '只读契约快照' }}</strong><p>目录读取：{{ formatTimestamp(catalogAt) }}。{{ stale ? '目录已刷新；当前详情保留打开时的内容，关闭后重新打开可核对最新目录。' : '元数据不代表本次执行成功，也不是当前会话授权。' }}</p><p v-if="catalogUncertain">目录刷新未完成或读取失败，当前仍显示上次目录快照。</p></div>
        <dl class="mc-detail-specs">
          <div><dt>工具通道</dt><dd>{{ mcpChannelLabel(mcpToolChannel(tool)) }}</dd></div>
          <div><dt>服务标识</dt><dd><code>{{ tool.server_id || '未标注' }}</code></dd></div>
          <div><dt>权限标识</dt><dd>{{ mcpPermissionLabel(tool.permission) }}</dd></div>
          <div><dt>风险声明</dt><dd>{{ mcpRiskLabel(tool.risk_level) }}</dd></div>
          <div><dt>目录状态</dt><dd>{{ mcpRegistrationLabel(tool.enabled) }}</dd></div>
          <div><dt>调用超时声明</dt><dd>{{ mcpNumber(tool.timeout_s, ' s') }}</dd></div>
          <div><dt>确认声明</dt><dd>{{ mcpConfirmationLabel(tool.requires_confirmation) }}</dd></div>
          <div><dt>执行模式声明</dt><dd>{{ tool.execution_mode === 'short' ? '短调用' : tool.execution_mode === 'long' ? '长调用' : '未标注' }}</dd></div>
        </dl>
        <p class="mc-detail-help">是否可执行及是否需要确认，仍由实际会话权限、专家能力与执行门禁共同裁决。未声明强制确认不表示所有会话都能自动执行。</p>

        <section v-for="schema in schemas" :key="schema.key" class="mc-detail-section">
          <h3>{{ schema.title }}</h3>
          <p>以下为顶层摘要，嵌套字段、数组项与完整约束见原始 Schema。</p>
          <div v-if="schema.fields.length" class="mc-schema-fields">
            <article v-for="field in schema.fields" :key="field.name" class="mc-schema-field"><div class="mc-schema-field-head"><code>{{ field.name }}</code><span>{{ field.type }}</span><strong>{{ field.required ? '必填' : '未声明必填' }}</strong></div><p>{{ field.description }}</p><p v-if="field.constraints" class="mc-schema-constraints">{{ field.constraints }}</p></article>
          </div>
          <p v-else class="mc-detail-notice">{{ mcpSchemaEmptyLabel(schema.value) }}</p>
          <details class="mc-detail-json"><summary>{{ schema.fullTitle }}</summary><pre tabindex="0">{{ mcpJson(schema.value) }}</pre></details>
        </section>

        <section class="mc-detail-section"><h3>权限与失败恢复声明</h3><p>{{ tool.recovery_policy?.default_hint || '未返回恢复提示，请依据错误码与服务端日志核对，不盲目重试有副作用的调用。' }}</p><details class="mc-detail-json"><summary>完整权限声明</summary><pre tabindex="0">{{ mcpJson(tool.permission_policy) }}</pre></details><details class="mc-detail-json"><summary>完整恢复声明</summary><pre tabindex="0">{{ mcpJson(tool.recovery_policy) }}</pre></details></section>

        <section class="mc-detail-section"><h3>MCP 调用观察</h3>
          <p v-if="mcpToolChannel(tool) === 'native'">该工具属于原生通道，不在 MCP Host 统计口径内；实际使用请查看对应智能体回合的历史轨迹。</p>
          <p v-else-if="!metrics">尚未取得调用观察快照，不能据此判断是否使用过。</p>
          <template v-else><p>读取时间：{{ formatTimestamp(metricsAt) }}{{ metricsStale ? ' · 上次快照' : '' }}。仅当前 API 进程，不是全平台历史。</p><dl v-if="metric" class="mc-detail-specs"><div><dt>记录调用</dt><dd>{{ mcpNumber(metric.total) }}</dd></div><div><dt>记录失败</dt><dd>{{ mcpNumber(metric.failure) }}</dd></div><div><dt>记录超时</dt><dd>{{ mcpNumber(metric.timeout) }}</dd></div><div><dt>平均耗时</dt><dd>{{ metric.total > 0 ? mcpNumber(metric.avg_latency_ms, ' ms') : '—' }}</dd></div><div><dt>最近错误码</dt><dd>{{ metric.last_error_code || '未记录' }}</dd></div></dl><p v-else>本进程暂无该工具的调用记录，不代表没有接入智能体。</p></template>
        </section>
      </div>
    </n-drawer-content>
  </n-drawer>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import type { McpMetricsResponse, McpTool } from '../../api/types'
import { formatTimestamp } from '../../utils/format'
import { mcpChannelLabel, mcpConfirmationLabel, mcpJson, mcpNumber, mcpPermissionLabel,
  mcpRegistrationLabel, mcpRiskLabel, mcpSchemaEmptyLabel, mcpSchemaFields, mcpToolChannel,
  mcpToolMetric } from '../../utils/mcpCenter'

/** 详情只消费页面已读取的登记快照，打开/切换 Schema 不产生网络或工具调用。 */
const props = defineProps<{ show: boolean; tool: McpTool | null; catalogAt: string; stale: boolean; catalogUncertain: boolean;
  metrics: McpMetricsResponse | null; metricsAt: string; metricsStale: boolean }>()
defineEmits<{ (event: 'update:show', value: boolean): void }>()
const metric = computed(() => props.tool ? mcpToolMetric(props.tool, props.metrics) : undefined)
const schemas = computed(() => [
  { key: 'input', title: '输入参数', fullTitle: '完整输入 Schema', value: props.tool?.parameters_schema, fields: mcpSchemaFields(props.tool?.parameters_schema) },
  { key: 'output', title: '输出结构', fullTitle: '完整输出 Schema', value: props.tool?.output_schema, fields: mcpSchemaFields(props.tool?.output_schema) },
])
</script>

<style scoped>
/* 详情正文保持 16px；原始 JSON 有独立滚动，不把嵌套内容压到手机外。 */
.mc-detail-body { display: flex; flex-direction: column; gap: 20px; min-width: 0; font-size: var(--font-size-base); line-height: 1.65; }
.mc-detail-body p { margin: 6px 0 0; color: var(--text-secondary); overflow-wrap: anywhere; }
.mc-detail-body code { font: var(--font-size-base)/1.6 var(--font-mono); overflow-wrap: anywhere; }
.mc-detail-head h2 { margin: 0 0 8px; font-size: 22px; line-height: 1.4; overflow-wrap: anywhere; }
.mc-detail-head > code { color: var(--text-secondary); }
.mc-detail-notice { margin: 0; padding: 12px 16px; border: 1px solid var(--border-subtle); border-radius: var(--radius-lg); background: var(--bg-elevated); }
.mc-detail-specs { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px 20px; margin: 0; }
.mc-detail-specs dt { color: var(--text-secondary); }
.mc-detail-specs dd { margin: 4px 0 0; color: var(--text-primary); overflow-wrap: anywhere; }
.mc-detail-help { padding-bottom: 16px; border-bottom: 1px solid var(--border-subtle); }
.mc-detail-section { min-width: 0; }
.mc-detail-section h3 { margin: 0; font-size: var(--font-size-lg); }
.mc-schema-fields { display: grid; gap: 10px; margin-top: 12px; }
.mc-schema-field { padding: 12px; border: 1px solid var(--border-subtle); border-radius: var(--radius-lg); background: var(--bg-card); }
.mc-schema-field-head { display: flex; align-items: baseline; flex-wrap: wrap; gap: 8px 14px; }
.mc-schema-field-head code { font-weight: 600; }
.mc-schema-field-head span { color: var(--text-secondary); }
.mc-schema-field-head strong { color: var(--text-primary); font-weight: 500; }
.mc-schema-constraints { font-family: var(--font-mono); white-space: pre-wrap; }
.mc-detail-json { margin-top: 12px; min-width: 0; }
.mc-detail-json summary { color: var(--primary); cursor: pointer; width: fit-content; }
.mc-detail-json pre { max-width: 100%; max-height: 360px; margin: 10px 0 0; overflow: auto; padding: 14px; border: 1px solid var(--border-subtle); border-radius: var(--radius-lg); background: var(--bg-elevated); color: var(--text-primary); font: var(--font-size-base)/1.65 var(--font-mono); white-space: pre; tab-size: 2; }
.mc-detail-body summary:focus-visible, .mc-detail-body pre:focus-visible { outline: 2px solid var(--primary); outline-offset: 3px; }
@media (max-width: 460px) { .mc-detail-specs { grid-template-columns: minmax(0, 1fr); } }
</style>
