import { nextTick, onBeforeUnmount, onMounted, watch, type Ref } from 'vue'

/** 压缩滚动事件到每帧一次。进度只反映主滚动区，不读取各工作台内部表格的位置。 */
export function useShellScrollChrome(
  scrollerRef: Ref<HTMLElement | null>,
  topbarRef: Ref<HTMLElement | null>,
  progressRef: Ref<HTMLElement | null>,
  routeKey: () => string,
) {
  let frame = 0
  let resize: ResizeObserver | undefined

  function update() {
    frame = 0
    const scroller = scrollerRef.value
    if (!scroller) return
    const top = scroller.scrollTop
    const distance = scroller.scrollHeight - scroller.clientHeight
    topbarRef.value?.classList.toggle('is-scrolled', top > 8)
    const progress = progressRef.value
    if (progress) {
      const ratio = distance > 24 ? Math.min(1, Math.max(0, top / distance)) : 0
      progress.style.transform = `scaleX(${ratio})`
    }
  }

  function schedule() {
    if (!frame) frame = requestAnimationFrame(update)
  }

  function observePage() {
    const scroller = scrollerRef.value
    if (!scroller) return
    resize?.disconnect()
    resize?.observe(scroller)
    if (scroller.firstElementChild) resize?.observe(scroller.firstElementChild)
    scroller.scrollTop = 0
    schedule()
  }

  onMounted(() => {
    scrollerRef.value?.addEventListener('scroll', schedule, { passive: true })
    if (typeof ResizeObserver !== 'undefined') resize = new ResizeObserver(schedule)
    observePage()
  })
  watch(routeKey, observePage, { flush: 'post' })
  onBeforeUnmount(() => {
    scrollerRef.value?.removeEventListener('scroll', schedule)
    resize?.disconnect()
    cancelAnimationFrame(frame)
  })
}

/** 只淡入首屏之外的面板，不设初始隐藏样式，也不移动表格或弹窗的定位基准。 */
export function useScrollReveal(rootRef: Ref<HTMLElement | null>, selector: string) {
  let observer: IntersectionObserver | undefined
  onMounted(async () => {
    await nextTick()
    const root = rootRef.value
    if (!root || typeof IntersectionObserver === 'undefined') return
    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)')
    if (reduced.matches) return
    const scroller = root.closest('.content')
    const bottom = scroller?.getBoundingClientRect().bottom ?? window.innerHeight
    observer = new IntersectionObserver(entries => {
      for (const entry of entries) {
        if (!entry.isIntersecting) continue
        observer?.unobserve(entry.target)
        if (!reduced.matches) {
          entry.target.animate?.(
            [
              { opacity: 0.84, filter: 'blur(7px) saturate(0.92)' },
              { opacity: 1, filter: 'blur(0px) saturate(1)' },
            ],
            {
              duration: 420,
              easing: 'cubic-bezier(0.22, 1, 0.36, 1)',
            },
          )
        }
      }
    }, { root: scroller })
    for (const panel of root.querySelectorAll(selector)) {
      if (panel.getBoundingClientRect().top > bottom) observer.observe(panel)
    }
  })
  onBeforeUnmount(() => observer?.disconnect())
}
