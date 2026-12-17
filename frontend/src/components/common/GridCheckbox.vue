<template>
  <!-- 点击交给单元格统一处理，保留 Shift 连选。键盘激活原生按钮也只触发一次。 -->
  <button
    type="button"
    role="checkbox"
    class="clean-chk-box"
    :class="{ checked, mixed: partial && !checked }"
    :aria-checked="checked ? 'true' : partial ? 'mixed' : 'false'"
    :aria-label="label"
    :title="label"
  >
    <svg v-if="checked || partial" width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
      <path :d="checked ? 'M20 6 9 17l-5-5' : 'M5 12h14'" />
    </svg>
  </button>
</template>

<script setup lang="ts">
defineProps<{ checked: boolean; partial?: boolean; label: string }>()
</script>

<style scoped>
.clean-chk-box {
  display: grid;
  place-items: center;
  width: 18px;
  height: 18px;
  margin: 0 auto;
  padding: 0;
  background: var(--bg-main);
  border: 1.5px solid var(--text-quaternary);
  border-radius: 4px;
  cursor: pointer;
}
.clean-chk-box:hover { border-color: var(--accent-ai); }
.clean-chk-box.checked,
.clean-chk-box.mixed {
  color: var(--btn-primary-fg);
  border-color: var(--btn-primary-bg);
  background: var(--btn-primary-bg);
}
</style>
