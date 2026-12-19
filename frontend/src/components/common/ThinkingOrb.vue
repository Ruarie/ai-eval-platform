<template>
  <canvas ref="canvasRef" class="thinking-orb" width="168" height="168" aria-hidden="true"></canvas>
</template>

<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'

/**
 * Web Craft Pro V3.3 ThinkingOrb 的平台化实现。
 * 纯 2D Canvas 斐波那契轨道粒子球，无 WebGL、无第三方依赖；
 * 支持离屏停帧、主题令牌取色与 prefers-reduced-motion 静态帧。
 */

interface Rgb {
  r: number
  g: number
  b: number
}

interface Orbit {
  ro: number
  ux: number
  uy: number
  uz: number
  vx: number
  vy: number
  vz: number
  speed: number
  phase: number
  colorIndex: number
  color: Rgb
}

const canvasRef = ref<HTMLCanvasElement | null>(null)
let frameTimer = 0
let visible = true
let observer: IntersectionObserver | null = null
let themeObserver: MutationObserver | null = null
let mediaQuery: MediaQueryList | null = null
let palette: Rgb[] = [
  { r: 46, g: 168, b: 104 },
  { r: 240, g: 138, b: 60 },
  { r: 230, g: 92, b: 142 },
  { r: 13, g: 107, b: 70 },
]

const TAU = Math.PI * 2
const FALLBACK_COLORS = ['#2ea868', '#f08a3c', '#e65c8e', '#0d6b46']

function hash(index: number, seed: number) {
  const value = Math.sin(index * 127.1 + seed * 311.7) * 43758.5453
  return value - Math.floor(value)
}

/** 将主题变量解析为 RGB；解析失败时退回固定色，避免 Canvas 因渐变语法失效。 */
function parseColor(raw: string): Rgb | null {
  const value = raw.trim()
  const hex = value.match(/^#([\da-f]{3}|[\da-f]{6})$/i)
  if (hex) {
    const normalized = hex[1].length === 3
      ? hex[1].split('').map(char => char + char).join('')
      : hex[1]
    return {
      r: Number.parseInt(normalized.slice(0, 2), 16),
      g: Number.parseInt(normalized.slice(2, 4), 16),
      b: Number.parseInt(normalized.slice(4, 6), 16),
    }
  }
  const rgb = value.match(/^rgba?\(\s*([\d.]+)[,\s]+([\d.]+)[,\s]+([\d.]+)/i)
  if (!rgb) return null
  return {
    r: Math.max(0, Math.min(255, Number(rgb[1]))),
    g: Math.max(0, Math.min(255, Number(rgb[2]))),
    b: Math.max(0, Math.min(255, Number(rgb[3]))),
  }
}

function refreshPalette() {
  const styles = getComputedStyle(document.documentElement)
  const names = ['--beam-c1', '--beam-c2', '--beam-c3', '--accent-ai']
  palette = names.map((name, index) =>
    parseColor(styles.getPropertyValue(name)) ||
    parseColor(FALLBACK_COLORS[index]) ||
    { r: 226, g: 212, b: 183 },
  )
}

const orbits: Orbit[] = Array.from({ length: 10 }, (_, index) => {
  const h1 = hash(index, 1.7)
  const h2 = hash(index, 5.2)
  const h3 = hash(index, 8.9)
  const ro = 0.48 + 0.5 * h1
  const theta = h1 * TAU
  const phi = Math.acos(2 * h2 - 1)
  const nx = Math.sin(phi) * Math.cos(theta)
  const ny = Math.cos(phi)
  const nz = Math.sin(phi) * Math.sin(theta)
  let ux = -ny
  let uy = nx
  const uz = 0
  const ul = Math.max(1e-6, Math.hypot(ux, uy))
  ux /= ul
  uy /= ul
  return {
    ro,
    ux,
    uy,
    uz,
    vx: ny * uz - nz * uy,
    vy: nz * ux - nx * uz,
    vz: nx * uy - ny * ux,
    speed: (0.45 + 0.7 * h3) * (h3 > 0.5 ? 1 : -1),
    phase: h2 * 6,
    colorIndex: index % 4,
    color: palette[index % 4],
  }
})

function project(
  x: number,
  y: number,
  z: number,
  yaw: number,
  pitch: number,
  cx: number,
  cy: number,
  radius: number,
) {
  const x1 = x * Math.cos(yaw) - z * Math.sin(yaw)
  const z1 = x * Math.sin(yaw) + z * Math.cos(yaw)
  const y2 = y * Math.cos(pitch) - z1 * Math.sin(pitch)
  const z2 = y * Math.sin(pitch) + z1 * Math.cos(pitch)
  return [cx + x1 * radius, cy + y2 * radius, z2] as const
}

function reducedMotion() {
  return mediaQuery?.matches ?? false
}

/** 绘制一帧粒子球；低透明轨道点构成体积，高亮游标负责传达运行感。 */
function draw(ts: number) {
  const canvas = canvasRef.value
  if (!canvas) return
  const ctx = canvas.getContext('2d')
  if (!ctx) return

  const size = Math.max(96, Math.round(canvas.clientWidth || 132))
  const dpr = Math.min(window.devicePixelRatio || 1, 2)
  const pixels = Math.round(size * dpr)
  if (canvas.width !== pixels || canvas.height !== pixels) {
    canvas.width = pixels
    canvas.height = pixels
  }
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
  ctx.clearRect(0, 0, size, size)

  const time = reducedMotion() ? 1.2 : ts * 0.001
  const cx = size / 2
  const cy = size / 2
  const radius = size * 0.39
  // 粒子尺寸随画布缩放：空态把球缩到 146px 时，固定像素的轨道点会细到看不见。
  const unit = size / 132
  const dots: Array<{ x: number; y: number; z: number; r: number; a: number; color: Rgb }> = []

  // 球体内部的柔光只给体积感，不参与旋转，避免与品牌芯抢注意力。
  const glow = ctx.createRadialGradient(cx, cy, radius * 0.12, cx, cy, radius * 1.04)
  glow.addColorStop(0, `rgba(${palette[0].r},${palette[0].g},${palette[0].b},0.13)`)
  glow.addColorStop(1, `rgba(${palette[0].r},${palette[0].g},${palette[0].b},0)`)
  ctx.fillStyle = glow
  ctx.beginPath()
  ctx.arc(cx, cy, radius * 1.04, 0, TAU)
  ctx.fill()

  // 外层两道极细光学环只提示球体边界，不抢占空态文字。
  for (let ring = 0; ring < 2; ring++) {
    ctx.beginPath()
    ctx.ellipse(cx, cy, radius * (0.94 + ring * 0.14), radius * (0.36 + ring * 0.10), -0.28 + ring * 0.56, 0, TAU)
    ctx.strokeStyle = `rgba(${palette[ring === 0 ? 0 : 2].r},${palette[ring === 0 ? 0 : 2].g},${palette[ring === 0 ? 0 : 2].b},${0.13 - ring * 0.04})`
    ctx.lineWidth = 1
    ctx.stroke()
  }

  for (const orbit of orbits) {
    const color = palette[orbit.colorIndex % palette.length]
    for (let index = 0; index < 14; index++) {
      const angle = (index / 14) * TAU
      const [px, py, z] = project(
        (orbit.ux * Math.cos(angle) + orbit.vx * Math.sin(angle)) * orbit.ro,
        (orbit.uy * Math.cos(angle) + orbit.vy * Math.sin(angle)) * orbit.ro,
        (orbit.uz * Math.cos(angle) + orbit.vz * Math.sin(angle)) * orbit.ro,
        time * 0.25,
        0.32,
        cx,
        cy,
        radius,
      )
      dots.push({ x: px, y: py, z, r: 0.9 * unit + 0.35, a: 0.26 + 0.26 * ((z + 1) / 2), color })
    }
    for (let marker = 0; marker < 2; marker++) {
      const angle = time * orbit.speed + marker * Math.PI + orbit.phase
      const [px, py, z] = project(
        (orbit.ux * Math.cos(angle) + orbit.vx * Math.sin(angle)) * orbit.ro,
        (orbit.uy * Math.cos(angle) + orbit.vy * Math.sin(angle)) * orbit.ro,
        (orbit.uz * Math.cos(angle) + orbit.vz * Math.sin(angle)) * orbit.ro,
        time * 0.25,
        0.32,
        cx,
        cy,
        radius,
      )
      const depth = (z + 1) / 2
      dots.push({ x: px, y: py, z, r: (1.6 + 1.7 * depth) * unit + 0.4, a: 0.5 + 0.45 * depth, color })
    }
  }

  dots.sort((left, right) => left.z - right.z)
  for (const dot of dots) {
    ctx.fillStyle = `rgba(${dot.color.r},${dot.color.g},${dot.color.b},${dot.a.toFixed(2)})`
    ctx.beginPath()
    ctx.arc(dot.x, dot.y, dot.r, 0, TAU)
    ctx.fill()
  }
}

function loop() {
  frameTimer = 0
  draw(performance.now())
  // 约 16fps 的低频调度：旋转按 performance.now 计算速度不变，
  // 避免低功耗设备与假时钟推进场景被逐帧 Canvas 重绘拖慢。
  if (visible && !reducedMotion()) frameTimer = window.setTimeout(loop, 64)
}

function syncAnimation() {
  if (frameTimer) {
    clearTimeout(frameTimer)
    frameTimer = 0
  }
  refreshPalette()
  orbits.forEach((orbit, index) => {
    orbit.color = palette[index % palette.length]
  })
  draw(performance.now())
  if (visible && !reducedMotion()) frameTimer = window.setTimeout(loop, 64)
}

function handleMotionPreference() {
  syncAnimation()
}

onMounted(() => {
  const canvas = canvasRef.value
  if (!canvas) return
  mediaQuery = window.matchMedia('(prefers-reduced-motion: reduce)')
  mediaQuery.addEventListener('change', handleMotionPreference)
  refreshPalette()
  orbits.forEach((orbit, index) => {
    orbit.color = palette[index % palette.length]
  })

  // 页面隐藏或球体离开视口时停帧，避免后台常驻占用主线程。
  if ('IntersectionObserver' in window) {
    observer = new IntersectionObserver(entries => {
      visible = entries[0]?.isIntersecting ?? true
      if (visible) syncAnimation()
      else if (frameTimer) {
        clearTimeout(frameTimer)
        frameTimer = 0
      }
    }, { threshold: 0.05 })
    observer.observe(canvas)
  }

  themeObserver = new MutationObserver(syncAnimation)
  themeObserver.observe(document.documentElement, {
    attributes: true,
    attributeFilter: ['data-theme'],
  })
  syncAnimation()
})

onBeforeUnmount(() => {
  if (frameTimer) clearTimeout(frameTimer)
  observer?.disconnect()
  themeObserver?.disconnect()
  mediaQuery?.removeEventListener('change', handleMotionPreference)
})
</script>

<style scoped>
.thinking-orb {
  display: block;
  width: 100%;
  height: 100%;
}
</style>
