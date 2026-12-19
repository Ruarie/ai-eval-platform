<template>
  <aside id="case-set-resources" class="nordic-sidebar">
    <div class="sidebar-header">
      <div class="sidebar-title-row">
        <div class="sidebar-title">
          <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" class="title-icon">
            <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
            <polyline points="14 2 14 8 20 8" />
            <line x1="16" y1="13" x2="8" y2="13" />
            <line x1="16" y1="17" x2="8" y2="17" />
            <polyline points="10 9 9 9 8 9" />
          </svg>
          <span>用例集资源</span>
        </div>
        <div class="sidebar-actions">
          <button class="btn btn-compact btn-ghost-subtle btn-xs" aria-label="导入 Excel 用例" @click="emit('import-excel')">
            导入 Excel
          </button>
          <button class="btn btn-compact btn-ghost-subtle btn-xs" title="通过 PRD 或接口需求自动推导用例集" aria-label="PRD 用例推导向导" @click="emit('open-ai-gen')">
            + PRD 推导
          </button>
          <button class="btn btn-compact btn-ghost-subtle btn-xs" title="新建空用例集" aria-label="新建空用例集" @click="emit('create-empty')">
            + 新建
          </button>
        </div>
      </div>

      <!-- 搜索输入框 -->
      <div class="search-box">
        <svg class="search-icon" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
          <circle cx="11" cy="11" r="8" />
          <line x1="21" y1="21" x2="16.65" y2="16.65" />
        </svg>
        <input v-model="search" class="search-input" placeholder="搜索用例集..." aria-label="搜索用例集" />
        <button v-if="search" class="clear-search-btn" aria-label="清空搜索" @click="search = ''"><GlyphIcon name="x" :size="14" /></button>
      </div>
    </div>

    <div v-if="directoryPages > 1 || directoryPage > 1" class="directory-pagination" aria-label="用例集目录分页">
      <span>共 {{ directoryTotal }} 个集合</span>
      <button class="btn btn-compact btn-secondary btn-xs" aria-label="上一页集合" :disabled="directoryLoading || directoryPage <= 1" @click="emit('change-page', -1)">上一页</button>
      <span>{{ directoryPage }} / {{ directoryPages }}</span>
      <button class="btn btn-compact btn-secondary btn-xs" aria-label="下一页集合" :disabled="directoryLoading || directoryPage >= directoryPages" @click="emit('change-page', 1)">下一页</button>
    </div>
    <div v-if="directoryError" class="directory-error" role="alert">
      目录读取失败，<button class="btn btn-compact btn-ghost-subtle btn-xs" @click="emit('retry')">重试</button>
    </div>
    <div v-if="currentSet && !folders.some(folder => folder.items.some(item => item.id === currentSet?.id))" class="directory-current" role="status" aria-label="当前选择不在本页">当前选择（不在本页）：{{ currentSet.name }}</div>

    <!-- 搜索和分页由服务端完成；本页为空时保留加载及失败状态。 -->
    <div ref="treeContentRef" class="tree-content custom-scroll">
      <div v-for="folder in visibleFolders" :key="folder.id" class="folder-group" :data-fid="folder.id">
        <!-- 文件夹节点 -->
        <div
          class="tree-node folder-node"
          :class="{ open: folder.open }"
          @click="toggleFolder(folder)"
          @contextmenu.prevent.stop="emit('context-menu', $event, 'folder', folder.id)"
        >
          <span class="chevron-icon" :class="{ rotated: folder.open }">
            <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
              <polyline points="9 18 15 12 9 6" />
            </svg>
          </span>
          <svg class="folder-icon" width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
            <path v-if="folder.open" d="m6 14 1.5-2.9A2 2 0 0 1 9.24 10H20a2 2 0 0 1 1.94 2.5l-1.54 6a2 2 0 0 1-1.95 1.5H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h3.9a2 2 0 0 1 1.69.9l.81 1.2a2 2 0 0 0 1.67.9H18a2 2 0 0 1 2 2v2" />
            <path v-else d="M20 20a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.9a2 2 0 0 1-1.69-.9L9.6 3.9A2 2 0 0 0 7.93 3H4a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2Z" />
          </svg>
          <span class="node-name">{{ folder.name }}</span>
          <span class="node-badge" title="本页数量">{{ folder.items.length }}</span>
        </div>

        <!-- 用例集子项目 -->
        <div v-if="folder.open" class="folder-children">
          <div
            v-for="item in folder.items"
            :key="item.id"
            class="tree-node file-node"
            :class="{ active: activeSetId === item.id }"
            :title="`${item.name} · ${statusLabel(item.status)}`"
            @click="emit('select-set', item.id)"
            @contextmenu.prevent.stop="emit('context-menu', $event, 'file', item.id)"
          >
            <span class="file-icon case-set" :class="`status-${item.status}`">
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                <polyline points="9 11 12 14 22 4" />
                <path d="M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11" />
              </svg>
            </span>
            <span class="node-name">{{ item.name }}</span>
            <span class="version-badge" :class="`badge-${item.status}`">
              {{ statusLabel(item.status) }}
            </span>
            <span v-if="item.status === 'generated'" class="pending-dot" title="AI 自动生成草稿，待确认"></span>
          </div>
        </div>
      </div>

      <div v-if="!directoryLoading && !directoryError && !visibleFolders.length" class="tree-empty">
        <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" class="empty-icon">
          <circle cx="11" cy="11" r="8" />
          <line x1="21" y1="21" x2="16.65" y2="16.65" />
        </svg>
        <p>{{ search.trim() ? `无匹配结果「${search.trim()}」` : '暂无用例集，点击上方「+ PRD 推导」或「+ 新建」' }}</p>
      </div>
    </div>

    <!-- 调宽手柄 -->
    <div
      class="sidebar-resizer"
      :class="{ active: resizing }"
      title="拖拽调整侧栏宽度 · 双击复位为 280px"
      @mousedown="startResize"
      @dblclick="resetWidth"
    >
      <div class="resizer-bar"></div>
    </div>
  </aside>
</template>

<script setup lang="ts">
import { computed, onUnmounted, ref } from 'vue'
import GlyphIcon from '../common/GlyphIcon.vue'
import { useMessage } from 'naive-ui'
import type { CaseSet } from '../../api/types'
import { writeStorage } from '../../utils/storage'

/** 目录树文件夹节点；open 由父组件持有，折叠状态跨组件切换不丢。 */
export interface CaseTreeFolder {
  id: string
  name: string
  open: boolean
  items: CaseSet[]
}

const props = defineProps<{
  folders: CaseTreeFolder[]
  activeSetId: string
  search: string
  width: number
  currentSet?: CaseSet
  directoryPage: number
  directoryPages: number
  directoryTotal: number
  directoryLoading: boolean
  directoryError: boolean
}>()

const emit = defineEmits<{
  (e: 'update:search', value: string): void
  (e: 'update:width', value: number): void
  (e: 'toggle-folder', folder: CaseTreeFolder): void
  (e: 'select-set', id: string): void
  (e: 'context-menu', event: MouseEvent, type: 'file' | 'folder', targetId: string): void
  (e: 'import-excel'): void
  (e: 'open-ai-gen'): void
  (e: 'create-empty'): void
  (e: 'change-page', offset: number): void
  (e: 'retry'): void
}>()

const message = useMessage()

const search = computed({
  get: () => props.search,
  set: (value: string) => emit('update:search', value),
})

/** 目录数字仅代表服务端返回的当前页。 */
const visibleFolders = computed(() => props.folders.filter(folder => folder.items.length > 0))
const treeContentRef = ref<HTMLElement | null>(null)
defineExpose({
  getScrollTop: () => treeContentRef.value?.scrollTop || 0,
  setScrollTop: (value: number) => { if (treeContentRef.value) treeContentRef.value.scrollTop = value },
})

function statusLabel(status: CaseSet['status']): string {
  return status === 'confirmed' ? '已入库' : status === 'cancelled' ? '已废弃' : '草稿'
}

function toggleFolder(folder: CaseTreeFolder) {
  emit('toggle-folder', folder)
}

// ─── 侧边栏拖拽调宽 ───
const TREE_W_KEY = 'ae_ft_w_cases_nordic'
const MIN_W = 200
const MAX_W = 500
const DEFAULT_W = 280
const resizing = ref(false)

function clampWidth(w: number) {
  return Math.min(MAX_W, Math.max(MIN_W, Math.round(w)))
}

let stopResize: (() => void) | null = null
function startResize(e: MouseEvent) {
  e.preventDefault()
  stopResize?.()
  resizing.value = true
  const startX = e.clientX
  const startW = props.width
  const move = (ev: MouseEvent) => emit('update:width', clampWidth(startW + ev.clientX - startX))
  const up = () => {
    resizing.value = false
    writeStorage('local', TREE_W_KEY, String(props.width))
    window.removeEventListener('mousemove', move)
    window.removeEventListener('mouseup', up)
    stopResize = null
  }
  stopResize = up
  window.addEventListener('mousemove', move)
  window.addEventListener('mouseup', up)
}

function resetWidth() {
  emit('update:width', DEFAULT_W)
  writeStorage('local', TREE_W_KEY, String(DEFAULT_W))
  message.info(`侧栏宽度已复位为 ${DEFAULT_W}px`)
}

onUnmounted(() => {
  // 拖拽中离开页面时 mouseup 不会到达：主动解绑，避免 window 监听泄漏。
  stopResize?.()
})
</script>

<style scoped src="../../styles/views/case-folder-tree.css"></style>
<style scoped src="../../styles/components/grid-directory.css"></style>
