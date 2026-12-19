import { onBeforeUnmount, onMounted } from 'vue'

/**
 * 全局委托液态玻璃指针光斑。
 * 只在带 .glass-specular 的容器上更新 --gx/--gy，通过一帧合并避免滚动与移动端抖动。
 */
export function useGlassSpecular() {
  let active: HTMLElement | null = null
  let frame = 0
  let pending: { el: HTMLElement; x: number; y: number } | null = null

  const prefersReducedMotion = () =>
    window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false

  function flush() {
    frame = 0
    if (!pending) return
    pending.el.style.setProperty('--gx', `${pending.x}px`)
    pending.el.style.setProperty('--gy', `${pending.y}px`)
    active = pending.el
    pending = null
  }

  function reset() {
    pending = null
    if (active) {
      active.style.removeProperty('--gx')
      active.style.removeProperty('--gy')
      active = null
    }
  }

  /** 只在真实指针进入玻璃表面时计算局部坐标，触屏与减少动态效果模式直接停用。 */
  function handlePointerMove(event: PointerEvent) {
    if (event.pointerType === 'touch' || prefersReducedMotion()) return
    const target = event.target
    if (!(target instanceof Element)) {
      reset()
      return
    }
    const surface = target.closest<HTMLElement>('.glass-specular')
    if (!surface) {
      reset()
      return
    }
    const rect = surface.getBoundingClientRect()
    pending = {
      el: surface,
      x: Math.round(event.clientX - rect.left),
      y: Math.round(event.clientY - rect.top),
    }
    if (!frame) frame = requestAnimationFrame(flush)
  }

  onMounted(() => {
    window.addEventListener('pointermove', handlePointerMove, { passive: true })
    document.documentElement.addEventListener('pointerleave', reset)
  })

  onBeforeUnmount(() => {
    window.removeEventListener('pointermove', handlePointerMove)
    document.documentElement.removeEventListener('pointerleave', reset)
    if (frame) cancelAnimationFrame(frame)
    reset()
  })
}
