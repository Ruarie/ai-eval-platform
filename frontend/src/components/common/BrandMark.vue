<template>
  <span class="brand-mark" aria-hidden="true">
    <svg viewBox="0 0 32 32" fill="none" stroke-linecap="round" stroke-linejoin="round">
      <path d="M5 25 14.4 6.6a1.8 1.8 0 0 1 3.2 0L27 25" stroke="currentColor" stroke-width="3.8" />
      <path d="m12 20 3.1 3.1L25.6 12" stroke="var(--brand-light)" stroke-width="3.5" />
    </svg>
  </span>
</template>

<style scoped>
.brand-mark {
  display: inline-grid;
  place-items: center;
  flex: none;
  width: var(--mark-size, 36px);
  aspect-ratio: 1;
  border-radius: 28%;
  color: var(--brand-ink);
  background: var(--brand-bg);
  box-shadow: var(--shadow-sm), inset 0 1px 1px var(--glass-rim-b);
}
.brand-mark svg { width: 80%; }
</style>
