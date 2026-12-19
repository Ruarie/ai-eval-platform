# 智能体普通对话回归验证

| 项目 | 说明 |
| --- | --- |
| 版本和审查日期 | V1.0 · 2026-12-18 |
| 依据 | 「智能体工单试跑」需求 V0.2 §7.1、§7.2、§10.1 的阶段 0–3，现行 [PRD §4.1.1、AC-11](./AI测试与评估平台-PRD.md) |
| 开发基线 | `origin/main` 的 `c63ffa42`，独立分支 `fix/agent-draft-recovery`。V0.2 最初审查的是 `7e2a0afc`，改前结果以这次重新复现为准 |
| 验证范围 | Windows，Edge 与 Playwright Chromium 145.0.7632.6 无头浏览器，HTTP/WS 使用本地合成夹具。另用临时 PostgreSQL 16.2、真实解析器和会话服务、模拟模型验证落库和重投 |
| 证据边界 | 普通对话 H01–H06。试用观察仅纸面，未做真人试用。未开发试跑入口、预览、模板、示例、埋点、Skill 或 MCP。未访问生产、调用真实模型或发布 |

## 1. 先复现再修复

第一轮在未改业务代码时运行。草稿与传输单测 35 项中 4 项失败，31 项既有用例通过。浏览器首轮 13 项中 12 项失败，未编辑时报告预填的正向对照通过。其中一项首次因工作区地址含分页参数而超时，改为匹配路径和方法后再次运行，确认用户输入实际被报告预填覆盖。其后每个补测缺口都先记录失败，再修改对应逻辑。

补测 H04 时，在建会期间先刷新出「所选专家已下架」，再让新会话的能力目录迟到。修复前仍发出 1 条，修复后发出 0 条，明确重选后发出 1 条。反向对照中，B 的专家目录与 A 不同时，B 的目录始终没有阻断 A 的合法首发。

补测 H06 时将真实前端传输类和草稿 Store 接在同一个可控 socket 上。四个场景改前失败三个，分别为连接已关闭但通知还未到、底层拦下超限帧、交互未写出却持续锁定。写入时发生异常后再次重试未写出的对照保持通过。修复后四项均通过。

| 顺序与编号 | 改前可复现现象 | 修复后的核对结果 | V0.2 对应场景 |
| --- | --- | --- | --- |
| 1 · H01 快捷卡 | 主干已支持纯文字追加，但仅含空白时仍被覆盖，带附件时会混入提示文字 | 三张卡均保护纯空白、上传中、上传失败和上传完成的附件。非空纯文字沿用已有的另起一行追加、同句去重。空稿可填入。点击卡片本身不建会、不发送 | T05、T07、T21 |
| 1 · H02 新建 | 误点直接清稿。放弃多文件草稿后，首个上传返回仍会启动下一个上传 | 空稿聚焦，有原稿默认保留，Esc 不清空。明确清空后释放本地文件引用，迟到结果不复活，不再启动后续文件。已发出的上传请求可以结束，不承诺撤回已上传文件 | T23 |
| 1 · H03 预填 | 慢列表会覆盖已输入或主动清空的正文，旧工作区结果可绑定新稿 | 仅初始化时未动过的原空稿可自动写入。保留有效搜索深链和报告预填，延迟目录不覆盖已建会话。新工作区创建成功也须复核原稿与选择后才绑定 | T02、T08 的公共部分 |
| 2 · H04 专家 | 新会话首条实际命令丢失专家，选择器正确也会回落通用助手 | 新旧会话按点击时的专家、模型和思考档位发送。已知专家失效时要求重选。延迟刷新或用户改变下一轮选择不改写原请求 | T16、T21、T24 |
| 2 · H05 归属 | 建会回包抢走 B 的焦点，错误写到 B。退出后回包还会订阅和发送 | 迁移前核对身份、原对象、目标槽位。A 正常回包提交 1 次，B 提交 0 次。重复新建只提示等待，仍能查看已有会话。建会失败保留原稿。撤权、退出、错误归属不发出正文 | T09、T16、T25 的公共部分 |
| 3 · H06 超限和回执 | 超限帧能写入，缺请求 ID 的拒绝会让提交一直忙碌，无草稿时甚至抛异常。早期无消息 ID 回显还会误清交互 | 写入前按真实 JSON 校验。编辑后可发，未知结果只核对或显式重发原请求。重投不能改正文或跨会话，确认卡不能换决定，迟到回执不清后来重写的同文及重新选择的同 ID 附件 | T10 的普通消息边界、T16、T26、T27 |

H01 的非空纯文字行为沿用开发基线和[既有布局测试](../frontend/tests/e2e/layoutResponsiveFixes.spec.ts)。「已有纯文字时所有卡片都停止追加」属于原提案中与新版主干不同的交互，本次按第 7 章保护原文并兼容已有追加行为。上述场景只覆盖普通对话路径，未对试跑新交互作通过判断。

## 2. 状态与边界

| 已知情况 | 原稿与按钮 | 网络与结算 |
| --- | --- | --- |
| 正文超 60,000 码点、附件超过 32 个，或省去会话 ID 后完整帧仍超 65,536 字节 | 保留原稿，提示拆分或移除附件，不展示超限重试 | 新对话不取票、不建会、不发消息。普通对话不套用工单预览的字数限制 |
| 只有加上真实会话 ID 后才超限 | 保留已建会话和原稿，用户改短后主动发送 | 超限帧 0 次，改短后 1 次，不另建会话 |
| 首次订阅等待超时，或首次写入前发现连接已关闭 | 消息保留可编辑原稿，可主动改发或重试原命令。交互仅恢复原按钮 | 首次订阅最多等 15 秒。迟到订阅不补发。重试未写出不能推翻首次结果未知的状态 |
| 已写入后断线、收到无请求 ID 的拒绝或 15 秒仍无回执 | 提示「提交结果待核对」，可编辑下一轮，普通发送暂不可用。核对原会话后才可显式原样重试 | 不换请求 ID，不自动重发，不把无标识的拒绝归到取消或其他交互 |
| 明确拒绝、受理或对应的持久事实到达 | 拒绝仍保留输入。受理只清理该次选择和未重新编辑的文字 | 匹配请求 ID、消息 ID 或交互的执行身份，重同步时核对快照。客户端提示期限不取消服务端回合 |

以上草稿状态只保存在本页内存。关闭、刷新或退出后，不承诺恢复未发送的输入。

## 3. 验证结果

| 检查 | 结果与证据 |
| --- | --- |
| 前端单测 | `npm test` 462/462，其中草稿及 WS 模块 44/44。覆盖完整帧、写入前后的断线、无标识拒绝、无关回显、快照、同 ID 替换与释放 |
| 浏览器专项 | [33 个普通对话场景](../frontend/tests/e2e/agentDraftRecovery.spec.ts) 在 Chromium 和 Edge 各连续两轮，每个浏览器 66/66。原有智能体浏览器用例和断言均保留 |
| 全站浏览器 | 项目锁定的 Chromium 全量首轮 590/590，补测两项专家选择场景后，最终版 592/592，0 跳过，0 重试。含 33 项本次专项、35 项既有智能体用例和 13 项响应式布局回归。Edge 全量两轮各有一项中断，见下方对照 |
| 新建确认框 | 生产构建在 375×667、375×420、768×800、1440×880 四个视口各测明暗两种主题，8/8。提示和按钮可见，无页面横向溢出。默认聚焦保留，Esc 后正文和焦点恢复，新增会话和提交均为 0。仅模拟视口，未测试真机软键盘 |
| 类型和构建 | 应用类型检查、相关三个浏览器测试文件单独严格检查、生产构建和 79 个 JS 文件的产物扫描通过。ESLint 0 错误，56 条已有警告。构建仍提示部分依赖分块超过 500 kB |
| API 专项 | 运行 WS 协议、处理器、专家、接线、重同步和协议档相关七个测试文件，239 通过，1 项在 Windows 下失败。详见下文 |
| 长度边界 | 用前端编码器与后端 `parse_command` 另做 183 组本地交叉检查。双方均接受 122 组、拒绝 61 组，判定全部一致。覆盖中英文、表情、组合字符、控制字符和转义的完整帧长度，另测正文、附件数量与问答项的限制。只检验长度，其他字段采用合法值 |
| 隔离 PostgreSQL | [会话集成](../backend/api/tests/test_loop_integration_pg.py) 和[持久存储](../backend/api/tests/test_loop_store_pg.py) 两个完整文件 15/15。覆盖原请求幂等、交互权限、断线与取消、重启、事务回滚和重复投影。另做四组首发核验。临时测试库已停止并移除 |

**首发落库核验**　在本地临时 PostgreSQL 上执行项目迁移。先交叉核对 `createLoopCommand`、`encodeLoopCommand` 和后端解析器。再用 Chromium 加载本次生产构建，通过页面控件选择专家和档位，建会夹具返回与临时库相同的会话 ID。捕获浏览器实际发出的 `turn.submit` 原始帧，交给后端 `parse_command` 和 `LoopService.execute_command`。重复投递同一帧，对照 `SessionLog` 里的专家、请求 ID、消息 ID 和模型适配器收到的思考档位。HTTP 和 WS 握手使用夹具，未覆盖真实网关或供应商。

| 专家 | 思考档位 | 出站帧字节 | 事件里的专家 | 用户消息 / 回合开始 / 模拟模型请求 | 重投回执 |
| --- | --- | --- | --- | --- | --- |
| 通用助手 | 关闭 | 329 | `general` | 1 / 1 / 1 | 相同 |
| 通用助手 | 中 | 332 | `general` | 1 / 1 / 1 | 相同 |
| 用例设计专家 | 关闭 | 336 | `testcase-agent` | 1 / 1 / 1 | 相同 |
| 用例设计专家 | 中 | 339 | `testcase-agent` | 1 / 1 / 1 | 相同 |

原脚本适配器使用的 `isolated-fake` 模型名不支持中档思考，首次探测在调用前报错。确认命中 `UnsupportedReasoningEffortError` 后，仅在隔离验证进程内使用支持该档的协议配置，继续使用相同脚本响应，四组均以 `completed` 结束。另用前端实际编码和后端解析器交叉检查 65,535、65,536、65,537 字节，含表情的 60,000 与 60,001 码点，以及 32 与 33 个附件，判定一致。

### 与未改动主干的对照

**Edge 浏览器上下文中断**　两轮全站测试分别通过 582/583、589/590。两次均在 [用例资产首项](../frontend/tests/e2e/caseAssetsWorkbench.spec.ts) 创建浏览器上下文时中断，错误为 `browser.newContext: Target page, context or browser has been closed`，尚未进入该项页面断言。资产文件独立三轮 18/18。仅将前一项分享导出与此项连跑，Edge、Chrome、Chromium 均通过。按顺序运行[资产与报告布局](../frontend/tests/e2e/assetsReportsShell.spec.ts)及用例资产两个完整文件时，本次工作树两轮通过 22/24，从 `c63ffa42` 独立导出的原前端通过 11/12，每轮均在第 7 项出现相同错误。已确认主干也可复现，具体浏览器原因未定位。未修改这两个文件或相关业务。

**Windows 文本附件落盘**　[文本附件落盘测试](../backend/api/tests/test_loop_wiring.py) `test_text_attachment_stages_into_session_workspace` 在 [attachments.py](../backend/api/app/agent/attachments.py) 第 168 行使用 `os.O_DIRECTORY` 和 `os.O_NOFOLLOW`。本机 Windows Python 缺少 `os.O_DIRECTORY`。单独从 `c63ffa42` 导出未经修改的后端到临时目录，在相同的 Python 环境下复跑该用例，得到相同异常和位置。未跳过断言或降低目录安全要求。本机无可用 WSL 发行版，Linux 结果仍待验证。该项与浏览器的上传状态、移除和归属测试分开记录。后端源码及测试均未修改。

## 4. 复跑与回退

前端在 `frontend` 目录使用项目锁定的依赖。以下为 Windows 本地复跑指令，浏览器测试使用自带的隔离接口夹具。可将筛选改为单个编号。

```powershell
npm run typecheck
npm test
npm run lint
npm run build
$env:CI = '1'
# 默认使用 Playwright 锁定的 Chromium。复核 Edge 时将通道改为 msedge。
$env:PLAYWRIGHT_CHANNEL = $null
npm run test:e2e -- tests/e2e/agentDraftRecovery.spec.ts --workers=3 --repeat-each=2
npm run test:e2e -- --workers=3
```

Edge 对照须保持文件顺序。在同一个终端中将 `$env:PLAYWRIGHT_CHANNEL = 'msedge'`，再运行 `npm run test:e2e -- assetsReportsShell.spec.ts caseAssetsWorkbench.spec.ts --workers=1`。浏览器缓存与测试数据均在本机，未改仓库依赖或 Playwright 配置。

后端只在隔离环境复验。安装项目测试依赖后，在 `backend/api` 目录运行以下命令。Linux 上可单独用 `python -m pytest -q tests/test_loop_wiring.py::test_text_attachment_stages_into_session_workspace` 核对文本附件落盘。最后一条命令需要按 [CI](../.github/workflows/ci.yml) 将 `LOOP_TEST_DATABASE_URL` 指向完成迁移的独立测试库。不要使用生产库。

```sh
python -m pytest -q tests/test_loop_ws_protocol.py tests/test_ws_v2.py tests/test_loop_ws_handler.py tests/test_agent_experts.py tests/test_loop_wiring.py tests/test_loop_frontend_resync.py tests/test_loop_profile_selection.py
python -m pytest -q tests/test_loop_integration_pg.py tests/test_loop_store_pg.py
```

如需回退，按同一版本恢复草稿、会话页面、传输及校验的前端文件，再执行原智能体和布局测试。无需回退数据库或后端协议。已受理的消息和任务继续以原会话事实为准，不代用户取消、重发或删除。

## 修改代码文件与作用清单

- [会话页](../frontend/src/views/Agent.vue) 处理新建确认、深链、身份与建会归属。
- [智能体工作区](../frontend/src/components/agent/loop/AgentWorkspace.vue) 与[输入框](../frontend/src/components/agent/loop/AgentComposer.vue) 处理快捷卡、附件、专家选择、发送和重试。
- [草稿 Store](../frontend/src/agent/loop/store.ts)、[命令编码](../frontend/src/utils/loopCommand.ts) 与 [WS 客户端](../frontend/src/api/agentLoopWs.ts) 负责状态保存、请求核对和字节边界。
- [Store 单测](../frontend/tests/loopStore.test.mjs)、[传输单测](../frontend/tests/agentLoopWs.test.mjs)、[普通对话专项](../frontend/tests/e2e/agentDraftRecovery.spec.ts)、[共享夹具](../frontend/tests/e2e/agentLoopFixture.ts) 与[既有智能体回归](../frontend/tests/e2e/agentLoop.spec.ts) 固定复现条件与断言。
- [PRD](./AI测试与评估平台-PRD.md)、[设计规范](./AI测试与评估平台-设计规范.md) 和 [Agent 开发文档](./AI测试与评估平台-Agent开发文档.md) 同步现行行为。
