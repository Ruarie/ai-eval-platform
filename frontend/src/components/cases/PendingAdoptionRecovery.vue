<template>
  <div v-if="pending || problem || resolvedId" role="status" class="candidate-notice check-warning">
    <template v-if="pending || problem">
      <p>{{ problem || '上次保存结果尚未核对。页面刷新后可查询回执，已输入的候选不会存入浏览器。' }}</p>
      <button v-if="pending" class="btn btn-secondary btn-sm" :disabled="checking" @click="check">核对上次保存</button>
      <button class="btn btn-secondary btn-sm" :disabled="checking" @click="discard">放弃跟踪上次保存</button>
    </template>
    <template v-else>
      <p>已核对上次保存，草稿尚需审核。</p>
      <router-link :to="{ path: '/cases', query: { set_id: resolvedId } }">打开上次保存的草稿</router-link>
    </template>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useDialog } from 'naive-ui'
import { api } from '../../api/http'
import { discardPendingAdoption, forgetAdoption, readPendingAdoption, type PendingAdoption } from '../../utils/adoptionIntent'
import { getErrorStatus, getErrorMessage } from '../../utils/error'

const dialog = useDialog()
const pending = ref<PendingAdoption | null>(null)
const problem = ref('')
const checking = ref(false)
const resolvedId = ref('')
onMounted(() => {
  try { pending.value = readPendingAdoption() } catch (err) { problem.value = getErrorMessage(err) }
})

async function check() {
  if (!pending.value || checking.value) return
  checking.value = true
  try {
    const receipt = await api.cases.getAdoptionIntent(pending.value.id)
    if (receipt.operation !== pending.value.operation) throw new Error('回执与原操作不一致，请联系管理员核对')
    await api.cases.getSet(receipt.case_set_id)
    forgetAdoption(pending.value.id)
    resolvedId.value = receipt.case_set_id
    pending.value = null
    problem.value = ''
  } catch (err) {
    problem.value = getErrorStatus(err) === 404
      ? '回执暂不可见，原请求可能仍在处理，也可能未完成；请稍后再核对。'
      : getErrorMessage(err, '暂时无法核对上次保存')
  } finally { checking.value = false }
}

function discard() {
  dialog.warning({ title: '放弃跟踪上次保存？',
    content: '上次请求仍可能完成并创建或修改草稿。继续后如需另存，请先核对生成记录和用例集。',
    positiveText: '放弃跟踪', negativeText: '继续等待', onPositiveClick: () => {
      try { discardPendingAdoption(); pending.value = null; problem.value = '' }
      catch (err) { problem.value = getErrorMessage(err) }
    } })
}
</script>
