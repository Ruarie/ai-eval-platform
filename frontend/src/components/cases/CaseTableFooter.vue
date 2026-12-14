<template>
  <!-- 4. 底部固定分页工具栏 (Table Pagination Bar) -->
  <div v-if="visible" class="table-pagination-bar">
    <div class="pagination-info">
      <span class="pagination-total">
        共 <strong class="mono">{{ displayedCount }}</strong> 条用例
        <span class="pagination-pages mono">（第 {{ page }} / {{ totalPages }} 页）</span>
      </span>
      <span v-if="hasFilter" class="pagination-filter-tag">
        已从全部 {{ totalCount }} 条中过滤
      </span>
      <span v-if="selectedCount > 0" class="pagination-selection-tag">
        已勾选 {{ selectedCount }} 条
      </span>
    </div>
    <div class="pagination-controls">
      <n-pagination
        v-model:page="page"
        v-model:page-size="pageSize"
        :item-count="displayedCount"
        :page-sizes="[10, 20, 50, 100]"
        show-size-picker
        show-quick-jumper
      />
    </div>
  </div>

  <!-- 5. 底部浮动批量操作栏 (Floating Action Dock) -->
  <transition name="slide-up">
    <div v-if="selectedCount > 0" class="floating-batch-dock">
      <div class="batch-dock-info">
        <span class="batch-dock-badge">{{ selectedCount }}</span>
        <span class="batch-dock-text">已选择 / 筛选共 {{ displayedCount }} 条</span>
      </div>
      <div class="batch-dock-actions">
        <button
          v-if="selectedCount < displayedCount"
          class="btn btn-compact btn-ghost btn-sm"
          @click="emit('check-all-displayed')"
        >
          全选所有筛选用例 ({{ displayedCount }})
        </button>
        <button v-if="canEditCases" class="btn btn-compact btn-danger btn-sm" @click="emit('batch-delete')">
          批量删除 ({{ selectedCount }})
        </button>
        <span v-else class="small tertiary">该用例集仅供查看</span>
        <button class="btn btn-compact btn-ghost btn-sm" @click="emit('uncheck-all')">
          取消选择
        </button>
      </div>
    </div>
  </transition>
</template>

<script setup lang="ts">
/** 分页页码与每页条数由 Cases.vue 持有：表格切片、键盘导航都读同一份。 */
const page = defineModel<number>('page', { required: true })
const pageSize = defineModel<number>('pageSize', { required: true })

defineProps<{
  /** 当前用例集是否已有行；空集不显示分页栏。 */
  visible: boolean
  displayedCount: number
  totalCount: number
  totalPages: number
  hasFilter: boolean
  selectedCount: number
  canEditCases: boolean
}>()

const emit = defineEmits<{
  (e: 'check-all-displayed'): void
  (e: 'batch-delete'): void
  (e: 'uncheck-all'): void
}>()
</script>

<style scoped src="../../styles/views/case-table-footer.css"></style>
