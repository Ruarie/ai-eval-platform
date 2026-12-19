# AgentLoop WS v2：AI 回复与恢复内容专项验证

- 验证日期：2026-12-19（Asia/Shanghai）
- 目标环境：`http://47.119.132.83/`
- 协议入口：`/api/auth/ws-ticket` → `/ws/agent/v2` → `subscribe` → `turn.submit` / `turn.cancel`
- 验证目标：确认 AI 正常回复、流式正文、持久化助手消息、断线恢复、多轮上下文和取消终态都有真实 WebSocket 抓包证据
- 总体结论：**通过**。4 个在线模型场景和协议/脱敏断言全部通过，3 个临时测试会话均已删除（HTTP 204）

## 1. 关键结论

| 用户关心的问题 | 结论 | 直接证据 |
| --- | --- | --- |
| 是否真的测了 AI 回复内容 | 是。发送真实模型回合并断言最终 `assistant.message.content`，不是只测握手 | `normal_reply.final_text="正常回复通过"`，见 `../ws-reply-recovery-20261219/evidence.json` |
| 回复是否能通过持久流恢复 | 是。断开后从 `after_cursor=0` 重连，恢复正文与实时正文完全一致，游标上界均为 8 | `recovery.matches_live_final_text=true`、`cursor_matches_live=true` |
| 回放是否夹带思考或正文增量 | 否。恢复只重放持久事件，不含 `assistant.reasoning.delta` / `assistant.text.delta` | `recovery.includes_transient_delta=false` |
| 多轮上下文是否正常 | 是。第一轮记住暗号“蓝鲸七号”，第二轮只回复“蓝鲸七号”，重连回放仍保留两轮回复和终态 | `../ws-reply-recovery-20261219/extended-evidence.json` |
| 流式输出中断后能否恢复 | 是。收到 17 字符正文增量后断开；恢复得到 234 字符完整持久回复，终态 `completed`，无重复/挂起 | `interrupt_recovery` |
| 取消是否产生假终态或重放错误 | 是。早取消的原连接与恢复连接均为 `cancelled`，游标一致，无 `command.rejected` | `cancel_recovery` |
| 抓包会不会泄露提示词或隐藏思考 | 不会。公开助手回复保留；提示词、`turn.submit.content`、`user.message.content`、思考增量和 `reasoning_preview` 统一写为 `<redacted>` | `ws-reply-recovery-20261219` + 探针回归 `backend/api/tests/test_harness_probe_v2.py` |

## 2. 用例与结果

| ID | 场景 | 步骤 | 预期 | 实际 |
| --- | --- | --- | --- | --- |
| WSR-01 | 正常回复 | 建独立会话、连 v2、提交“只回复正常回复通过” | 有 `assistant.text.delta` 与持久 `assistant.message`，终态 `completed` | 3 个正文增量；最终正文 `正常回复通过`；`assistant.end.outcome=committed` |
| WSR-02 | 实时流与恢复一致 | 同会话断开后从游标 0 重连 | 恢复正文、持久游标、终态与实时一致 | 正文一致；最大游标均为 8；`turn.end.reason=completed` |
| WSR-03 | 恢复流纯净性 | 检查恢复帧类型 | 不重放瞬态 delta | 仅持久事件 + 握手/回放控制帧，无瞬态 delta |
| WSR-04 | REST 历史一致 | 恢复后读取 `/api/sessions/{id}/messages` | HTTP 200 且包含助手正文 | 200，正文包含“正常回复通过” |
| WSR-05 | 多轮上下文 | 第一轮“记住暗号蓝鲸七号”；第二轮问暗号 | 第二轮回复“蓝鲸七号” | 第一轮 `记住了。`，第二轮 `蓝鲸七号`，暗号命中 `true` |
| WSR-06 | 多轮恢复 | 两轮后重连回放 | 两轮终态均 `completed`，两条助手正文都在 | 终态 `["completed","completed"]`；回放正文 `["记住了。","蓝鲸七号"]` |
| WSR-07 | 流式中断恢复 | 收到首个 `assistant.text.delta` 后关闭 socket，再重连 | 得到稳定终态，恢复最终持久正文 | 断前 17 字符；恢复 234 字符；含断前前缀；`completed`，无瞬态增量 |
| WSR-08 | 显式取消与恢复 | `turn.start` 后发送 `turn.cancel`，原连接收终态，再重连 | 原连接与恢复均为 `cancelled`，无拒绝帧 | 两侧终态一致；早取消可无 `assistant.message`；`command.rejected=[]` |
| WSR-09 | 鉴权与旧协议 | 短票访问 v2，另一新短票访问旧 `/ws/agent` | v2 可用；旧连接明确关闭而非静默断网 | v2 正常打开/关闭 1000；旧路由握手后关闭 4400，原因提示改用 v2 |
| WSR-10 | 抓包隐私 | 录正常、思考、重同步快照并落 JSONL | 不含提示词、短票、思考正文/预览；保留公开助手回复 | 4 项 v2 脱敏/契约测试通过；全套探针 28 passed / 1 skipped |
| WSR-11 | 清理 | 删除 3 个测试会话并复核 | 无测试会话残留 | 3 个 `DELETE /api/sessions/{id}` 均 204 |
| WSR-12 | Python v2 CLI 线上冒烟 | 用临时成员运行 `python -m harness_ws_probe --suite v2 --v2-scenario smoke` | 真实模型正常回复、恢复一致、JSONL 脱敏、会话清理 | CLI 退出码 0；实时/回放各 1 条 `assistant.message` 均为 `正常回复通过`，终态 `completed`、游标 8；用户消息为 `<redacted>`、137 个 reasoning delta 的 `text` 与 `reasoning_preview` 均脱敏；测试账号已停用且活动会话 0 |

## 3. 可复跑命令与产物

### 3.1 WebSocket 探针（仓库代码）

```powershell
cd tools/harness-ws-probe
python -m harness_ws_probe --base http://47.119.132.83 --user <账号> --password <密码> --suite v2 --v2-scenario all --trace-dir traces
```

离线契约回归：

```powershell
cd backend/api
python -m pytest tests/test_harness_probe_v2.py tests/test_harness_probe_l0.py tests/test_harness_probe_l1.py tests/test_harness_probe_l2.py -q
```

### 3.2 本次线上证据

- 正常回复与恢复：`../ws-reply-recovery-20261219/evidence.json`
- 多轮、断线、取消：`../ws-reply-recovery-20261219/extended-evidence.json`
- 新 Python v2 CLI 真实线上抓包：`../ws-reply-recovery-20261219/python-live/v2-20261219T082538Z.jsonl`
- 线上复跑脚本：`../ws-reply-recovery-20261219/verify.mjs`、`verify-extended.mjs`（从工作区外临时文件读取会话 Cookie，仓库不保存凭据）

## 4. 未覆盖边界

- 本次专项聚焦 **文本回复与恢复**，未触发工具调用、澄清问答、审批卡恢复和 workflow 入队。
- 未人为注入上游模型错误；`turn.end.reason=error` 路径依赖源码单测与后续故障演练。
- 抓包回放证明的是已提交持久事实与渲染正文；不把模型回答质量或事实正确性等同于协议正确性。
