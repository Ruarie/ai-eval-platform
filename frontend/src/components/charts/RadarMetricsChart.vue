<template>
  <div ref="chartRef" class="radar-metrics-chart"></div>
</template>

<script setup lang="ts">
import { ref, watch, onMounted, onBeforeUnmount } from 'vue'
import { echarts } from './echarts'
import type { BenchmarkScore } from '../../api/types'

/**
 * 多维度对比雷达图（对齐原型 report.html bm-radar）：
 * 4 维 = 主指标得分 / 低失败率 / 低延迟 / Judge 裁判分，全部归一化到 0~1。
 */
const props = defineProps<{
  scores: BenchmarkScore[]
}>()

const chartRef = ref<HTMLDivElement | null>(null)
let chart: echarts.ECharts | null = null
let themeObserver: MutationObserver | null = null
let resizeObserver: ResizeObserver | null = null

/** 协议档配色循环：读取语义令牌，随明暗主题切换，不写死色值。 */
const PALETTE_TOKENS = ['--c-dispatch', '--c-profiles', '--c-kb', '--c-cases', '--c-users']
const PALETTE_FALLBACK = ['#275d9a', '#93500d', '#096976', '#0b6a4c', '#42566c']

/** 延迟归一化：'820ms'/'1.1s'/数字 统一转毫秒后按 2s 封顶折算 */
function latencyScore(latency?: string | number): number {
  if (latency === undefined) return 0
  const ms = typeof latency === 'number' ? latency : latency.endsWith('ms') ? parseFloat(latency) : parseFloat(latency) * 1000
  if (Number.isNaN(ms)) return 0
  return Math.max(0, 1 - ms / 2000)
}

function buildOption() {
  const style = chartRef.value ? getComputedStyle(chartRef.value) : null
  const textColor = style?.getPropertyValue('--text-secondary').trim() || '#4b5563'
  const borderColor = style?.getPropertyValue('--border-subtle').trim() || '#e5e7eb'
  const monoFont = style?.getPropertyValue('--font-mono').trim() || 'monospace'
  const palette = PALETTE_TOKENS.map((token, index) =>
    style?.getPropertyValue(token).trim() || PALETTE_FALLBACK[index])
  return {
    tooltip: { trigger: 'item', textStyle: { fontSize: 16 } },
    legend: {
      show: props.scores.length > 1,
      bottom: 0,
      textStyle: { fontFamily: monoFont, fontSize: 16, color: textColor },
    },
    radar: {
      indicator: [
        { name: '主指标得分', max: 1 },
        { name: '低失败率', max: 1 },
        { name: '低延迟', max: 1 },
        { name: '裁判得分', max: 1 },
      ],
      radius: (chartRef.value?.clientWidth ?? 0) < 480 ? '50%' : '62%',
      splitLine: { lineStyle: { color: borderColor } },
      axisLine: { lineStyle: { color: borderColor } },
      splitArea: { show: false },
      axisName: { color: textColor, fontFamily: monoFont, fontSize: 16 },
    },
    series: [
      {
        type: 'radar',
        symbolSize: 4,
        data: props.scores.map((s, i) => ({
          name: s.profile_name || s.profile,
          value: [
            s.contain ?? 0,
            1 - (s.fail_rate ?? 0),
            latencyScore(s.latency),
            (s.judge ?? 0) / 5,
          ],
          lineStyle: { color: palette[i % palette.length], width: 1.8 },
          itemStyle: { color: palette[i % palette.length] },
          areaStyle: { color: palette[i % palette.length], opacity: 0.12 },
        })),
      },
    ],
  }
}

function render() {
  if (!chartRef.value) return
  if (!chart) chart = echarts.init(chartRef.value)
  chart.setOption(buildOption(), true)
}

function handleResize() {
  if (!chart) return
  chart.resize()
  render()
}

onMounted(() => {
  render()
  // 画布不会继承 CSS 变量，主题切换时显式重绘文字和网格颜色。
  themeObserver = new MutationObserver(render)
  themeObserver.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] })
  if (typeof ResizeObserver !== 'undefined' && chartRef.value) {
    resizeObserver = new ResizeObserver(handleResize)
    resizeObserver.observe(chartRef.value)
  } else window.addEventListener('resize', handleResize)
})
watch(() => props.scores, render, { deep: true })
onBeforeUnmount(() => {
  themeObserver?.disconnect()
  resizeObserver?.disconnect()
  window.removeEventListener('resize', handleResize)
  chart?.dispose()
  chart = null
})

</script>

<style scoped>
.radar-metrics-chart {
  width: 100%;
  height: 300px;
}
</style>
