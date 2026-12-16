# Design System: AI 测试与评估平台 (Linen Liquid Glass · Taste Standard)

> **定稿组合**：`P3（素纸暖岩） + G1（液态镜面玻璃） + C1（液态胶囊柔圆） + K1（液态折射玻璃卡） + L1（液态悬浮独立行） + T1（液态清朗无竖线表） + S1（一体化无缝液态壳） + H2（56px 功能型顶栏 + 页内零重复 H1） + I3（双色微填 SVG 图标） + M1（GSAP ScrollTrigger 克制微联动）`  
> **字阶与字体**：`F1`（离线无闪烁系统高清栈 + 16px 正文可读红线，全部使用 `rem`）

---

## 1. Visual Theme & Atmosphere

A quiet, warm-editorial workspace combining **Linen Stone** paper surfaces with **Liquid Specular Glass** chrome. Designed for sustained reading of requirements, test cases, and agent conversations without eye fatigue or neon visual noise.

- **Creativity**: `4 / 10` — Architectural restraint; hierarchy through surface layering, hairline specular rims, and generous spacing.
- **Density**: `6 / 10` — Balanced workbench density; all codes, timestamps, counts, and table metrics use `tabular-nums` monospace.
- **Variance**: `4 / 10` — CSS Grid-first with asymmetric primary/secondary splits (`1.55fr : 1fr`) instead of generic equal 3-column boxes.
- **Motion Intent**: `4 / 10` — GSAP + `ScrollTrigger` workhorse scrub (`M1`) bound to `.content` scroller, strictly GPU `transform`/`opacity`, disabled cleanly under `prefers-reduced-motion: reduce`.

---

## 2. Color Palette & Roles (`P3` · Linen Stone · WCAG AA Calibrated)

Primary actions use **Warm Espresso Charcoal** (`#25221E`) in Light and **Warm Chalk** (`#F1EEE8`) in Dark — keeping primary UI calm and desaturated. Chromatic accent (**Muted Celadon Stone**, saturation ~15%) is reserved for focus rings, active navigation indicators, subtle `7–8%` washes, and link highlights.

### Light Theme (`:root`)
- **Warm Linen Canvas** (`#F6F4F0`) — Page canvas (`--bg-canvas`) with ultra-soft organic optical light spots (6–9% opacity, zero neon).
- **Warm Paper Surface** (`#FCFBF8`) — High-legibility card/table backing (`--bg-main`, `--bg-card`, `--bg-surface`).
- **Liquid Glass Fill** (`rgba(252, 251, 248, 0.76)`) — Translucent glass chrome (`--glass-bg`), strong table/form glass (`rgba(252, 251, 248, 0.90)`).
- **Elevated Sand** (`#EDE9E1`) — Subtle secondary fills, segmented tracks, sticky headers (`--bg-elevated`, `--bg-tertiary`).
- **Espresso Charcoal Ink** (`#1F1D1A`) — Primary text (`--text-primary`, never pure `#000000`).
- **Warm Stone Secondary** (`#5C574F`) — Descriptions, subtitles, labels (`--text-secondary`).
- **Muted Pebble Tertiary** (`#6E685F`) — Timestamps, metadata (`--text-tertiary`, calibrated ≥4.5:1 on `#EDE9E1`).
- **Hairline Border** (`rgba(31, 29, 26, 0.09)`) / Strong (`rgba(31, 29, 26, 0.16)`) — Structural dividers (`--border-subtle`).
- **Signature Primary Fill** (`#25221E` / `#FCFBF8` text) — Primary CTAs (`--accent-solid`, `--btn-primary-bg`).
- **Whisper Celadon Accent** (`#485E56`) — Single low-saturation accent (`--accent-ai`, `--primary`), soft wash `rgba(72, 94, 86, 0.08)` (`--primary-weak`).
- **Semantic Status (Muted, ≥4.5:1 AA)**:
  - Success `#2A634C` / wash `rgba(42, 99, 76, 0.10)`
  - Warning `#925318` / wash `rgba(146, 83, 24, 0.10)`
  - Error `#A63333` / wash `rgba(166, 51, 51, 0.10)`
  - Info `#3B5F7A` / wash `rgba(59, 95, 122, 0.10)`

### Dark Theme (`[data-theme='dark']`)
- **Warm Obsidian Canvas** (`#131210`) — Primary dark background (`--bg-canvas`).
- **Smoked Stone Surface** (`#1B1917`) — Solid surfaces (`--bg-main`, `--bg-card`).
- **Dark Liquid Glass** (`rgba(29, 27, 24, 0.76)`) / Strong (`rgba(29, 27, 24, 0.90)`) — Dark frosted glass (`--glass-bg`).
- **Elevated Umber** (`#26231F`) — Raised surfaces & tracks (`--bg-elevated`).
- **Chalk Ink** (`#F3F1ED`) / Secondary (`#B5AFA6`) / Tertiary (`#9B948B`, ≥5.3:1 on `#26231F`).
- **Signature Primary Fill** (`#F1EEE8` / `#1B1917` text) — Inverted warm chalk primary button.
- **Whisper Celadon Dark Accent** (`#8EB3A5`) / soft wash `rgba(142, 179, 165, 0.13)`.
- **Semantic Status Dark**: Success `#74C2A2`, Warning `#E5B263`, Error `#F08A8A`, Info `#88B3D4`.

---

## 3. Liquid Specular Glass (`G1`)

- **Specular Rim Technique**: `.liquid-glass` uses `backdrop-filter: blur(20px) saturate(155%)` and a `::before` pseudo-element with `padding: 1.2px`, top-to-bottom light gradient rim, and cross-browser `mask-composite: exclude` (`-webkit-mask-composite: xor`).
- **Tiered Usage**:
  - **Chrome & Floating Layer** (Sidebar, Topbar, Modals, Drawers, Composer, KPI Cards, Floating Action Docks): Full `.liquid-glass` specular rim.
  - **Dense Reading Layer** (Case grid tables, long forms): `--glass-strong` (`0.90` alpha) for razor-sharp WCAG AA text contrast and 60fps scrolling.

---

## 4. Typography (`F1` · Offline-First + 16px Body Gate)

- **Body & Display**: `"Segoe UI Variable Text", "Segoe UI", "PingFang SC", "Microsoft YaHei UI", "Noto Sans CJK SC", system-ui, sans-serif` (zero external font blocking; `Inter` and generic serifs BANNED).
- **Monospace**: `"Cascadia Mono", "JetBrains Mono", "Sarasa Mono SC", ui-monospace, monospace` with `font-variant-numeric: tabular-nums`.
- **Scale (`rem` locked to `typography.spec.ts`)**:
  - `--font-size-xs`: `0.8125rem` (13px — timestamps, IDs, metadata)
  - `--font-size-sm`: `0.875rem` (14px — captions, hints, status pills)
  - `--font-size-md`: `0.9375rem` (15px — table headers, secondary controls)
  - `--font-size-base`: `1rem` (16px — body, inputs, tables, nav items)
  - `--font-size-chat`: `1.0625rem` (17px — Agent conversation prose)
  - `--font-size-lg`: `1.125rem` (18px — section headings)
  - `--font-size-xl`: `1.25rem` (20px — topbar & modal headings)
  - `--font-size-2xl`: `1.5rem` (24px — hero & metric emphasis)

---

## 5. Component Language (`C1` · `K1` · `L1` · `T1` · `I3`)

- **UI Controls (`C1` Liquid Pill)**: Pill buttons (`border-radius: 999px`), pill segmented controls (`999px`), soft-glass inputs (`border-radius: 12px`) with whisper celadon focus halo, tactile `scale(0.985)` press. Naive UI theme aligned cleanly to the same tokens.
- **Cards (`K1` Liquid Specular Cards)**: `16px` radius liquid-glass panels with optical rim; pointer-optional sheen; skeletal shimmer loaders instead of spinning circles.
- **Lists (`L1` Floating Glass Rows)**: Airy independent floating glass rows (`12px` radius, `6px–8px` gap), subtle hover highlight, whisper celadon active wash.
- **Tables (`T1` Clean Horizontal Glass Table)**: Liquid-glass shell, frosted sticky header, clean horizontal hairlines only (zero noisy vertical grid lines except sticky column boundary on wide workbenches).
- **Icons (`I3` Duotone Active SVG)**: Pure inline SVGs (`stroke-width: 1.65`, round caps/joins). Resting = crisp monochrome outline; Active = `18%` celadon accent fill layered beneath outline. Zero emojis anywhere.

---

## 6. Layout Shell & Responsive Architecture (`S1` · `H2`)

- **Seamless Shell (`S1`)**: Full-viewport `height: 100dvh`, flush liquid-glass sidebar (`260px` ↔ `72px`) with `1px` structural divider against main viewport. No floating outer card margins, no 9s body breathe filter, no decorative scanlines.
- **Two Content Container Modes**:
  - **Flush Workbenches** (`/agent`, `/cases`, `/datasets`, `/workspaces`): Edge-to-edge full-height split panes with zero double-framed boxes.
  - **Contained Pages** (Dashboards, Lists, Admin): Centered `max-width: 1280px` container (`--page-max-w`) inside `.content`.
- **56px Action Topbar (`H2`)**: Single canonical `<h1 class="topbar-title">` in the 56px liquid-glass topbar + `#app-topbar-actions` Teleport slot for page-level actions/filters; redundant in-page `<h1>` headers are eliminated inside `MainLayout` (while preserved when mounted standalone in isolated test fixtures).
- **Unified Breakpoints (3 Tiers Only)**:
  - `≤1200px`: Sidebar auto-folds to `72px` icon rail.
  - `≤960px`: Multi-column dashboards & split grids collapse to single column.
  - `≤768px`: Mobile drawer navigation, single-column forms, `min-height: 44px` touch targets, zero horizontal overflow.

---

## 7. Motion & Scroll Choreography (`M1` · GSAP ScrollTrigger)

- Engine: `gsap` + `ScrollTrigger` wrapped in `frontend/src/composables/useScrollTimeline.ts`.
- **Scroller**: Explicitly bound to `.content` (never `window`, because `body` is `overflow: hidden`).
- **Effects**:
  1. Topbar liquid-glass elevation & specular border intensification scrubbed across `0 → 64px` scroll.
  2. Staggered reveal (`y: 14 → 0`, `opacity: 0 → 1`, `220ms`, `once: true`) for KPI cards, panels, and floating list groups entering `.content`.
  3. Automatic `gsap.context()` cleanup on unmount and `gsap.matchMedia()` instant no-op under `prefers-reduced-motion: reduce`.

---

## 8. Banned Anti-Patterns

- Zero emojis in UI chrome, icons, or labels.
- Zero purple/blue AI neon glows or saturated gradient headlines.
- Zero pure `#000000` or hardcoded hex colors outside `tokens.css` / `naive-theme.ts`.
- Zero `Inter` or generic browser serif fonts.
- Zero `height: 100vh` (use `100dvh`), zero `overflow: hidden` on sticky ancestors, zero `23` fragmented breakpoints.
