<template>
  <div class="media-preview" :class="{ 'no-anim': noAnim }">
    <button type="button" class="media-frame" @click="open = true">
      <img
        :src="src"
        :alt="filename || '生成图片'"
        class="media-img"
        :class="{ 'is-loaded': loaded }"
        loading="lazy"
        decoding="async"
        @load="loaded = true"
        @error="loaded = true"
      />
      <span class="media-hint">点击预览</span>
    </button>
    <div class="media-actions">
      <span class="media-name">{{ filename || '生成图片' }}</span>
      <a class="media-download" :href="src" :download="filename || 'image.png'" target="_blank" rel="noopener">
        下载
      </a>
    </div>
  </div>

  <ImagePreviewModal v-model:show="open" :src="src" :filename="filename" />
</template>

<script setup lang="ts">
import { ref, watch } from 'vue'
import ImagePreviewModal from './ImagePreviewModal.vue'

const props = defineProps<{
  src: string
  filename?: string
  noAnim?: boolean
}>()

const open = ref(false)
const loaded = ref(false)

// 换图后重新走一遍柔焦合焦，避免上一张的完成态直接套在新图上。
watch(() => props.src, () => { loaded.value = false })
</script>

<style scoped>
.media-preview {
  max-width: min(420px, 88%);
  margin: 6px 0 10px;
  animation: msg-in 0.26s cubic-bezier(0.2, 0.9, 0.3, 1);
}
.media-preview.no-anim {
  animation: none;
}
.media-frame {
  position: relative;
  display: block;
  width: 100%;
  padding: 0;
  border: 1px solid var(--border-subtle);
  border-radius: 12px;
  overflow: hidden;
  background: var(--bg-elevated);
  cursor: zoom-in;
  /* 锁死宽高比：图片解码完成前就占住最终位置，消息列表不再被顶开。 */
  aspect-ratio: 16 / 10;
}
.media-img {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  object-fit: contain;
  background: var(--code-bg);
  opacity: 0;
  filter: blur(14px);
  transform: scale(1.03);
  transition: opacity 420ms ease, filter 520ms var(--ease-out), transform 520ms var(--ease-out);
}
.media-img.is-loaded {
  opacity: 1;
  filter: blur(0);
  transform: scale(1);
}
.media-hint {
  position: absolute;
  right: 8px;
  bottom: 8px;
  font-size: var(--font-size-xs);
  color: #e2e8f0;
  background: rgba(15, 23, 42, 0.72);
  padding: 2px 8px;
  border-radius: 999px;
}
.media-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 6px;
  padding: 0 2px;
}
.media-name {
  font-size: var(--font-size-sm);
  color: var(--text-secondary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.media-download {
  margin-left: auto;
  font-size: var(--font-size-sm);
  color: var(--accent-ai, #10b981);
  text-decoration: none;
}
@keyframes msg-in {
  from {
    opacity: 0;
    transform: translateY(8px);
  }
  to {
    opacity: 1;
    transform: none;
  }
}
@media (prefers-reduced-motion: reduce) {
  .media-img {
    transition: none;
    filter: none;
    transform: none;
  }
}
</style>
