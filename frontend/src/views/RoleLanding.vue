<template>
  <div class="role-landing">正在跳转到工作台…</div>
</template>

<script setup lang="ts">
import { onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '../stores/auth'
import { roleHome } from '../utils/roleAccess'

const router = useRouter()
const auth = useAuthStore()

/** 兜底：路由守卫未接管根路径时按当前角色落地。 */
onMounted(() => {
  void router.replace(roleHome(auth.user?.role))
})
</script>

<style scoped>
.role-landing {
  min-height: 100dvh;
  display: grid;
  place-items: center;
  color: var(--text-secondary);
  background: var(--bg-main);
}
</style>
