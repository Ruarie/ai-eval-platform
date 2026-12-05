<template>
  <div ref="chartRef" class="stress-series-chart"></div>
</template>

<script setup lang="ts">
import { ref, watch, onMounted, onBeforeUnmount } from 'vue'
import { echarts } from './echarts'
import type { StressSeriesPoint } from '../../api/types'

/**
 * 压测时序性能曲线（对齐原型 report.html stress-chart）：
 * 三轴线图 = QPS（左轴）/ P99 RT ms（右轴）/ 错误率 %（隐藏第三轴）。
 */
const props = defineProps<{
  series: StressSeriesPoint[]
}>()

const chartRef = ref<HTMLDivElement | null>(null)
let chart: echarts.ECharts | null = null
let themeObserver: MutationObserver | null = null
let resizeObserver: ResizeObserver | null = null

function buildOption() {
  const labels = props.series.map(p => p.ts)
  const style = chartRef.value ? getComputedStyle(chartRef.value) : null
  const textColor = style?.getPropertyValue('--text-secondary').trim() || '#4b5563'
  const borderColor = style?.getPropertyValue('--border-subtle').trim() || '#e5e7eb'
  return {
    tooltip: { trigger: 'axis', textStyle: { fontSize: 16 } },
    legend: {
      bottom: 0,
      textStyle: { fontFamily: 'JetBrains Mono, monospace', fontSize: 16, color: textColor },
    },
    grid: { left: 65, right: 70, top: 28, bottom: 64 },
    xAxis: {
      type: 'category',
      data: labels,
      axisLine: { lineStyle: { color: borderColor } },
      axisLabel: { fontFamily: 'JetBrains Mono, monospace', fontSize: 16, color: textColor },
    },
    yAxis: [
      {
        type: 'value',
        name: 'QPS',
        position: 'left',
        nameTextStyle: { fontSize: 16, color: textColor },
        splitLine: { lineStyle: { color: borderColor } },
        axisLabel: { fontFamily: 'JetBrains Mono, monospace', fontSize: 16, color: textColor },
      },
      {
        type: 'value',
        name: 'P99 (ms)',
        position: 'right',
        splitLine: { show: false },
        nameTextStyle: { fontSize: 16, color: textColor },
        axisLabel: { fontFamily: 'JetBrains Mono, monospace', fontSize: 16, color: textColor },
      },
      {
        // 错误率隐藏轴：数值小（%），仅参与 tooltip 与曲线映射
        type: 'value',
        show: false,
      },
    ],
    series: [
      {
        name: 'QPS',
        type: 'line',
        smooth: true,
        symbolSize: 5,
        data: props.series.map(p => p.qps),
        lineStyle: { color: '#6366F1', width: 1.8 },
        itemStyle: { color: '#6366F1' },
        areaStyle: { color: '#6366F1', opacity: 0.14 },
        yAxisIndex: 0,
      },
      {
        name: 'P99 RT (ms)',
        type: 'line',
        smooth: true,
        symbolSize: 5,
        data: props.series.map(p => p.rt_ms),
        lineStyle: { color: '#0E7490', width: 1.8 },
        itemStyle: { color: '#0E7490' },
        areaStyle: { color: '#0E7490', opacity: 0.1 },
        yAxisIndex: 1,
      },
      {
        name: '错误率 (%)',
        type: 'line',
        smooth: true,
        symbolSize: 5,
        // 契约中 error_rate 为小数比率，图上按百分比呈现
        data: props.series.map(p => typeof p.error_rate === 'number' && Number.isFinite(p.error_rate) ? +((p.error_rate * 100).toFixed(2)) : null),
        lineStyle: { color: '#EF4444', width: 1.8 },
        itemStyle: { color: '#EF4444' },
        areaStyle: { color: '#EF4444', opacity: 0.1 },
        yAxisIndex: 2,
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
  chart?.resize()
}

onMounted(() => {
  render()
  // 跟随明暗主题变化重绘画布，避免固定浅色文字落在深色背景上。
  themeObserver = new MutationObserver(render)
  themeObserver.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] })
  if (typeof ResizeObserver !== 'undefined' && chartRef.value) {
    resizeObserver = new ResizeObserver(handleResize)
    resizeObserver.observe(chartRef.value)
  } else window.addEventListener('resize', handleResize)
})
watch(() => props.series, render, { deep: true })
onBeforeUnmount(() => {
  themeObserver?.disconnect()
  resizeObserver?.disconnect()
  window.removeEventListener('resize', handleResize)
  chart?.dispose()
  chart = null
})

</script>

<style scoped>
.stress-series-chart {
  width: 100%;
  height: 280px;
}
</style>
