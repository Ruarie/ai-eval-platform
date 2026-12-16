<template>
  <div class="model-compare-shell">
    <nav class="compare-modes" aria-label="模型对比模式">
      <router-link to="/model-compare" :aria-current="history ? undefined : 'page'"
        >用例生成对比</router-link
      >
      <router-link
        :to="{ path: '/model-compare', query: { view: 'history' } }"
        :aria-current="history ? 'page' : undefined"
        >历史评测查询</router-link
      >
    </nav>
    <HistoricalModelCompare v-if="history" />
    <ModelCaseCompareWorkbench v-else />
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import ModelCaseCompareWorkbench from '../components/compare/ModelCaseCompareWorkbench.vue'
import HistoricalModelCompare from './HistoricalModelCompare.vue'

const route = useRoute()
// 原 benchmark 书签继续进历史视图，不把历史任务误当成新的用例对比作业。
const history = computed(
  () => route.query.view === 'history' || typeof route.query.task_id === 'string',
)
</script>

<style scoped>
.model-compare-shell {
  min-width: 0;
}
.compare-modes {
  display: inline-flex;
  gap: 4px;
  flex-wrap: wrap;
  padding: 4px;
  border-radius: var(--radius-pill);
  background: var(--bg-elevated);
  border: 1px solid var(--border-subtle);
  margin-bottom: 20px;
}
.compare-modes a {
  border: 1px solid transparent;
  background: transparent;
  color: var(--text-secondary);
  padding: 7px 16px;
  border-radius: var(--radius-pill);
  font-size: 16px;
  text-decoration: none;
  transition: background-color var(--t-fast) var(--ease-out), color var(--t-fast) var(--ease-out);
}
.compare-modes a[aria-current='page'] {
  border-color: var(--primary-border);
  color: var(--accent-ai);
  background: var(--bg-surface);
  font-weight: 600;
  box-shadow: var(--shadow-sm);
}
.compare-modes a:focus-visible {
  outline: 2px solid var(--accent-ai);
  outline-offset: 3px;
}
</style>
