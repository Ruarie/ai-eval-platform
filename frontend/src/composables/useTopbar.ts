import { inject, onBeforeUnmount, provide, ref, watch, type InjectionKey, type Ref } from 'vue'

export interface TopbarContext {
  inAppShell: boolean
  titleOverride: Ref<string | null>
  actionsTarget: Ref<HTMLElement | null>
  setTitleOverride: (title: string | null) => void
}

const TOPBAR_KEY: InjectionKey<TopbarContext> = Symbol('ai-eval-topbar')

/** 由 MainLayout 调用：向子视图提供壳层上下文、H2 顶栏标题接管与安全 Teleport DOM 引用。 */
export function provideTopbarContext(actionsTarget: Ref<HTMLElement | null>): TopbarContext {
  const titleOverride = ref<string | null>(null)
  const ctx: TopbarContext = {
    inAppShell: true,
    titleOverride,
    actionsTarget,
    setTitleOverride(title: string | null) {
      titleOverride.value = title
    },
  }
  provide(TOPBAR_KEY, ctx)
  return ctx
}

/**
 * 视图页调用：在 MainLayout 内自动将页面主标题注入 56px 功能顶栏（消除页内重复 H1），
 * 在独立测试夹具（无 MainLayout）中自动回退保留页内 H1。
 */
export function useTopbar(title?: string | (() => string | null)) {
  const ctx = inject(TOPBAR_KEY, null)
  const inAppShell = Boolean(ctx?.inAppShell)
  const fallbackTarget = ref<HTMLElement | null>(null)

  if (ctx && title !== undefined) {
    if (typeof title === 'function') {
      watch(
        title,
        (next) => {
          ctx.setTitleOverride(next || null)
        },
        { immediate: true },
      )
    } else {
      ctx.setTitleOverride(title)
    }
    onBeforeUnmount(() => {
      ctx.setTitleOverride(null)
    })
  }

  return {
    inAppShell,
    topbarTarget: ctx?.actionsTarget ?? fallbackTarget,
    setTopbarTitle: (next: string | null) => ctx?.setTitleOverride(next),
  }
}
