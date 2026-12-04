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
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  margin-bottom: 20px;
}
.compare-modes a {
  border: 1px solid var(--border-default);
  background: var(--bg-card);
  color: var(--text-secondary);
  padding: 9px 16px;
  border-radius: var(--radius-md);
  font-size: 16px;
  text-decoration: none;
}
.compare-modes a[aria-current='page'] {
  border-color: var(--accent-ai);
  color: var(--accent-ai);
  background: var(--t-agent);
}
.compare-modes a:focus-visible {
  outline: 2px solid var(--accent-ai);
  outline-offset: 3px;
}
</style>
