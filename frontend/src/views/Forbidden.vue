<template>
  <div class="forbidden-page">
    <div class="forbidden-card">
      <div class="forbidden-code">403</div>
      <h1>无权访问</h1>
      <p>当前账号没有访问该页面的权限，或账号角色不在平台允许范围内。</p>
      <p class="forbidden-role">当前角色：{{ roleLabel(auth.user?.role) }}</p>
      <div class="forbidden-actions">
        <n-button type="primary" @click="logout">退出登录</n-button>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { useRouter } from 'vue-router'
import { useAuthStore } from '../stores/auth'
import { roleLabel } from '../utils/roleAccess'
import { markLoggingOut } from '../utils/logoutState'

const router = useRouter()
const auth = useAuthStore()

/** 未知角色或无权限时只提供退出入口，不展示任何业务数据。 */
async function logout() {
  try {
    await auth.logout()
  } finally {
    markLoggingOut()
    await router.replace('/login')
  }
}
</script>

<style scoped>
.forbidden-page {
  min-height: 100dvh;
  display: grid;
  place-items: center;
  padding: 24px;
  background: var(--bg-main);
  color: var(--text-primary);
}
.forbidden-card {
  width: min(100%, 440px);
  padding: 32px;
  border-radius: var(--radius-xl, 18px);
  border: 1px solid var(--border-subtle);
  background: var(--bg-card);
  text-align: center;
}
.forbidden-code {
  font-family: var(--font-mono);
  font-size: 48px;
  font-weight: 700;
  color: var(--accent-error);
  line-height: 1.1;
  margin-bottom: 12px;
}
.forbidden-card h1 {
  font-size: var(--font-size-xl, 22px);
  margin: 0 0 12px;
}
.forbidden-card p {
  margin: 0 0 12px;
  color: var(--text-secondary);
  font-size: 16px;
  line-height: 1.7;
}
.forbidden-role {
  font-weight: 600;
}
.forbidden-actions {
  margin-top: 20px;
}
</style>
