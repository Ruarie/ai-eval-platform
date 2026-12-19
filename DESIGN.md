# AI 测试与评估平台前端设计

V1.49 · 审查日期 2026-12-19 · 按 Web Craft Pro V3.3 体检脚本与明暗截图复核收口：界面图标统一为线性 SVG、领域色块改读语义令牌、图表配色随主题、生成图片预览锁宽高比；对应[设计规范 V1.42](docs/AI测试与评估平台-设计规范.md)基础材质与 PRD V1.106。

平台的主要工作是读需求、生成和评审用例。界面以“光学测试台”为统一视觉语言：用反泛白液态玻璃组织层级，把强材质集中在登录、空态与概览等入口，密集工作台继续优先保证扫描、编辑和键盘操作效率。历史报告和旧评测继续按现有权限只读展示。

## 1. 主题与光学层

`frontend/src/styles/tokens.css` 定义明暗主题。Naive UI 的颜色在 `frontend/src/naive-theme.ts` 中成对维护，中文语言和日期配置由 `App.vue` 提供。页面使用语义令牌，在主题切换时同步刷新图表、图示和浮层。

| 用途 | 令牌 | 浅色 | 深色 |
| --- | --- | --- | --- |
| 光学底板 | `--bg-canvas` | `#DCE3EC` | `#050608` |
| 工作区玻璃 | `--bg-main` | `rgba(248,250,253,.88)` | `rgba(9,10,14,.91)` |
| 卡片、表格 | `--bg-surface` | `rgba(253,254,255,.91)` | `rgba(15,17,22,.93)` |
| 表头、次级分区 | `--bg-elevated` | `rgba(226,237,244,.78)` | `rgba(24,27,34,.86)` |
| 正文 | `--text-primary` | `#11181C` | `#F5F6F8` |
| 说明 | `--text-secondary` | `#3F4F58` | `#A1A6B2` |
| 时间与辅助文字 | `--text-tertiary` | `#4E606B` | `#7C8491` |
| 文本链接与焦点 | `--accent-ai` | `#0D6B46` | `#E2D4B7` |
| 主按钮底色 | `--btn-primary-bg` | `#0D6B46` | `#E2D4B7` |
| 主按钮文字 | `--btn-primary-fg` | `#FFFFFF` | `#090A0D` |
| 登录主按钮 | `--ink-btn` | `#11181C` | `#F5F6F8` |

- 浅色使用 `#DCE3EC` 冷银底与暖琥珀、翡翠薄荷、柔瑰粉、晴空蓝四色弥散光场；玻璃面板保持 80% 静谧，单页只给一个核心信号卡使用翡翠/琥珀/玫瑰宝石色场。
- 深色使用 `#050608` 深钛黑、低透明灰白/香槟/冰蓝折射场与 `#E2D4B7` 香槟钛金强调色，零紫粉霓虹、零白底弹窗、零硬编码白色 SVG 底块。
- 背景只写在 `html`，`body` 保持透明并建立 `z-index: 0` 上下文；`App.vue` 挂载唯一 `.ambient-mesh`，固定在 `z-index: -1`。不得用不透明 `body` 背景盖住光学层。
- 全局使用 `overflow-x: clip`，禁止用 `overflow-x: hidden` 杀死 `position: sticky`。弹窗和抽屉统一使用 `--surface-modal`、`--glass-strong` 与明暗成对文字。
- 界面图标只用线性 SVG（`components/common/GlyphIcon.vue`、`components/agent/loop/ToolIcon.vue`），不用 Emoji 或字符图标；图标颜色跟随 `currentColor`。领域、风险与状态色块一律读 `--t-*` / `--c-*` 语义令牌，不在组件里写死色值。

普通文字与实际合成背景的对比度至少 4.5∶1。状态使用文字和颜色共同表达。浅底徽章继续配对 `--t-*` 与 `--c-*`；宝石色场内的亮色文字在浅色主题保持至少 4.5∶1，在深色主题退回正文令牌并保留顶部 1px 香槟微光。

## 2. 页面结构与材质

| 视口 | 导航方式 | 内容区 |
| --- | --- | --- |
| 大于 1200px | 240px 列宽内嵌 8px 悬浮导航面板（有效 224px），折叠后 88px（有效 72px），记住桌面选择 | 顶栏 56px，主工作区四周内缩 8px，并保持 22px 圆角与侧栏间 8px 呼吸缝 |
| 769–1200px | 88px 列宽内嵌悬浮图标栏（有效 72px），展开时临时覆盖 | 保留工作台宽度，主面板继续内缩 8px，并保持 22px 圆角 |
| 不超过 768px | 顶栏菜单打开四周内缩 8px 的圆角导航抽屉 | 搜索、通知、主题切换留在顶栏，账号与改密入口在抽屉内；主面板四周内缩 8px |

- 壳层保持“透明应用底 + 双液态玻璃面板”。侧栏与主工作区各自内缩 8px，统一使用 22px 圆角、玻璃描边与外投影，中间留 8px 呼吸缝；两侧共享同一顶边与底边对齐轴，内部卡片继续承担层次。
- 导航按工作台、资产与历史、个人域、团队管理、管理分组。选中项同时使用三色光束强调条、半透明浅底和加粗文字。管理员入口由原有权限控制。
- 折叠状态保留按钮的可访问名称和退出入口。关闭抽屉或按 Esc 后，焦点回到打开菜单的控件。关闭的抽屉不参与键盘导航。
- 页标题在顶栏出现一次。智能体、用例、历史数据集和我的工作区充分利用主区高度。宽表在表格容器内横滚，窄屏由工作台纵向滚动，保留可拖动滚动条。
- 信息型概览采用非对称 Bento。平台概览桌面 12 列排为 `5/4/3 + 5/7`；团队概览为 `5/4/3 + 12`。禁止 `repeat(3, 1fr)` 等宽白卡模板。窄屏逐级回退为 6 列、2 列和单列，任何层级不允许整页横向溢出。
- 圆角层级统一为：玻璃页面 24/22px、步骤条与分区 20–22px、卡片 16px、输入与普通控件 12px、主操作/页签/筛选项胶囊化。受控试点页头、步骤条、分区标题、页签条、表单、预览区与操作按钮共享同一条 28px 内容轴；三列样例卡等宽、等高、等间距，选中态只改变底色、描边和阴影，不位移、不缩放。
- 桌面侧栏为内缩 8px 的悬浮玻璃导轨，主工作区为同轴向内缩的圆角玻璃面板；展开与折叠列宽吸收外间距，内部导航不重排，折叠、中屏抽屉与手机端保持同一圆角语言。

## 3. 核心页面

**登录**　桌面采用 `42/58` 编辑感双栏：左侧为四色光学舞台、玻璃流程胶囊和“需求 → 用例 → 审核”真实业务插图，主标 `clamp(32px, 3.5vw, 48px)`、字重 300、核心词加粗；右侧为高对比玻璃表单。卡片支持指针镜面光斑但不移动文字。手机隐藏左侧舞台，优先展示品牌与账号表单。健康探测分别显示检测中、正常和异常，短窗口可滚到提交按钮。

**智能体**　会话标题独占一行，日期、团队可见范围和工作区标签在下一行。输入框与消息列共宽，默认最大 900px，两侧手柄可调宽。空态只使用一个 `ThinkingOrb` Canvas 2D 伪 3D 粒子球作为活体主角，中心保留品牌标记；它离屏停帧、随主题取色、减少动态效果时只画静态帧。三个示例按生成用例、查看工作区和查找资料排列，首项略宽以体现主任务。点击只填充草稿，保留已有输入并避免重复追加。输入框使用 22px 玻璃壳；运行中保留三色边框光束，停止后移除。提交结果待同步时不可改写。

**用例与历史数据集**　标题、状态和保存操作成组。目录树侧栏改用半透明玻璃并与右侧工作区连通，表格保持稳定高对比。新增、评审、筛选按剩余宽度排列；查找框聚焦后保持宽度。目录只有一页时省去无效翻页按钮。表头勾选框区分未选、部分选中与全选，勾选范围为当前页。确认入库、到期、只读、未保存及评审规则沿用现有契约。手机上分页与批量操作可换行，键盘提示不挤占表格。

**生成向导与全局搜索**　用例推导和数据合成抽屉随视口变化，宽度不超过 640px。显示当前步骤和选中模式，内容在抽屉内部滚动。手机可通过关闭按钮退出全局搜索，键盘可用 Esc 返回。

**团队与平台概览**　首张核心指标卡使用整页唯一翡翠宝石色场，其余卡保持玻璃材质。概览区区分汇总数字、任务状态和最近操作；状态条按实际数值绘制，零值宽度为零。角色分布、待确认草稿与审计明细沿用真实数据口径，长表在容器内部横向滚动。

**受控试点与页签**　受控试点的页头、五步进度与各业务区各自成为玻璃层。来源页签、候选筛选、改版来源、管理端五个 Tab、知识库右侧三个 Tab、智能体对话/轨迹、轨迹详情页签与生成记录双列表统一使用 `tab-swap` 转场：旧内容向左淡出，新内容从右侧滑入并轻微缩放，列表筛选逐项错峰。左侧导航切页使用 `optical-page-enter` 以淡入和轻微景深缩放更新右侧页面，避免整页位移造成边缘溢出。

## 4. 字体、图标与动效

- 字体优先使用本地或系统已有的开源思源字族：`"Noto Sans SC", "Source Han Sans SC", "Noto Sans CJK SC", sans-serif`；等宽数据使用 Sarasa/思源等宽回退。禁止外链阻塞字体和闭源字体显式回退。保留 `rem` 字阶：正文、表格和输入框 16px，对话 17px，表头 15px，辅助说明 14px，时间与版本 13px。
- 控件圆角维持 8–12px；工作台与卡片面板 16–22px；双玻璃外壳 22px；登录玻璃舞台 28px；徽章和筛选项使用胶囊。复用 `components/common/BrandMark.vue`、`GridCheckbox.vue` 与 `ThinkingOrb.vue`。线性 SVG 使用 `currentColor` 或语义令牌。
- 动效遵循“一屏一主角”：登录页是光学景深与镜头合焦插图，智能体空态是 `ThinkingOrb`，概览页是唯一宝石色场，不再额外叠加第二个强动效。指针镜面光斑只更新局部 `--gx/--gy` 并在一帧内合并；离开玻璃表面立即清除。
- V1.43 将玻璃折射提升至 30–38px、饱和度约 190%，登录舞台启用两束反向旋转折射光与边缘轨道光；玻璃面板高光呼吸，核心宝石卡增加缓慢漂移的内部光斑与绕边轨道光。导航选中条、顶部进度光束、流程节点脉冲、流程线流光、插画悬浮与 CTA 扫光按页面主角分层出现；智能体保留 `ThinkingOrb` 并增加外圈轨道、品牌芯悬浮和提示卡错峰入场；输入框保留运行中三色光束并提高转速与亮度。大面积背景与工作台壳层不做持续重绘，优先使用 `transform` 与 `opacity`。
- V1.48 按 Web Craft Pro V3.3 复核 80/20 材质、零 CLS、柔焦揭示与暗色零白底穿帮：双玻璃壳层叠加 132° 镜面薄膜，侧栏接入全局指针光斑；页签切换增加虚焦退场/合焦入场，首屏外滚动揭示改为 420ms 柔焦渐显，登录主卡采用镜头合焦揭幕。专家协作、任务规划、任务运行与媒体预览改用语义玻璃表面，缩略图以 `aspect-ratio` 锁定宽高；闭源等宽字体回退与 `overflow-x:hidden` 清零。
- V1.49 按同一规范做交付前体检：MCP 契约弹窗与清单的 Emoji 图标和硬编码彩虹色（含紫粉）换成线性 SVG 与语义令牌，深色下不再丢失色底；雷达图系列色与等宽字体改读令牌，随主题切换；生成图片预览锁 16/10 并做柔焦合焦；报告页评分维度不再锁死等宽三列；`ThinkingOrb` 粒子按画布尺寸缩放并提高不透明度下限，浅色下可辨认。
- 系统启用 `prefers-reduced-motion: reduce` 时关闭入场、粒子循环、光斑、光束旋转和过渡。Canvas 离屏或页面不可见时停止 `requestAnimationFrame`，卸载时清理观察器和监听器。

## 5. 回归检查

切换主题、折叠导航并跨断点调整窗口。使用长标题、真实分页结构和可编辑草稿检查会话、目录、工具栏、全选框、批量操作与页面底部。在手机和短窗口验证抽屉焦点、横向滚动、提交按钮及错误信息。用本地夹具验证界面时明确记录样例数据来源。

视觉改动后同时保留三类证据：设计契约测试验证四色弥散、42/58 登录比例、深钛黑令牌、非对称 Bento 与 Canvas 非空像素；字号与对比度回归验证 16/17px 和明暗 AA；视觉基线导出关键页面明暗桌面/手机截图。不得把本地截图或夹具通过表述为生产部署或真实模型验收。

## 修改代码文件与作用清单

- `frontend/src/styles/{tokens,liquid-glass,base,motion,optical-effects,tab-motion}.css`：光学测试台令牌、环境层、玻璃/光斑/宝石色场、面板与壳层材质，V1.43 的光学增强，以及 V1.48 的全局柔焦页签进退场。
- `frontend/src/{App.vue,naive-theme.ts}`、`frontend/src/composables/useGlassSpecular.ts`：全局光学层、Naive 明暗主题与指针镜面光斑。
- `frontend/src/layouts/MainLayout.vue`：透明应用底、带 132° 镜面薄膜的双液态玻璃面板、侧栏指针光斑、三色光束进度和导航选中态，以及背景光晕、导航光束、顶部光带和图标悬停反馈。
- `frontend/src/views/Login.vue`：42/58 光学双栏、镜头合焦揭幕、玻璃流程胶囊、合焦插图与墨色主按钮，以及舞台边缘轨道光、流程脉冲与插画悬浮。
- `frontend/src/composables/useScrollTimeline.ts`：压缩滚动进度、顶部吸顶状态与 420ms 柔焦滚动揭示；保持初始可见，不移动弹窗定位基准。
- `frontend/src/components/common/ThinkingOrb.vue`、`frontend/src/components/agent/loop/{AgentWorkspace,AgentComposer,CollaborationPanel,TaskRunCard,TaskStateDrawer,MediaResultPreview}.vue`：智能体空态活体、玻璃输入区和语义玻璃任务/协作/媒体卡片；保留运行光束、离屏休眠、缩略图宽高锁定与暗色对比度。
- `frontend/src/views/{AdminOverview,OwnerOverview}.vue`：非对称 Bento、唯一宝石色场核心指标和玻璃面板，以及标记呼吸、数据条揭示和核心卡辉光。
- `frontend/src/styles/views/pilot.css`、`frontend/src/components/pilot/{PilotSourcePicker,PilotCandidateReview,PilotChangeImpact}.vue`、`frontend/src/views/{AdminProfiles,Kb}.vue`、`frontend/src/components/{agent/loop/AgentWorkspace,agent/loop/TraceWorkspace,drawers/GenerationRecordsDrawer}.vue`：受控试点玻璃工作台、页签内容进退场、候选逐项错峰与管理端/知识库/智能体/生成记录的统一切换动效。
- `frontend/src/views/Datasets.vue`、`frontend/src/components/datasets/DatasetTreeSidebar.vue`、`frontend/src/styles/views/{cases,case-folder-tree}.css`：用例与数据集目录树和工作台玻璃统一。
- `frontend/src/components/modals/AgentPromptModal.vue`：弹窗打开时同步发出对应协议档提示词读取，消除标题已出现而请求未发出的时序缝。
- `frontend/src/components/common/GlyphIcon.vue`：线性语义图标原语（24×24、`currentColor`），供 MCP 弹窗、调度星图、工作区、视频与搜索清除按钮使用。
- `frontend/src/components/modals/McpToolModal.vue`、`frontend/src/components/admin/McpToolsPanel.vue`：Emoji 图标与硬编码领域色改为线性 SVG 和 `--t-*`/`--c-*` 令牌。
- `frontend/src/components/charts/RadarMetricsChart.vue`、`frontend/src/views/Report.vue`、`frontend/src/components/agent/MediaPreview.vue`：图表系列色与等宽字体读令牌、评分维度自适应列数、图片预览锁宽高比并柔焦合焦。
- `frontend/src/components/dispatch/{DispatchStarMap,DispatchOverlays}.vue`、`frontend/src/views/{Dispatch,Agent,Cases,Datasets,UserWorkspaces}.vue`、`frontend/src/components/{cases/CaseFolderTree,datasets/DatasetTreeSidebar,workspace/WorkspaceVideoViewer}.vue`：星图内核、技能节点、报告入口、二进制文件、视频错误与搜索清除的字符图标统一为 `GlyphIcon`。
- `frontend/src/styles/components/grid-footer.css`：用例与数据集共用的批量操作条在窄屏也参与布局，不再悬浮压住最后一行；工作台内部滚动保证滚到表格时页脚可见。
- `frontend/tests/e2e/{designSystem,adminProfilesSkills,casesAudit,reportIntegration,pilot,layoutResponsiveFixes,agentLoop}.spec.ts`：锁定光学层、42/58 比例、深钛黑令牌、Bento 比例、手机溢出与 `ThinkingOrb` 像素，并覆盖侧栏指针光斑、柔焦页签转场、深色任务组件无白底、双面板圆角悬浮与抽屉圆角。

主题、导航、工作台、共用控件与浏览器回归的逐项清单见[设计规范 V1.42 末节](docs/AI测试与评估平台-设计规范.md#v142-光学测试台视觉体系2026-12-19)。
