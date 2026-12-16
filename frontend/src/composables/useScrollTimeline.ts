import { nextTick, onBeforeUnmount, onMounted, watch, type Ref } from 'vue'
import gsap from 'gsap'
import { ScrollTrigger } from 'gsap/ScrollTrigger'

gsap.registerPlugin(ScrollTrigger)

/**
 * M1 壳层滚动时间轴：将 MainLayout 的 `.content` 滚动容器与顶栏液态玻璃显影及阅读进度细线挂钩。
 * 严格遵守 prefers-reduced-motion，并在组件卸载或路由切换时安全清理。
 */
export function useShellScrollChrome(
  scrollerRef: Ref<HTMLElement | null>,
  topbarRef: Ref<HTMLElement | null>,
  progressRef: Ref<HTMLElement | null>,
  routeKey: () => string,
) {
  let ctx: gsap.Context | null = null
  let mm: gsap.MatchMedia | null = null

  function bind() {
    cleanup()
    const scroller = scrollerRef.value
    const topbar = topbarRef.value
    const progress = progressRef.value
    if (!scroller || !topbar) return

    topbar.classList.remove('is-scrolled')
    if (progress) progress.style.transform = 'scaleX(0)'

    mm = gsap.matchMedia()
    mm.add('(prefers-reduced-motion: no-preference)', () => {
      ctx = gsap.context(() => {
        ScrollTrigger.create({
          scroller,
          start: 0,
          end: 'max',
          onUpdate(self) {
            const top = scroller.scrollTop
            topbar.classList.toggle('is-scrolled', top > 8)
            const scrollable = scroller.scrollHeight > scroller.clientHeight + 24
            if (progress) {
              const p = scrollable ? Math.max(0, Math.min(1, self.progress)) : 0
              progress.style.transform = `scaleX(${p})`
            }
          },
        })
      }, scroller)
    })

    // 减少动态效果时仅做轻量静态阈值切换，不做连续插值
    mm.add('(prefers-reduced-motion: reduce)', () => {
      const onScroll = () => {
        topbar.classList.toggle('is-scrolled', scroller.scrollTop > 8)
      }
      scroller.addEventListener('scroll', onScroll, { passive: true })
      return () => scroller.removeEventListener('scroll', onScroll)
    })
  }

  function cleanup() {
    ctx?.revert()
    ctx = null
    mm?.revert()
    mm = null
  }

  onMounted(() => {
    void nextTick(bind)
  })

  watch(routeKey, () => {
    void nextTick(() => {
      if (scrollerRef.value) scrollerRef.value.scrollTop = 0
      bind()
      ScrollTrigger.refresh()
    })
  })

  onBeforeUnmount(cleanup)
}

export interface ScrollRevealOptions {
  /** 需要挂钩滚动浮现的元素选择器 */
  selector?: string
  /** 错峰延迟（秒） */
  stagger?: number
}

/**
 * M1 内容区块滚动入场：绑定所在 `.content` 内滚容器，为视口下方的卡片/面板提供轻盈物理浮现，
 * 视口内首屏元素保持立即可见（不制造 opacity:0 空白闪烁，兼容对比度与截图门禁）。
 */
export function useScrollReveal(
  rootRef: Ref<HTMLElement | null>,
  optionsOrSelector: string | ScrollRevealOptions = {},
) {
  const options: ScrollRevealOptions =
    typeof optionsOrSelector === 'string' ? { selector: optionsOrSelector } : optionsOrSelector
  let ctx: gsap.Context | null = null
  let mm: gsap.MatchMedia | null = null

  function setup() {
    cleanup()
    const root = rootRef.value
    if (!root) return
    const scroller = (root.closest('.content') as HTMLElement | null) || undefined
    const selector = options.selector || '[data-scroll-reveal], .panel, .kpi, .metric-card, .mc-stat, .ao-card, .summary-card'

    mm = gsap.matchMedia()
    mm.add('(prefers-reduced-motion: no-preference)', () => {
      ctx = gsap.context(() => {
        const targets = Array.from(root.querySelectorAll<HTMLElement>(selector))
        if (!targets.length) return

        const scrollerRect = scroller?.getBoundingClientRect()
        const viewBottom = scrollerRect ? scrollerRect.bottom : window.innerHeight
        const aboveFold: HTMLElement[] = []
        const belowFold: HTMLElement[] = []

        for (const el of targets) {
          const rect = el.getBoundingClientRect()
          if (rect.top < viewBottom + 40) aboveFold.push(el)
          else belowFold.push(el)
        }

        if (aboveFold.length) {
          gsap.fromTo(
            aboveFold,
            { y: 10, opacity: 0.88 },
            {
              y: 0,
              opacity: 1,
              duration: 0.24,
              stagger: options.stagger ?? 0.03,
              ease: 'power2.out',
              clearProps: 'transform,opacity',
            },
          )
        }

        for (const el of belowFold) {
          gsap.fromTo(
            el,
            { y: 16, opacity: 0.72 },
            {
              y: 0,
              opacity: 1,
              duration: 0.34,
              ease: 'power2.out',
              clearProps: 'transform,opacity',
              scrollTrigger: {
                trigger: el,
                scroller,
                start: 'top 94%',
                once: true,
              },
            },
          )
        }
      }, root)
    })
  }

  function cleanup() {
    ctx?.revert()
    ctx = null
    mm?.revert()
    mm = null
  }

  onMounted(() => {
    void nextTick(setup)
  })

  onBeforeUnmount(cleanup)

  return {
    refresh: () => {
      void nextTick(() => {
        setup()
        ScrollTrigger.refresh()
      })
    },
  }
}
