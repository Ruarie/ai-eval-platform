<template>
  <div class="loop-workspace">
    <div class="loop-tabs">
      <button class="workspace-tab" :class="{active:tab==='chat'}" @click="tab='chat'">对话</button>
      <button class="workspace-tab" :class="{active:tab==='trace'}" :disabled="!state" @click="tab='trace'">轨迹 <small v-if="state?.cursor" class="trace-tab-count">{{ state.cursor }}</small></button>
      <div class="loop-tabs-actions">
        <span v-if="sessionId" class="loop-status">
          <i :class="{running:busy}"/>{{ status }}
        </span>
        <button class="loop-runtime-btn" type="button" @click="runtimeOpen=!runtimeOpen">运行信息</button>
      </div>
    </div>
    <p v-if="connectionState && connectionState.connection !== 'online'" class="loop-notice" role="status">{{ connectionState.connection === 'connecting' ? '正在同步会话…' : '连接中断，状态待同步。' }}<button @click="store.clients.get(sessionId)?.connect()">重新连接</button></p>
    <p v-if="notice" class="loop-notice error" role="alert">{{ notice }}</p>
    <CollaborationPanel v-if="sessionId" :session-id="sessionId" :can-control="canControl" />
    <div class="loop-content">
      <div class="loop-center">
        <Transition name="tab-swap" mode="out-in">
        <section v-if="tab==='chat'" key="chat" ref="chatShell" class="loop-chat-shell" :class="{ 'is-resizing': isResizing, 'is-empty': !rows.length, 'has-interaction': !!activeInteractionDrawer }" :style="chatShellStyle" aria-label="对话内容区域">
          <!-- 先解释可以输入什么，示例按钮只填入草稿。 -->
          <div v-if="!rows.length" class="loop-empty-hero">
            <div class="empty-identity" aria-hidden="true">
              <ThinkingOrb class="empty-thinking-orb" />
              <span class="empty-identity-mark"><BrandMark /></span>
            </div>
            <h2 class="hero-tagline">从一个目标开始</h2>
            <p class="hero-subline"><span>描述功能或上传需求文档，</span><span>生成可审核的测试用例草稿。</span></p>
          </div>

          <!-- 对话消息滚动区：有消息时正常滚动展示；空状态隐藏以保持居中 -->
          <div ref="scroller" class="loop-conversation" :class="{ 'is-empty': !rows.length }" role="log" aria-label="对话消息" @scroll="trackScroll">
          <button v-if="shown < rows.length" class="history-more" @click="shown+=80">显示更早的 {{ Math.min(80, rows.length-shown) }} 条记录</button>
          <template v-for="row in visibleRows" :key="row.key">
            <article v-if="row.role==='user'" class="loop-message user"><header>你</header><div class="history-files"><AttachmentPreview v-for="file in attachments[row.key] || []" :key="file.file_id" :attachment="file"/></div><p>{{ row.content }}</p></article>
            <section v-else-if="'status' in row && 'name' in row && isTaskTool((row as ToolRun).name)" class="turn-process-tool">
              <p class="turn-segment-label process">执行过程 · 工具调用</p>
              <TaskRunCard :tool="row as ToolRun" :task="taskForTool(row as ToolRun)" :interactions="interactions(row)" :can-control="canControl" :online="!!state?.ready" @respond="respond"/>
            </section>
            <!-- task 成功由看板展示；非成功终态保留结果卡，避免更新失败后无处查看原因。 -->
            <section v-else-if="'status' in row && 'name' in row && ((row as ToolRun).name !== 'task' || ((row as ToolRun).event === 'tool.result' && (row as ToolRun).status !== 'succeeded'))" class="turn-process-tool">
              <p class="turn-segment-label process">执行过程 · 工具调用</p>
              <ToolRunCard :tool="row as ToolRun" :interactions="interactions(row)" :can-control="canControl" :online="!!state?.ready" @respond="respond"/>
            </section>
            <!-- task 工具由任务规划看板展示，不能落入助手分支生成虚假的响应占位。 -->
            <template v-else-if="!('status' in row && 'name' in row)">
              <!-- 媒体产物按轮次紧邻最终总结展示，避免图片或视频被折叠在执行过程卡中。 -->
              <section v-if="isSummaryAssistantRow(row) && mediaPreviewsForSummary(row.key).length" class="turn-media-results" aria-label="本轮生成结果">
                <p class="turn-segment-label summary">生成结果</p>
                <MediaResultPreview v-for="(preview, index) in mediaPreviewsForSummary(row.key)" :key="`${preview.kind}:${preview.upstreamTaskId || preview.videoUrl || preview.imageUrls.join(',')}:${index}`" :preview="preview"/>
              </section>
              <article class="loop-message assistant" :class="{ 'is-continuation': !isFirstAssistantInTurn(row), 'is-process': isProcessAssistantRow(row), 'is-turn-summary': isSummaryAssistantRow(row) }">
                <header v-if="isFirstAssistantInTurn(row) || isSummaryAssistantRow(row) || isProcessAssistantRow(row)" class="assistant-header">
                  <div class="assistant-identity">
                    <template v-if="isFirstAssistantInTurn(row)">
                      <ProviderLogo v-if="row.request_summary?.model" :provider="getModelLogoKey(row.request_summary.model)" :size="18"/>
                      <strong>{{ row.request_summary?.model || '助手' }}</strong>
                      <time v-if="formatTimestamp(row.timestamp)" :datetime="row.timestamp">{{ formatTimestamp(row.timestamp) }}</time>
                      <small v-if="row.request_summary">第 {{ row.correlation.turn ?? '—' }} 轮 · {{ row.request_summary.reasoning_effort }} · step {{ row.correlation.step }}</small>
                    </template>
                    <span v-if="isSummaryAssistantRow(row) && !responseParts(row).some(part => part.phase === 'commentary')" class="turn-segment-label summary">本轮总结</span>
                    <span v-else class="turn-segment-label process">执行过程 · step {{ row.correlation.step ?? '—' }}</span>
                  </div>
                </header>
                <ReasoningBlock v-if="row.reasoning && ui?.permissions.reasoning" :content="row.reasoning" :ended="row.ended" :interrupted="row.interrupted" :summary-mode="row.request_summary?.protocol === 'openai_responses'"/>
                <template v-if="row.text">
                  <section v-for="part in responseParts(row)" :key="part.output_index" :data-response-phase="part.phase || undefined">
                    <p v-if="part.phase === 'commentary'" class="turn-segment-label process">过程说明</p>
                    <p v-else-if="part.phase === 'final_answer' && isSummaryAssistantRow(row) && responseParts(row).some(item => item.phase === 'commentary')" class="turn-segment-label summary">本轮总结</p>
                    <MarkdownView :content="part.text" :file-links="artifactLinks(filesForRow(row))"/>
                  </section>
                </template>
                <p v-else-if="!row.ended" class="muted">正在响应…</p>
                <div v-if="isSummaryAssistantRow(row) && filesForRow(row).length" class="generated-files" aria-label="本轮生成文件">
                  <a v-for="file in filesForRow(row)" :key="file.path" :href="file.url">下载 {{ file.path }}</a>
                </div>
                <small v-if="row.interrupted || row.error_code || row.error_message" class="attempt-error">
                  {{ row.interrupted ? '本次输出已中断' : `${row.error_code ? `[${row.error_code}] ` : ''}${row.error_message || '模型调用未完成'}` }}
                </small>
              </article>
            </template>
            <!-- 总结操作固定置于整轮末尾：复制、重新生成、引用记忆、Token、用时。 -->
            <div v-if="turnSummaryByLastRowKey.get(row.key)" class="turn-end-toolbar" aria-label="本轮总结操作与指标">
              <div class="turn-end-actions">
                <button
                  class="assistant-action"
                  type="button"
                  title="复制回答"
                  aria-label="复制回答"
                  :disabled="!turnSummaryByLastRowKey.get(row.key)!.summaryText"
                  @click="copy(turnSummaryByLastRowKey.get(row.key)!.summaryText)"
                >
                  <n-icon :component="FileIcon" :size="15"/>
                </button>
                <button
                  class="assistant-action"
                  type="button"
                  title="重新生成"
                  aria-label="重新生成"
                  :disabled="busy || draft.submitting || !!draft.pending"
                  @click="regenerate(turnSummaryByLastRowKey.get(row.key)!.summaryRow)"
                >
                  <n-icon :component="RetryIcon" :size="15"/>
                </button>
                <button
                  class="assistant-action"
                  type="button"
                  title="引用为参考记忆"
                  aria-label="引用为参考记忆"
                  :disabled="!turnSummaryByLastRowKey.get(row.key)!.summaryText"
                  @click="quoteMemory(turnSummaryByLastRowKey.get(row.key)!.summaryText)"
                >
                  <n-icon :component="BackwardIcon" :size="15"/>
                </button>
              </div>
              <div class="turn-end-metrics assistant-metrics">
                <span v-if="turnSummaryByLastRowKey.get(row.key)!.totalTokens !== null" class="turn-end-metric">
                  <n-icon :component="FileIcon" :size="13"/>
                  {{ formatTokens(turnSummaryByLastRowKey.get(row.key)!.totalTokens) }} token
                </span>
                <span v-if="turnSummaryByLastRowKey.get(row.key)!.totalLatencyMs !== null" class="turn-end-metric">
                  <n-icon :component="TimeIcon" :size="13"/>
                  {{ formatDuration(turnSummaryByLastRowKey.get(row.key)!.totalLatencyMs) }}
                </span>
              </div>
            </div>
          </template>
          <p v-if="!busy && state?.phase && ['max_tokens','max_steps','cancelled','service_restart','interrupted','error'].includes(state.phase)" class="loop-notice">{{ finishLabels[state.phase] }}</p>
          </div>
          <div class="loop-composer-wrap">
            <div class="composer-top-bar" :style="workspacePopoverOpen ? { marginBottom: `${workspacePopoverSpace}px` } : undefined">
              <n-popover
                ref="workspacePopoverRef"
                :show="workspacePopoverOpen"
                trigger="click"
                placement="bottom-start"
                :show-arrow="false"
                :animated="false"
                :flip="false"
                :content-style="{ padding: '0' }"
                class="workspace-popover-layer"
                @update:show="handleWorkspacePopoverVisibility"
              >
                <template #trigger>
                  <button
                    type="button"
                    class="composer-ws-btn"
                    :class="{ 'has-ws': !!activeWorkspaceId, 'is-draft': !sessionId, 'is-open': workspacePopoverOpen }"
                    :title="activeWorkspaceId ? `当前绑定工作区：${activeWorkspaceName}` : '点击选择或新建沙箱工作区（可选）'"
                    aria-haspopup="dialog"
                    :aria-expanded="workspacePopoverOpen"
                  >
                    <span class="ws-btn-folder-icon" aria-hidden="true">
                      <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
                        <path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"></path>
                      </svg>
                    </span>
                    <span class="ws-btn-name">{{ activeWorkspaceId ? activeWorkspaceName : '绑定工作区' }}</span>
                    <span class="ws-btn-arrow" aria-hidden="true">
                      <svg width="10" height="10" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">
                        <path d="M3 4.5l3 3 3-3" />
                      </svg>
                    </span>
                  </button>
                </template>

                <div v-if="workspacePopoverOpen" ref="workspacePopoverCard" :key="workspacePopoverEpoch" class="ws-popover-card">
                  <header class="ws-popover-header">
                    <div class="ws-popover-title">
                      <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                        <path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"></path>
                      </svg>
                      <span>沙箱工作区</span>
                    </div>
                    <span v-if="sessionId" class="ws-popover-badge">已绑定会话</span>
                    <span v-else-if="activeWorkspaceId" class="ws-popover-badge is-active">已预选</span>
                    <span v-else class="ws-popover-badge-draft">可选</span>
                  </header>

                  <p v-if="sessionId" class="ws-popover-tip">
                    当前会话已绑定此工作区{{ activeWorkspaceName ? `「${activeWorkspaceName}」` : '' }}，创建后不可更改。如需切换工作区，请新建会话。
                  </p>
                  <p v-else class="ws-popover-tip">
                    选择绑定的沙箱工作区（可选）。绑定后模型的文件读写与终端命令将在此工作区内隔离执行。
                  </p>

                  <template v-if="!sessionId">
                    <p v-if="workspaceLoadError" class="ws-popover-error" role="alert">
                      {{ workspaceLoadError }}
                      <button type="button" class="ws-popover-retry" @click="loadWorkspaces(false)">重试</button>
                    </p>
                    <div v-if="loadingWorkspaces" class="ws-popover-loading">加载工作区中…</div>
                    <div v-else class="ws-popover-list">
                      <!-- 选项 1：不绑定工作区（默认沙箱） -->
                      <button
                        type="button"
                        class="ws-popover-item"
                        :class="{ 'is-selected': !activeWorkspaceId }"
                        @click="handleSelectWorkspace(null)"
                      >
                        <span class="ws-item-folder">
                          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
                            <circle cx="12" cy="12" r="10"></circle>
                            <line x1="4.93" y1="4.93" x2="19.07" y2="19.07"></line>
                          </svg>
                        </span>
                        <span class="ws-item-name">不绑定工作区（默认沙箱）</span>
                        <span v-if="!activeWorkspaceId" class="ws-item-check">
                          <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
                            <polyline points="20 6 9 17 4 12"></polyline>
                          </svg>
                        </span>
                      </button>

                      <!-- 工作区列表项 -->
                      <button
                        v-for="ws in workspaces"
                        :key="ws.id"
                        type="button"
                        class="ws-popover-item"
                        :class="{ 'is-selected': ws.id === activeWorkspaceId }"
                        @click="handleSelectWorkspace(ws)"
                      >
                        <span class="ws-item-folder">
                          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
                            <path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"></path>
                          </svg>
                        </span>
                        <span class="ws-item-name" :title="ws.name">{{ ws.name }}</span>
                        <span v-if="ws.id === activeWorkspaceId" class="ws-item-check">
                          <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
                            <polyline points="20 6 9 17 4 12"></polyline>
                          </svg>
                        </span>
                      </button>

                      <div v-if="!workspaceLoadError && workspaces.length === 0" class="ws-popover-empty">
                        暂无自定义工作区，可在下方新建
                      </div>
                    </div>

                    <footer class="ws-popover-footer">
                      <label class="ws-popover-name">
                        <input
                          v-model="newWorkspaceName"
                          class="ws-popover-input"
                          placeholder="新建工作区名称…"
                          :disabled="creatingWorkspace"
                          :maxlength="WORKSPACE_NAME_MAX"
                          aria-describedby="agent-ws-name-count"
                          @keydown.enter.prevent="handleCreateWorkspace"
                        />
                        <span id="agent-ws-name-count" class="ws-name-count">{{ newWorkspaceName.length }} / {{ WORKSPACE_NAME_MAX }} 字</span>
                      </label>
                      <button
                        type="button"
                        class="ws-popover-create-btn"
                        :disabled="creatingWorkspace || !newWorkspaceName.trim()"
                        @click="handleCreateWorkspace"
                      >
                        {{ creatingWorkspace ? '创建中…' : '新建' }}
                      </button>
                    </footer>
                  </template>
                </div>
              </n-popover>
            </div>
            <TaskStateDrawer :plan="taskPlan" />
            <!-- 交互抽屉锚定输入框上沿，不参与纵向流，避免长题目把输入框挤出可视区域。 -->
            <div class="composer-anchor">
              <Transition name="composer-interaction">
                <InteractionDrawer
                  v-if="activeInteractionDrawer"
                  :key="activeInteractionDrawer.key"
                  class="composer-interaction-drawer"
                  :interaction="activeInteractionDrawer"
                  :can-control="canControl"
                  :online="!!state?.ready"
                  @respond="respond"
                />
              </Transition>
              <AgentComposer ref="composer" :draft="draft" :ui="ui" :profile="selectedProfile" :profiles="ui?.profiles || []" :effort="effort" :meter="contextMeter" :metrics="conversationMetrics" :busy="busy" :cancelling="!!state?.cancelling" :can-stop="canControl && !!state?.ready && !state?.cancelling" :ready="ready" :agent="selectedAgent" :agents="ui?.agents || []" :permission-tier="sessionTier" @effort="setEffort" @submit="submit" @stop="stop" @retry="retry" @model="selectProfile" @agent="selectAgent" @update-permission-tier="handleTierChange"/>
            </div>
          </div>
          <!-- 空状态时的提示词卡片（位于输入框下方，点击填充草稿） -->
          <div v-if="!rows.length" class="loop-empty-prompts">
            <button
              v-for="prompt in prompts"
              :key="prompt.title"
              class="empty-prompt-card"
              type="button"
              :title="promptGuard || (draft.content ? '追加到草稿 · ' : '填入草稿 · ') + prompt.text"
              :disabled="draft.submitting || !!draft.pending"
              @click="fill(prompt.text)"
            >
              <span class="prompt-icon" :class="prompt.kind" aria-hidden="true">
                <svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
                  <path :d="prompt.icon" />
                </svg>
              </span>
              <span class="prompt-title">{{ prompt.title }}</span>
              <svg class="prompt-arrow" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 19 19 5M6 5h13v13" /></svg>
              <span class="prompt-text">{{ prompt.description }}</span>
            </button>
          </div>
          <div class="loop-width-edge loop-width-edge-left" @pointerenter="previewContentResize('left', $event)" @pointermove="moveContentResizePreview('left', $event)" @pointerleave="hideContentResizePreview('left')">
            <button class="loop-width-handle" :class="{ 'is-visible': hoverResizeEdge === 'left' || (isResizing && resizeEdge === 'left'), 'is-active': isResizing && resizeEdge === 'left' }" :style="resizeHandleStyle('left')" type="button" aria-label="向左拖拽调整对话内容宽度" aria-orientation="vertical" role="separator" :aria-valuemin="minimumChatWidth" :aria-valuemax="maximumChatWidth" :aria-valuenow="Math.round(renderedChatWidth)" @pointerdown="beginContentResize($event, 'left')" @keydown="adjustContentWidthByKey($event, 'left')">
              <span aria-hidden="true"></span>
            </button>
          </div>
          <div class="loop-width-edge loop-width-edge-right" @pointerenter="previewContentResize('right', $event)" @pointermove="moveContentResizePreview('right', $event)" @pointerleave="hideContentResizePreview('right')">
            <button class="loop-width-handle" :class="{ 'is-visible': hoverResizeEdge === 'right' || (isResizing && resizeEdge === 'right'), 'is-active': isResizing && resizeEdge === 'right' }" :style="resizeHandleStyle('right')" type="button" aria-label="向右拖拽调整对话内容宽度" aria-orientation="vertical" role="separator" :aria-valuemin="minimumChatWidth" :aria-valuemax="maximumChatWidth" :aria-valuenow="Math.round(renderedChatWidth)" @pointerdown="beginContentResize($event, 'right')" @keydown="adjustContentWidthByKey($event, 'right')">
              <span aria-hidden="true"></span>
            </button>
          </div>
        </section>
        <TraceWorkspace v-else-if="state && trace" key="trace" :state="state" :trace="trace"/>
        </Transition>
        <button v-if="!atBottom && tab==='chat'" class="jump-bottom" @click="scrollBottom">↓ 回到最新</button>
      </div>
      <aside v-if="runtimeOpen" class="loop-runtime"><button class="runtime-close" @click="runtimeOpen=false">关闭</button><h3>当前运行</h3><p>{{ status }}</p><dl><dt>会话</dt><dd>{{ sessionId || '未发送的草稿' }}</dd><dt>实际模型</dt><dd>{{ summary?.model || '尚无实际请求' }}</dd><dt>思考档位</dt><dd>{{ summary?.reasoning_effort || '未知' }}</dd><dt>协议档版本</dt><dd>{{ summary?.profile_version || '未知' }}</dd><dt>最近活动</dt><dd v-for="event in state?.facts.slice(-5) || []" :key="event.cursor">{{ event.type }}</dd></dl><h4 v-if="tasks.length">Worker 任务</h4><div v-for="task in tasks" :key="task.key"><router-link :to="taskRecordLocation(task.correlation.task_id)">{{ task.key }}</router-link><p>{{ task.status || '等待状态' }}</p><p v-if="task.progress">{{ JSON.stringify(task.progress) }}</p><router-link v-if="task.report_id" :to="`/reports/${task.report_id}`">查看报告</router-link></div><p v-for="execution in quarantined" :key="execution.key" class="loop-notice">执行范围受限 · {{ execution.reason || '等待对账' }}</p></aside>
    </div>
    <div v-if="tab==='trace'" class="loop-composer-wrap loop-trace-composer" :class="{ 'has-interaction': !!activeInteractionDrawer }">
      <div class="composer-top-bar">
        <button
          type="button"
          class="composer-ws-btn"
          :class="{ 'has-ws': !!activeWorkspaceId, 'is-draft': !sessionId }"
          :title="activeWorkspaceId ? `当前绑定工作区：${activeWorkspaceName}` : '点击选择或新建沙箱工作区（可选）'"
          @click="handleOpenWorkspacePopover"
        >
          <span class="ws-btn-folder-icon" aria-hidden="true">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
              <path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"></path>
            </svg>
          </span>
          <span class="ws-btn-name">{{ activeWorkspaceId ? activeWorkspaceName : '绑定工作区' }}</span>
          <span class="ws-btn-arrow" aria-hidden="true">
            <svg width="10" height="10" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">
              <path d="M3 4.5l3 3 3-3" />
            </svg>
          </span>
        </button>
      </div>
      <TaskStateDrawer :plan="taskPlan" />
      <!-- Trace 面板复用同一输入框锚点，保证交互不会撑高页面。 -->
      <div class="composer-anchor">
        <Transition name="composer-interaction">
          <InteractionDrawer
            v-if="activeInteractionDrawer"
            :key="activeInteractionDrawer.key"
            class="composer-interaction-drawer"
            :interaction="activeInteractionDrawer"
            :can-control="canControl"
            :online="!!state?.ready"
            @respond="respond"
          />
        </Transition>
        <AgentComposer ref="composer" :draft="draft" :ui="ui" :profile="selectedProfile" :profiles="ui?.profiles || []" :effort="effort" :meter="contextMeter" :metrics="conversationMetrics" :busy="busy" :cancelling="!!state?.cancelling" :can-stop="canControl && !!state?.ready && !state?.cancelling" :ready="ready" :agent="selectedAgent" :agents="ui?.agents || []" :permission-tier="sessionTier" @effort="setEffort" @submit="submit" @stop="stop" @retry="retry" @model="selectProfile" @agent="selectAgent" @update-permission-tier="handleTierChange"/>
      </div>
    </div>
    <!-- 页面最底部指标栏：只有开始对话后（rows.length > 0）且有 conversationMetrics 时显示 -->
    <footer v-if="rows.length && conversationMetrics" class="conversation-metrics loop-bottom-metrics" aria-label="会话模型总用量指标">
      <span title="全会话平均 Token 生成速度">
        <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
          <path d="m12 14 4-4"/>
          <path d="M3.34 19a10 10 0 1 1 17.32 0"/>
        </svg>
        生成token速度 {{ formatSpeed(conversationMetrics.outputTokensPerSecond) }}
      </span>
      <span title="全会话 Prompt 缓存命中率">
        <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
          <ellipse cx="12" cy="5" rx="9" ry="3"/>
          <path d="M3 5v14c0 1.66 4 3 9 3s9-1.34 9-3V5"/>
          <path d="M3 12c0 1.66 4 3 9 3s9-1.34 9-3"/>
        </svg>
        缓存命中率 {{ formatRate(conversationMetrics.cacheHitRate) }}
      </span>
      <span title="全会话累计输入与输出 Token 统计">
        <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
          <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path>
          <polyline points="14 2 14 8 20 8"></polyline>
          <line x1="16" y1="13" x2="8" y2="13"></line>
          <line x1="16" y1="17" x2="8" y2="17"></line>
        </svg>
        输入 {{ formatTokens(conversationMetrics.inputTokens) }} · 输出 {{ formatTokens(conversationMetrics.outputTokens) }}
      </span>
    </footer>
  </div>
</template>
<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { NIcon, NPopover, useMessage } from 'naive-ui'
import BackwardIcon from 'naive-ui/es/_internal/icons/Backward'
import FileIcon from 'naive-ui/es/_internal/icons/File'
import RetryIcon from 'naive-ui/es/_internal/icons/Retry'
import TimeIcon from 'naive-ui/es/_internal/icons/Time'
import http, { ApiError, api } from '../../../api/http'
import { createAgentUiRefresh } from '../../../agent/loop/uiRefresh'
import { createAttachmentHydration, type AttachmentRowRefs } from '../../../agent/loop/attachmentHydration'
import { createRequestId } from '../../../utils/requestId'
import { createLoopCommand, encodeLoopCommand, MAX_ATTACHMENT_REFS } from '../../../utils/loopCommand.ts'
import type { AttachmentReference, AgentSession } from '../../../api/types'
import type { ConversationMetrics, Data, Effort, InteractionRecord, LoopAgent, LoopProfile, LoopRecord, LoopUi, TaskPlanDisplay, ToolRun } from '../../../api/agentLoopTypes'
import { conversationRows, identity } from '../../../agent/loop/reducer'
import type { LoopDraft, LoopStore } from '../../../agent/loop/store.ts'
import { useAuthStore } from '../../../stores/auth'
import { getModelLogoKey } from '../../../utils/providerLogo'
import { copyText } from '../../../utils/clipboard'
import ProviderLogo from '../../ProviderLogo.vue'
import MarkdownView from '../MarkdownView.vue'
import { artifactLinks, responseParts, writtenFiles } from '../../../agent/loop/responsePresentation'
import AttachmentPreview from '../AttachmentPreview.vue'
import CollaborationPanel from './CollaborationPanel.vue'
import BrandMark from '../../common/BrandMark.vue'
import ThinkingOrb from '../../common/ThinkingOrb.vue'
import AgentComposer from './AgentComposer.vue'
import InteractionDrawer from './InteractionDrawer.vue'
import TaskStateDrawer from './TaskStateDrawer.vue'
import ToolRunCard from './ToolRunCard.vue'
import TaskRunCard from './TaskRunCard.vue'
import ReasoningBlock from './ReasoningBlock.vue'
import TraceWorkspace from './TraceWorkspace.vue'
import MediaResultPreview from './MediaResultPreview.vue'
import { isTaskTool } from '../../../agent/loop/taskPresentation'
import { calculateTurnSummaries, formatDuration, formatTokens, getTurnIdentifier, type TurnSummary } from '../../../agent/loop/turnSummary'
import { mediaPreviewsFor, type MediaPreview } from '../../../agent/loop/mediaPresentation'
import { assistantKeysByTurn, contextMeterFrom, conversationMetricsFrom, effortPreferenceKey, finishLabels, firstAssistantInTurn, latestRequestSummary, phaseStatusText, pickAgent, pickProfile, preferenceKey, taskForToolRow } from '../../../agent/loop/workspaceDerived'
import { getErrorMessage } from '../../../utils/error'
import { isWorkspaceNameTooLong, WORKSPACE_NAME_MAX } from '../../../utils/workspaceName'
import { taskRecordLocation } from '../../../utils/generationRecords'

const props = withDefaults(
  defineProps<{
    sessionId: string
    session?: AgentSession | null
    store: LoopStore
    createSession: (source: LoopDraft, workspaceId?: string, preparedTicket?: Promise<string>, permissionTier?: string, initialTitle?: string) => Promise<string>
  }>(),
  {
    session: null
  }
)
const emit = defineEmits<{
  /** 首条消息推导出会话标题：会话列表归父页面所有，由父页面更新。 */
  'session-title': [sessionId: string, title: string]
  /** 权限档位更新成功后回写父页面，避免切走再回来显示旧档位。 */
  'session-tier': [sessionId: string, tier: string | null]
}>()
const auth = useAuthStore(), tab = ref('chat')
const message = useMessage()
const workspaces = ref<Array<{ id: string; name: string }>>([])
const loadingWorkspaces = ref(false)
const workspaceLoadError = ref('')
const workspacePopoverOpen = ref(false)
const workspacePopoverEpoch = ref(0)
const workspacePopoverRef = ref<{ syncPosition: () => void } | null>(null)
const workspacePopoverCard = ref<HTMLElement | null>(null)
const workspacePopoverSpace = ref(0)
const draftWorkspaceId = ref<string | null>(null)
const draftWorkspaceName = ref<string>('')
const newWorkspaceName = ref('')
const creatingWorkspace = ref(false)
let workspaceEpoch = 0
let workspaceChoice = 0

const sessionTier = ref<string>('')
let tierRequest = 0
watch(() => props.sessionId, () => {
  // 切换会话/新建草稿后，旧会话的档位响应必须作废，并立即恢复目标会话的档位显示。
  tierRequest += 1
  sessionTier.value = props.session?.permission_tier || ''
})
watch(() => props.session?.permission_tier, (value) => { sessionTier.value = value || '' }, { immediate: true })
async function handleTierChange(value: string) {
  const targetSessionId = props.sessionId
  const previous = sessionTier.value
  sessionTier.value = value || ''
  if (!targetSessionId) return
  const request = ++tierRequest
  const isCurrent = () => request === tierRequest && props.sessionId === targetSessionId
  const tier = (value || null) as 'tier1' | 'tier2' | 'tier3' | null
  try {
    const updated = await api.sessions.updatePermissionTier(targetSessionId, tier)
    if (!isCurrent()) {
      // 请求已成功但用户已切换会话：只回写父级会话缓存，不改当前草稿的档位显示。
      emit('session-tier', targetSessionId, updated.permission_tier || null)
      return
    }
    sessionTier.value = updated.permission_tier || ''
    emit('session-tier', targetSessionId, updated.permission_tier || null)
    message.success('本会话权限档位已更新')
  } catch (err: unknown) {
    if (!isCurrent()) return
    // 保存失败时回到服务端仍生效的旧档位，不能只改本地显示。
    sessionTier.value = previous
    message.error(getErrorMessage(err, '权限档位更新失败'))
  }
}

const activeWorkspaceId = computed<string | null>(() => {
  if (props.sessionId) {
    return props.session?.workspace_id || null
  }
  return draftWorkspaceId.value
})

const activeWorkspaceName = computed<string>(() => {
  if (props.sessionId) {
    return props.session?.workspace_name || (props.session?.workspace_id ? '工作区' : '')
  }
  return draftWorkspaceName.value || (draftWorkspaceId.value ? '工作区' : '')
})

async function loadWorkspaces(autoSelect = true) {
  if (loadingWorkspaces.value) return
  const epoch = workspaceEpoch
  const canRestore = autoSelect && !props.sessionId ? props.store.guardEmptyDraft() : undefined
  loadingWorkspaces.value = true
  workspaceLoadError.value = ''
  try {
    const { items } = await api.workspaces.list()
    if (epoch !== workspaceEpoch) return
    workspaces.value = items.map(item => ({
      id: String(item.id),
      name: String(item.name)
    }))
    if (!props.sessionId && !draftWorkspaceId.value && workspaces.value.length > 0 && canRestore) {
      const savedWsId = localPreference('last-workspace')
      if (savedWsId) {
        const matched = workspaces.value.find(ws => ws.id === savedWsId)
        if (matched) {
          if (!canRestore()) {
            message.info('草稿已变化，未自动绑定上次工作区')
            return
          }
          draftWorkspaceId.value = matched.id
          draftWorkspaceName.value = matched.name
        }
      }
    }
  } catch (err: unknown) {
    if (epoch !== workspaceEpoch) return
    // 保留已读到的列表。失败不能显示成「暂无工作区」，否则会让人再建一个同名目录。
    workspaceLoadError.value = getErrorMessage(err, '工作区列表加载失败，请重试')
  } finally {
    if (epoch === workspaceEpoch) loadingWorkspaces.value = false
  }
}

function handleOpenWorkspacePopover() {
  handleWorkspacePopoverVisibility(!workspacePopoverOpen.value)
}

/** 统一由 Naive Popover 回调驱动开关，避免点击触发器时被双重翻转。 */
function handleWorkspacePopoverVisibility(open: boolean) {
  workspacePopoverOpen.value = open
  if (open) {
    workspacePopoverEpoch.value += 1
    syncWorkspacePopoverLayout()
  } else {
    workspacePopoverSpace.value = 0
  }
  if (open && !workspaces.value.length) {
    void loadWorkspaces(false)
  }
}

/** 面板按实际高度预留空间，避免固定 356px 在短面板下留下大块空白。 */
function syncWorkspacePopoverLayout() {
  void nextTick(() => {
    if (!workspacePopoverOpen.value) return
    const height = workspacePopoverCard.value?.offsetHeight || 0
    workspacePopoverSpace.value = height ? height + 12 : 0
    void nextTick(() => workspacePopoverRef.value?.syncPosition())
  })
}

watch([workspacePopoverOpen, loadingWorkspaces, () => workspaces.value.length], () => {
  if (workspacePopoverOpen.value) syncWorkspacePopoverLayout()
})

function handleSelectWorkspace(ws: { id: string; name: string } | null) {
  if (props.sessionId) {
    workspacePopoverOpen.value = false
    return
  }
  workspaceChoice++
  if (!ws) {
    draftWorkspaceId.value = null
    draftWorkspaceName.value = ''
    try { localStorage.removeItem(`last-workspace:${auth.user?.id}`) } catch { /* 忽略 */ }
    workspacePopoverOpen.value = false
    return
  }
  draftWorkspaceId.value = ws.id
  draftWorkspaceName.value = ws.name
  try { localStorage.setItem(`last-workspace:${auth.user?.id}`, ws.id) } catch { /* 忽略 */ }
  workspacePopoverOpen.value = false
}

async function handleCreateWorkspace() {
  const name = newWorkspaceName.value.trim()
  if (!name || creatingWorkspace.value || props.sessionId) return
  if (isWorkspaceNameTooLong(name)) {
    message.warning(`工作区名称最多 ${WORKSPACE_NAME_MAX} 个字符`)
    return
  }
  const source = draft.value
  const epoch = workspaceEpoch
  const choice = ++workspaceChoice
  const canBind = () => epoch === workspaceEpoch && choice === workspaceChoice
    && !props.sessionId && source === props.store.drafts.draft && !source.submitting && !source.pending
  creatingWorkspace.value = true
  try {
    const created = await api.workspaces.create(name)
    if (epoch !== workspaceEpoch) return
    const newWs = { id: String(created.id), name: String(created.name) }
    workspaces.value.unshift(newWs)
    // 创建操作本身已完成，只有仍在原草稿且没有另外选择时才绑定并写入偏好。
    if (!canBind()) return
    handleSelectWorkspace(newWs)
    newWorkspaceName.value = ''
    message.success('工作区已创建并选中')
  } catch (err: unknown) {
    if (canBind()) message.error(getErrorMessage(err, '创建工作区失败'))
  } finally {
    if (epoch === workspaceEpoch) creatingWorkspace.value = false
  }
}

const runtimeOpen = ref(false), error = ref(''), effort = ref<Effort | null>(null)
const ui = ref<LoopUi | null>(null), selectedProfileId = ref(''), selectedAgentId = ref(''), shown = ref(80), attachments = ref<Record<string, AttachmentReference[]>>({})
/** 历史附件元数据控制器：按 file_id 缓存并复用请求，瞬时失败退避重试，404 不再重试。 */
const attachmentHydration = createAttachmentHydration({
  load: async (fileId, signal) => {
    const { data } = await http.get(`/api/files/${encodeURIComponent(fileId)}`, { signal })
    return {
      file_id: fileId,
      filename: data.filename,
      size: data.size,
      content_type: data.content_type,
      content_url: `/api/files/${encodeURIComponent(fileId)}/content`,
    } as AttachmentReference
  },
  onRow: (rowKey, refs) => { attachments.value[rowKey] = refs },
})
const composer = ref<InstanceType<typeof AgentComposer>>(), scroller = ref<HTMLElement>(), chatShell = ref<HTMLElement>(), atBottom = ref(true)
defineExpose({ focus: () => composer.value?.focus() })
type ResizeEdge = 'left' | 'right'
const chatWidth = ref<number | null>(null), isResizing = ref(false), resizeEdge = ref<ResizeEdge | null>(null), hoverResizeEdge = ref<ResizeEdge | null>(null)
const resizeHandleOffsets = ref<Record<ResizeEdge, number>>({ left: 110, right: 110 })
const minimumChatWidth = 520
const chatWidthStorageKey = 'agent-loop:chat-shell-width:v3'
// 空闲连接重开时，先完成服务端授权与回放，再展示保留的历史正文。
const connectionState = computed(() => props.store.sessions[props.sessionId])
const state = computed(() => props.store.restoring.has(props.sessionId) ? undefined : connectionState.value), trace = computed(() => props.store.traces[props.sessionId])
const draft = computed(() => props.store.draft(props.sessionId || 'draft'))
const rows = computed(() => state.value ? conversationRows(state.value) : [])
const visibleRows = computed(() => rows.value.slice(-shown.value))
/** 只读取 task_plan.updated 的会话快照；工具调用草稿与失败结果不能改变抽屉。 */
const taskPlan = computed<TaskPlanDisplay | null>(() => state.value?.taskPlan || null)

/** 轮次分组与首条判定抽离到 workspaceDerived（纯函数可单测）；此处仅保留 computed 缓存。 */
const firstAssistantKeyByTurn = computed<Map<string, string>>(() => assistantKeysByTurn(rows.value))

/** 绑定范围来自会话元数据，成功文件路径来自持久工具回执。 */
function filesForRow(row: LoopRecord) {
  return writtenFiles(rows.value, row, props.session?.workspace_id, props.session?.scope_path)
}

function isFirstAssistantInTurn(row: LoopRecord): boolean {
  return firstAssistantInTurn(row, firstAssistantKeyByTurn.value)
}

const busy = computed(() => !!state.value?.activeTurn)
/** 草稿协议档可独立于平台默认项选择；后端在提交时再次校验。 */
const selectedProfile = computed<LoopProfile | null>(() => pickProfile(ui.value, selectedProfileId.value))
/** 草稿专家可独立选择；后端按会话最近一轮记忆并在提交时复核（未知 ID 回落默认专家）。 */
const agentMissing = computed(() => !!draft.value.needsAgentChoice || (!!ui.value && !!selectedAgentId.value
  && !ui.value.agents?.some(item => item.id === selectedAgentId.value)))
const selectedAgent = computed<LoopAgent | null>(() => agentMissing.value ? null : pickAgent(ui.value, selectedAgentId.value))
const notice = computed(() => connectionState.value?.error
  || (agentMissing.value ? '所选专家已不可用，请重新选择专家后发送' : draft.value.sendError || error.value))
const ready = computed(() => !agentMissing.value && !!selectedProfile.value && !!effort.value && (props.sessionId ? !!state.value?.ready : !!ui.value?.enabled))
const canControl = computed(() => !!state.value?.controlled && !!ui.value?.permissions.interactions)
/** 同一会话只展示当前待处理的工具审批或补充问题，历史卡保留在事实流而不占聊天高度。 */
const activeInteractionDrawer = computed<InteractionRecord | null>(() => {
  const pending = Object.values(state.value?.interactions || {})
    .filter(interaction => !interaction.resolved && (interaction.kind === 'approval' || interaction.kind === 'question'))
    .sort((left, right) => left.first_cursor - right.first_cursor)
  return pending[0] || null
})
const summary = computed(() => latestRequestSummary(state.value?.attempts))
/** 上下文占用优先展示上游真实 prompt_tokens；缺失时才回退发送前估算。 */
const contextMeter = computed(() => contextMeterFrom(state.value?.attempts))
/** 仅聚合已提交的上游 usage；缺字段代表上游未返回，不能当作零或自行估算。 */
const conversationMetrics = computed<ConversationMetrics>(() => conversationMetricsFrom(state.value?.attempts, state.value?.summaryUsage))
const tasks = computed(() => Object.values(state.value?.tasks || {}))
/** 从脱敏参数/结果解析 task_id，再关联实时 Worker 事实，不能靠工具名称猜测任务。 */
function taskForTool(tool: ToolRun): LoopRecord | null {
  return taskForToolRow(tool, state.value?.tasks)
}
const quarantined = computed(() => Object.values(state.value?.executions || {}).filter(e => e.event === 'execution.quarantined'))
/** finishLabels / phaseLabels / status 文案与 workspaceDerived 同源（模板与状态条共用）。 */
const status = computed(() => phaseStatusText(state.value))
const prompts = [
  { kind: 'cases', title: '生成测试用例', description: '将需求文档转成用例草稿', text: '根据需求文档生成测试用例草稿', icon: 'M9 3h6v4H9z M9 5H6a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7a2 2 0 0 0-2-2h-3 M8.5 14l2.5 2.5 5-5' },
  { kind: 'files', title: '查看工作区', description: '梳理文件内容和处理建议', text: '查看工作区文件，说明可以如何处理', icon: 'M3 6a2 2 0 0 1 2-2h5l2 3h7a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z M3 10h18' },
  { kind: 'search', title: '查找资料', description: '查找答案并列出参考来源', text: '查询资料并给出可核对的来源', icon: 'M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0z M15 15l6 6 M7 9h6 M7 12h3' },
]
const chatShellStyle = computed(() => chatWidth.value ? { width: `${chatWidth.value}px` } : undefined)
const maximumChatWidth = computed(() => Math.max(minimumChatWidth, (chatShell.value?.parentElement?.clientWidth || minimumChatWidth + 48) - 48))
const renderedChatWidth = computed(() => chatWidth.value || chatShell.value?.getBoundingClientRect().width || minimumChatWidth)
let resizeStartX = 0, resizeStartWidth = 0
const resizeHandleHeight = 100
/** 合并重复能力读取，首次加载即时执行；后台刷新保留当前有效配置。 */
const uiRefresh = createAgentUiRefresh(
  async (sid, signal) => {
    const { data } = await http.get<LoopUi>(sid ? `/api/sessions/${sid}/agent-ui` : '/api/sessions/agent-ui', { signal })
    return data
  },
  data => {
    const refreshing = !!ui.value
    ui.value = data
    const savedProfileId = localPreference('agent-profile')
    const profile = data.profiles.find(item => item.id === selectedProfileId.value)
      || data.profiles.find(item => item.id === savedProfileId)
      || data.profile
      || null
    selectedProfileId.value = profile?.id || ''
    restoreEffort(profile)
    // 专家优先沿用会话记忆（data.agent 由后端按最近一轮解析），草稿回落本地偏好与默认专家。
    const savedAgentId = localPreference('agent-expert')
    const agentList = data.agents || []
    // 等待建会或订阅时，目录可能先于下一次页面切换刷新。只标记本次原稿，切到 B 不能影响 A。
    const source = draft.value
    const input = source.sentInput
    if (source.submitting && !source.pending && input?.agentId && !agentList.some(item => item.id === input.agentId)) {
      input.agentInvalidated = true
      source.needsAgentChoice = true
    }
    const agent = agentList.find(item => item.id === selectedAgentId.value)
      || agentList.find(item => item.id === data.agent)
      || agentList.find(item => item.id === savedAgentId)
      || agentList.find(item => item.default)
      || null
    // 同一会话刷新时已选专家被下架，不能悄悄替用户改用默认助手。
    if (!refreshing || !selectedAgentId.value) selectedAgentId.value = agent?.id || ''
    if (!data.permissions.reasoning && state.value) { for (const a of Object.values(state.value.attempts)) { a.reasoning = ''; delete a.reasoning_preview }; for (const event of state.value.facts) delete event.data.reasoning_preview }
    if (trace.value) {
      trace.value.denied = !data.permissions.trace
      if (!data.permissions.trace) { trace.value.events = []; trace.value.seen.clear(); trace.value.seq = -1; trace.value.catalog = null }
    }
    if (!data.permissions.interactions && state.value) for (const i of Object.values(state.value.interactions)) { delete i.nonce; delete i.spec_hash; i.restricted = true }
  },
  () => {
    // 后台刷新失败时保留已加载的 ui，避免发送/模型选择被临时清空；
    // 只有首次加载失败才展示整块错误态。
    if (!ui.value) error.value = '读取会话能力失败，请确认权限和服务状态'
  },
)
function refreshUi() { if (!auth.user) return Promise.resolve(); return uiRefresh.refresh(auth.user.id, props.sessionId) }
function refreshUiOnFocus() { return uiRefresh.refresh(auth.user?.id || '', props.sessionId, true) }
/** 本地偏好只保存协议档 ID 和思考档位，不保存 API 端点、凭据或服务端配置。 */
function localPreference(key: string) { try { return localStorage.getItem(preferenceKey(key, auth.user?.id)) } catch { return null } }
let effortProfileKey = ''
function restoreEffort(profile: LoopProfile | null) {
  if (!profile) { effort.value = null; return }
  let saved: string | null = null
  try { saved = localStorage.getItem(effortPreferenceKey(profile, auth.user?.id)) } catch { /* 隐私模式下保留内存偏好。 */ }
  // 首次切到另一个供应商使用该模型默认值，避免普通模型的 off 覆盖 Claude 默认开启。
  const key = effortPreferenceKey(profile, auth.user?.id)
  const previous = saved || (effortProfileKey === key ? effort.value : null)
  effortProfileKey = key
  effort.value = previous && profile.allowed_efforts.includes(previous as Effort) ? previous as Effort : profile.default_effort
  if (previous && previous !== effort.value) error.value = '当前协议档不支持原思考档位，已恢复默认值'
}
function setEffort(value: Effort) {
  effort.value = value
  const profile = selectedProfile.value
  if (profile) try { localStorage.setItem(effortPreferenceKey(profile, auth.user?.id), value) } catch { /* 本地存储不可用不影响发送。 */ }
}
/** 切换只影响下一轮；已经发出的 attempt 永远读取其持久 request_summary。 */
function selectProfile(id: string) {
  const profile = ui.value?.profiles.find(item => item.id === id)
  if (!profile) return
  selectedProfileId.value = profile.id
  try { localStorage.setItem(`agent-profile:${auth.user?.id}`, profile.id) } catch { /* 本地存储不可用不影响发送。 */ }
  restoreEffort(profile)
}
/** 专家切换同样只影响下一轮；会话内选择由后端按最近一轮记忆，本地仅作草稿偏好。 */
function selectAgent(id: string) {
  const agent = ui.value?.agents.find(item => item.id === id)
  if (!agent) return
  delete draft.value.needsAgentChoice
  selectedAgentId.value = agent.id
  try { localStorage.setItem(`agent-expert:${auth.user?.id}`, agent.id) } catch { /* 本地存储不可用不影响发送。 */ }
}
watch([() => props.sessionId, () => auth.user?.id], ([newSid, userId], [, previousUserId]) => {
  workspaceChoice++
  workspacePopoverOpen.value = false
  if (previousUserId && previousUserId !== userId) {
    workspaceEpoch++
    loadingWorkspaces.value = creatingWorkspace.value = false
    workspaces.value = []
    draftWorkspaceId.value = null
    draftWorkspaceName.value = newWorkspaceName.value = workspaceLoadError.value = ''
    selectedAgentId.value = selectedProfileId.value = ''
  }
  ui.value = null
  error.value = ''
  attachmentHydration.reset()
  attachments.value = {}
  shown.value = 80
  tab.value = 'chat'
  props.store.focus(newSid, props.session?.active_task?.id)
  // 退出登录时身份已清空：不再发起会话能力与工作区请求，避免登出瞬间的 401 噪声。
  if (!auth.user) return
  void refreshUi()
  if (!newSid) void loadWorkspaces(true)
}, { immediate: true })
// 轨迹订阅属于当前可见面板；切会话/卸载仅退订诊断，不关闭执行中的控制连接。
watch([tab, () => props.sessionId, () => ui.value?.permissions.trace], ([view, sid, permitted], _, cleanup) => {
  if (!sid || view !== 'trace' || !permitted) return
  const client = props.store.clients.get(sid)
  client?.trace(true, props.store.traces[sid]?.seq ?? -1)
  cleanup(() => client?.trace(false))
})
// 同时监听会话、身份、状态对象与游标：同游标切会话或重挂会重新水合，immediate 覆盖首次挂载。
watch([() => props.sessionId, () => auth.user?.id, state, () => state.value?.cursor], () => {
  if (atBottom.value) void nextTick(scrollBottom)
  // 退出登录时前一个 watch 已 reset 并清空附件缓存；不得用当前 rows 重新请求历史附件。
  if (!auth.user) return
  void hydrateAttachments()
}, { immediate: true })
const refreshTimer = setInterval(() => { if (document.visibilityState === 'visible') void refreshUi() }, 30000)
window.addEventListener('focus', refreshUiOnFocus)
try {
  const savedWidth = Number(localStorage.getItem(chatWidthStorageKey))
  if (Number.isFinite(savedWidth) && savedWidth >= minimumChatWidth) chatWidth.value = savedWidth
} catch { /* 本地存储不可用时使用默认宽度。 */ }
onBeforeUnmount(() => {
  workspaceEpoch++
  uiRefresh.cancel()
  attachmentHydration.reset()
  props.store.focus('')
  clearInterval(refreshTimer)
  window.removeEventListener('focus', refreshUiOnFocus)
  finishContentResize()
})
function interactions(row: LoopRecord) { return Object.values(state.value?.interactions || {}).filter(i => identity({session_id:props.sessionId,correlation:i.correlation},true) === row.key) }
/** 即使附件尚未上传成功，也不能把示例与原附件混在一起。纯空白可能是用户保留的缩进。 */
const promptGuard = computed(() => {
  const { files, content } = draft.value
  if (files.some(file => !file.removed)) return '已有附件，请先处理附件后再使用快捷提示'
  if (content && !content.trim()) return '已有输入，请先编辑或清空后再使用快捷提示'
  return ''
})

/** 空稿填入，已有纯文字仍按原方式另起一行追加，连点不重复。 */
function fill(text: string) {
  const current = draft.value
  if (current.submitting || current.pending) return
  const before = current.content
  if (promptGuard.value) message.info(promptGuard.value)
  else if (!before) current.content = text
  else if (!before.split('\n').some(line => line.trim() === text)) {
    current.content = before + (before.endsWith('\n') ? '' : '\n') + text
  }
  composer.value?.focus()
}
function trackScroll() { const el=scroller.value; if(el) atBottom.value=el.scrollHeight-el.scrollTop-el.clientHeight<100 }
function scrollBottom() { const el=scroller.value; if(el) el.scrollTop=el.scrollHeight; atBottom.value=true }
/** 将固定高度的边缘阴影线定位到鼠标所在的纵向位置。 */
function updateResizeHandleOffset(edge: ResizeEdge, event: PointerEvent) {
  const rect = chatShell.value?.getBoundingClientRect()
  if (!rect) return
  resizeHandleOffsets.value[edge] = Math.min(Math.max(0, event.clientY - rect.top - resizeHandleHeight / 2), Math.max(0, rect.height - resizeHandleHeight))
}
/** 仅当鼠标进入左右边缘命中区时，显示随鼠标纵向移动的细玻璃阴影线。 */
function previewContentResize(edge: ResizeEdge, event: PointerEvent) {
  if (event.pointerType === 'touch' || isResizing.value) return
  hoverResizeEdge.value = edge
  updateResizeHandleOffset(edge, event)
}
function moveContentResizePreview(edge: ResizeEdge, event: PointerEvent) {
  if (event.pointerType === 'touch' || isResizing.value || hoverResizeEdge.value !== edge) return
  updateResizeHandleOffset(edge, event)
}
function hideContentResizePreview(edge: ResizeEdge) {
  if (!isResizing.value && hoverResizeEdge.value === edge) hoverResizeEdge.value = null
}
function resizeHandleStyle(edge: ResizeEdge) { return { top: `${resizeHandleOffsets.value[edge]}px` } }
/** 两侧边缘都可拖拽；外扩和内收只改变宽度，壳层始终保持页面居中。 */
function beginContentResize(event: PointerEvent, edge: ResizeEdge) {
  if (event.pointerType === 'touch' || !chatShell.value) return
  event.preventDefault()
  resizeEdge.value = edge
  hoverResizeEdge.value = edge
  updateResizeHandleOffset(edge, event)
  resizeStartX = event.clientX
  resizeStartWidth = chatShell.value.getBoundingClientRect().width
  chatWidth.value = resizeStartWidth
  isResizing.value = true
  window.addEventListener('pointermove', resizeContent)
  window.addEventListener('pointerup', finishContentResize, { once: true })
}
function resizeContent(event: PointerEvent) {
  const upper = maximumChatWidth.value
  const direction = resizeEdge.value === 'right' ? 1 : -1
  chatWidth.value = Math.min(upper, Math.max(minimumChatWidth, resizeStartWidth + direction * (event.clientX - resizeStartX)))
  if (resizeEdge.value) updateResizeHandleOffset(resizeEdge.value, event)
}
function finishContentResize() {
  if (!isResizing.value) return
  isResizing.value = false
  resizeEdge.value = null
  hoverResizeEdge.value = null
  window.removeEventListener('pointermove', resizeContent)
  try { if (chatWidth.value) localStorage.setItem(chatWidthStorageKey, String(Math.round(chatWidth.value))) } catch { /* 本地存储失败不影响本次调整。 */ }
}
/** 键盘用户可用方向键从当前侧边缘放大或缩小居中的共享壳层。 */
function adjustContentWidthByKey(event: KeyboardEvent, edge: ResizeEdge) {
  if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return
  event.preventDefault()
  const outward = (edge === 'left' && event.key === 'ArrowLeft') || (edge === 'right' && event.key === 'ArrowRight')
  chatWidth.value = Math.min(maximumChatWidth.value, Math.max(minimumChatWidth, renderedChatWidth.value + (outward ? 24 : -24)))
  try { localStorage.setItem(chatWidthStorageKey, String(Math.round(chatWidth.value))) } catch { /* 本地存储失败不影响本次调整。 */ }
}
/** 使用兼容复制方案，HTTP 或受限浏览器仍可复制已生成回答。 */
async function copy(text: string) {
  if (!text) return
  if (await copyText(text)) {
    message.success('已复制回答到剪贴板')
  } else {
    error.value = '复制失败，请检查浏览器剪贴板权限'
  }
}
function formatSpeed(value: number | null): string {
  return value === null ? '—' : `${formatTokens(value)}/s`
}
function formatRate(value: number | null): string {
  return value === null ? '—' : `${value.toFixed(value >= 10 ? 0 : 1)}%`
}
/** formatTokens / formatDuration 与 turnSummary 同源（顶部导入），消除双份实现。 */
function formatTimestamp(value?: string): string {
  if (!value) return ''
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return ''
  return new Intl.DateTimeFormat('zh-CN', { year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false }).format(date)
}
/** 引用只写入下一轮草稿，供模型参考；不会伪造为服务端持久记忆。 */
function quoteMemory(text: string) {
  if (!text) return
  const quote = `[引用对话记忆]\n${text}\n[/引用对话记忆]`
  draft.value.content = draft.value.content.trim() ? `${draft.value.content}\n\n${quote}` : quote
  composer.value?.focus()
  message.success('已引用到输入框')
}
function originalUserMessage(row: LoopRecord): LoopRecord | undefined {
  return rows.value.filter(item => item.role === 'user').reverse().find(item =>
    (row.correlation.turn_id && item.correlation.turn_id === row.correlation.turn_id)
    || (row.correlation.turn !== undefined && item.correlation.turn === row.correlation.turn),
  )
}
/** 重新生成复用该回答所属的原用户内容与附件引用，仍走新的幂等提交命令。 */
function regenerate(row: LoopRecord) {
  const source = originalUserMessage(row)
  if (!source?.content) { error.value = '未找到可重新生成的原始对话'; return }
  const refs = Array.isArray(source.attachment_refs) ? source.attachment_refs.map(item => typeof item === 'string' ? item : item?.file_id).filter((item): item is string => typeof item === 'string') : []
  void submit({ content: String(source.content), attachmentRefs: refs })
}

/** 每轮对话聚合后的操作与统计信息，仅在轮次到达结尾时挂载在轮次最后一行展示。 */
const turnSummaryByLastRowKey = computed<Map<string, TurnSummary>>(() =>
  calculateTurnSummaries(rows.value, {
    activeTurnId: state.value?.activeTurn,
    isBusy: busy.value,
    sessionId: props.sessionId,
    summaryUsage: state.value?.summaryUsage,
  }),
)

/** 服务端仅将工具调用身份公开为持久字段；页面按此边界分离 ReAct 过程和最终总结。 */
const summaryAssistantRowKeys = computed<Set<string>>(() =>
  new Set([...turnSummaryByLastRowKey.value.values()].map(summary => summary.summaryRow.key))
)

/** 将本轮完成的媒体工具结果放到总结消息之前，保持过程卡只呈现调用事实。 */
const mediaPreviewsBySummaryRowKey = computed<Map<string, MediaPreview[]>>(() => {
  const previewsBySummary = new Map<string, MediaPreview[]>()
  const toolsByTurn = new Map<string, ToolRun[]>()
  for (const row of rows.value) {
    if (!('status' in row && 'name' in row)) continue
    const tool = row as ToolRun
    const turnKey = getTurnIdentifier(tool)
    const tools = toolsByTurn.get(turnKey) || []
    tools.push(tool)
    toolsByTurn.set(turnKey, tools)
  }
  for (const summary of turnSummaryByLastRowKey.value.values()) {
    const previews = mediaPreviewsFor(toolsByTurn.get(summary.turnKey) || [])
    if (previews.length) previewsBySummary.set(summary.summaryRow.key, previews)
  }
  return previewsBySummary
})

function mediaPreviewsForSummary(rowKey: string): MediaPreview[] {
  return mediaPreviewsBySummaryRowKey.value.get(rowKey) || []
}

function isSummaryAssistantRow(row: LoopRecord): boolean {
  return row.role !== 'user' && !('status' in row && 'name' in row) && summaryAssistantRowKeys.value.has(row.key)
}

function isProcessAssistantRow(row: LoopRecord): boolean {
  return row.role !== 'user' && !('status' in row && 'name' in row) && !isSummaryAssistantRow(row)
}

function formatSessionTitle(rawText: string): string {
  if (!rawText) return '新会话'
  let cleaned = rawText.trim()
  // 剥除 [引用对话记忆] ... [/引用对话记忆]
  cleaned = cleaned.replace(/\[引用对话记忆\][\s\S]*?\[\/引用对话记忆\]/g, '').trim()
  // 剥除其他 [引用...] 标签
  cleaned = cleaned.replace(/^\[[^\]]+\]\s*/g, '').trim()
  // 剥除 markdown 标题符 # 或列表符 * -
  cleaned = cleaned.replace(/^[#*\-\s]+/g, '').trim()
  // 压缩连续空白
  cleaned = cleaned.replace(/\s+/g, ' ')
  // 剥离首尾引号
  cleaned = cleaned.replace(/^["'“”‘’]+|["'“”‘’]+$/g, '')
  if (!cleaned) return '新会话'
  return cleaned.slice(0, 24)
}

const lengthError = '消息过长，请拆分后再发送。正文最多 60,000 个字符，含附件引用的完整命令最多 65,536 字节。'

/** 首次建会会切换能力目录。发送前冻结本轮正文、附件、档位与专家，后续选择只对下一轮生效。 */
async function submit(override?: { content: string; attachmentRefs: string[] }) {
  if (!ready.value || busy.value || draft.value.submitting || draft.value.pending) return
  const source = draft.value, selectedEffort = effort.value, profile = selectedProfile.value
  const owner = auth.user?.id
  if (!owner || !selectedEffort || !profile) return
  let sid = props.sessionId
  const ownsDraft = () => auth.user?.id === owner && props.store.drafts[sid || 'draft'] === source
  delete source.unsent
  delete source.sentInput
  delete source.sendError
  error.value = ''
  if (state.value) state.value.error = ''
  try {
    const content = override?.content ?? source.content
    const files = override ? [] : source.files.filter(file => !file.removed && file.id)
    const refs = override?.attachmentRefs ?? files.map(file => file.id!)
    if (refs.length > MAX_ATTACHMENT_REFS) {
      source.sendError = `一次最多发送 ${MAX_ATTACHMENT_REFS} 个附件，请移除多余附件后再发送`
      return
    }
    const command = createLoopCommand(sid, 'turn.submit', {
      client_message_id: createRequestId(), content, attachment_refs: refs,
      profile_id: profile.id, reasoning_effort: selectedEffort, agent_id: selectedAgent.value?.id,
    })
    // 新建时只缺真实会话 ID。即使留空也超限的消息不取票、不建会。
    if (encodeLoopCommand(command) === null) {
      source.sendError = lengthError
      return
    }
    source.submitting = true
    // 重新生成使用历史消息，不消耗输入框中的同名文字或文件。
    source.sentInput = { edited: !!override, fileKeys: files.map(file => file.key), agentId: command.data.agent_id }
    // 短票与 REST 建会没有依赖关系，先并行领取可缩短新会话的首次发送等待。
    if (!sid) {
      const preparedTicket = api.auth.getWsTicket().then(({ ticket }) => ticket)
      // 建会失败时仍消费此 Promise 的拒绝，避免后台短票请求产生未处理异常。
      void preparedTicket.catch(()=>undefined)
      const initialTitle = formatSessionTitle(content)
      sid = await props.createSession(source, activeWorkspaceId.value || undefined, preparedTicket, sessionTier.value || undefined, initialTitle)
      if (!ownsDraft()) return
      command.session_id = sid
      if (encodeLoopCommand(command) === null) {
        source.submitting = false
        delete source.sentInput
        source.sendError = lengthError
        return
      }
    } else if (props.session && (!props.session.title || props.session.title === '新会话')) {
      const newTitle = formatSessionTitle(content)
      if (newTitle && newTitle !== '新会话') {
        // 会话列表归父页面所有：通知父页面更新标题，组件不直接改写传入的会话对象。
        emit('session-title', sid, newTitle)
        void api.sessions.updateTitle(sid, newTitle).catch(() => {})
      }
    }
    if (!ownsDraft()) return
    const client = props.store.clients.get(sid)
    if (!client) throw new Error('会话连接已失效')
    source.unsent = command
    // 只有首次订阅完成后才发送；超时取消等待，不能在以后重连时偷偷补发。
    const readyOrInvalidated = () => source.sentInput?.agentInvalidated || props.store.sessions[sid]?.ready
    if (!readyOrInvalidated()) await new Promise<void>((resolve, reject) => {
      const unwatch = watch(readyOrInvalidated, ok => {
        if (ok === false) return
        clearTimeout(timer)
        unwatch()
        if (ok) resolve()
        else reject(new Error('会话已关闭'))
      })
      const timer = setTimeout(() => { unwatch(); reject(new Error('连接超时')) }, 15000)
    })
    if (!ownsDraft()) return
    // 新选的专家只能用于下次主动发送。建会成功也不能恢复已经失效的旧选择。
    if (source.sentInput?.agentInvalidated) {
      source.submitting = false
      delete source.unsent
      delete source.sentInput
      if (!source.needsAgentChoice) source.sendError = '原专家已不可用，已保留草稿，请重新发送'
      return
    }
    if (props.store.clients.get(sid) !== client || !props.store.sessions[sid]?.ready) throw new Error('连接中断')
    props.store.send(sid, command)
  } catch (exc) {
    if (!ownsDraft()) return
    source.submitting = false
    if (!source.unsent && !source.pending) delete source.sentInput
    source.sendError = exc instanceof ApiError ? `${exc.message}，草稿已保留`
      : source.unsent ? '消息尚未确认发送，草稿已保留。连接恢复后可修改再发，或使用原请求 ID 重发'
      : '无法创建或发送会话，草稿已保留'
  }
}
/** 只重发原请求。用户改动输入或切换专家不会改变已经冻结的命令。 */
function retry() {
  const source = draft.value
  const command = source.pending || source.unsent
  if (!command || source.submitting || !ready.value || !state.value?.ready || command.session_id !== props.sessionId) return
  if (encodeLoopCommand(command) === null) {
    // 历史超限帧不可能被服务端受理，不能把用户锁在原样重试里。
    delete source.pending
    delete source.unsent
    delete source.sentInput
    source.sendError = lengthError
    return
  }
  if (command.type === 'turn.submit') {
    const { agent_id, profile_id, reasoning_effort } = command.data
    const profile = ui.value?.profiles.find(item => item.id === profile_id)
    if ((agent_id && !ui.value?.agents?.some(item => item.id === agent_id))
      || !profile?.allowed_efforts.includes(reasoning_effort)) {
      source.sendError = '原请求的专家、模型或思考档位已不可用，请先核对原会话'
      return
    }
  } else {
    const item = source.pendingInteraction && state.value.interactions[source.pendingInteraction]
    if (!item || !canControl.value || item.resolved || item.restricted || item.nonce !== command.data.nonce
      || (item.expires_at && item.expires_at * 1000 <= Date.now())) {
      source.sendError = '原交互已失效或无权重试，请先核对原会话'
      return
    }
  }
  error.value = ''
  state.value.error = ''
  props.store.send(props.sessionId, command)
}
function stop() { if(!canControl.value || !state.value?.activeTurn) return; const client=props.store.clients.get(props.sessionId)!; const command=client.command('turn.cancel',{turn_id:state.value.activeTurn}); if(client.send(command)) { state.value.cancelling=true; draft.value.cancelRequestId=command.request_id } }
function respond(interaction: InteractionRecord, values: Data) {
  if (!canControl.value || !state.value?.ready || interaction.submitting || draft.value.pending || draft.value.submitting) return
  const c=interaction.correlation
  const data={interaction_id:interaction.interaction_id,turn_id:c.turn_id,turn:c.turn,attempt_id:c.attempt_id,call_id:c.call_id,nonce:interaction.nonce,...values,...(interaction.kind==='task_confirmation'?{spec_hash:interaction.spec_hash}:{})}
  const client=props.store.clients.get(props.sessionId)!, command=client.command(`${interaction.kind}.respond`,data)
  if (encodeLoopCommand(command) === null) {
    error.value = '回复过长，请缩短后再提交'
    return
  }
  error.value = ''
  state.value.error = ''
  interaction.submitting = true
  draft.value.pendingInteraction = interaction.key
  props.store.send(props.sessionId, command)
}
/** 历史附件元数据交给控制器按 file_id 缓存、复用与退避重试；成功项先显示，404 不再重试。 */
function hydrateAttachments() {
  const historyRows: AttachmentRowRefs[] = []
  for (const row of rows.value) {
    if (row.role !== 'user' || !row.attachment_refs?.length) continue
    const rawRefs: unknown[] = Array.isArray(row.attachment_refs) ? row.attachment_refs : []
    const fileIds = rawRefs
      .map(item => (typeof item === 'string' ? item : (item as { file_id?: unknown } | null)?.file_id))
      .filter((id): id is string => typeof id === 'string' && id.length > 0)
    if (fileIds.length) historyRows.push({ key: row.key, fileIds })
  }
  return attachmentHydration.hydrate(historyRows)
}
</script>
// 跨组件共享的 .loop-control / .loop-primary / 焦点环已迁至
// styles/components/agent-loop.css（由 main.ts 全局引入），本组件不再保留全局样式块。
<style scoped>
/* 对话与轨迹工作区 */
.generated-files {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin: 12px 0;
}
.generated-files a {
  padding: 5px 12px;
  border: 1px solid var(--primary-border);
  border-radius: var(--radius-pill);
  background: var(--primary-weak);
  color: var(--accent-ai);
  font-size: var(--font-size-sm);
  text-decoration: none;
  overflow-wrap: anywhere;
  transition: background-color var(--t-fast) var(--ease-out);
}
.generated-files a:hover {
  background: var(--primary-weak-hover);
}

.loop-workspace {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-height: 0;
  min-width: 0;
  background: transparent;
}

/* 对话与轨迹共享清晰的下划线选中态。 */
.loop-tabs {
  --line: var(--border-subtle);
  --text: var(--text-primary);
  --subtle: var(--text-tertiary);
  --accent: var(--accent-ai);
  display: flex;
  min-height: 40px;
  align-items: end;
  gap: 20px;
  border-bottom: 1px solid var(--line);
  padding: 0 24px;
  background: var(--glass-bg);
  -webkit-backdrop-filter: blur(20px) saturate(165%);
  backdrop-filter: blur(20px) saturate(165%);
}
[data-theme='dark'] .loop-tabs {
  --line: var(--border-subtle);
  --text: var(--text-primary);
  --subtle: var(--text-secondary);
  --accent: var(--accent-ai);
  background: transparent;
}
.loop-tabs .workspace-tab {
  position: relative;
  min-height: 40px;
  border: 0;
  background: transparent;
  padding: 0 2px;
  color: var(--subtle);
  font-size: var(--font-size-sm);
  font-weight: 500;
  cursor: pointer;
  transition: color var(--t-fast) var(--ease-out);
}
.loop-tabs .workspace-tab::after {
  position: absolute;
  right: 0;
  bottom: -1px;
  left: 0;
  height: 2px;
  content: '';
  border-radius: 2px 2px 0 0;
  background: transparent;
  transition: background-color var(--t-fast) var(--ease-out);
}
.loop-tabs .workspace-tab:hover:not(:disabled) {
  color: var(--text);
}
.loop-tabs .workspace-tab.active {
  color: var(--accent);
  font-weight: 650;
}
.loop-tabs .workspace-tab.active::after {
  background: linear-gradient(90deg, var(--beam-c1), var(--beam-c2), var(--beam-c3));
}
.loop-tabs .workspace-tab:disabled {
  opacity: 0.45;
  cursor: default;
}
.trace-tab-count {
  display: inline-grid;
  min-width: 18px;
  height: 18px;
  place-items: center;
  border-radius: var(--radius-pill);
  background: var(--primary-weak);
  padding: 0 5px;
  color: var(--accent-ai);
  font-size: var(--font-size-xs);
  vertical-align: 1px;
  margin-left: 3px;
}

.loop-tabs-actions {
  margin-left: auto;
  align-self: center;
  display: inline-flex;
  align-items: center;
  gap: 10px;
}
.loop-tabs-actions .loop-status {
  margin: 0;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: var(--font-size-sm);
  color: var(--text-secondary);
}
.loop-status i {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--text-tertiary);
}
.loop-status .running {
  background: var(--c-success);
  animation: pulse 1.5s ease-in-out infinite;
}
.loop-runtime-btn {
  padding: 5px 10px;
  border: 1px solid transparent;
  border-radius: var(--radius-md);
  background: var(--glass-bg);
  color: var(--text-secondary);
  font-size: var(--font-size-sm);
  cursor: pointer;
  line-height: 1.4;
  transition: background-color var(--t-fast) var(--ease-out), border-color var(--t-fast) var(--ease-out), color var(--t-fast) var(--ease-out);
}
.loop-runtime-btn:hover {
  background: var(--bg-hover);
  border-color: var(--border-strong);
  color: var(--text-primary);
}

.loop-content {
  display: flex;
  flex: 1;
  min-height: 0;
  position: relative;
}
.loop-center {
  display: flex;
  flex-direction: column;
  flex: 1;
  min-width: 0;
  position: relative;
  min-height: 0;
}

/* 消息区与输入框共用同一宽度壳层，居中排布 */
.loop-chat-shell {
  position: relative;
  display: flex;
  flex: 1;
  flex-direction: column;
  min-height: 0;
  width: min(900px, calc(100% - 48px));
  max-width: calc(100% - 48px);
  min-width: 0;
  margin: 0 auto;
}
.loop-conversation {
  overflow: auto;
  flex: 1;
  padding: 24px 16px;
  scrollbar-gutter: stable;
}
.loop-composer-wrap {
  flex: 0 0 auto;
  width: 100%;
  max-width: none;
  margin: 0;
  padding: 12px 0 18px;
  box-sizing: border-box;
}
.loop-trace-composer {
  padding: 12px 24px 18px;
  max-width: 950px;
  width: 100%;
  margin: 0 auto;
}
.loop-chat-shell.has-interaction .loop-conversation {
  min-height: 96px;
  padding-bottom: 12px;
}
.loop-chat-shell.has-interaction .loop-composer-wrap {
  padding-top: 8px;
}
.loop-chat-shell.has-interaction .composer-top-bar,
.loop-trace-composer.has-interaction .composer-top-bar {
  display: none;
}
.composer-anchor {
  position: relative;
}
.composer-interaction-drawer {
  position: absolute;
  z-index: 20;
  right: 0;
  bottom: calc(100% + 12px);
  left: 0;
  margin: 0;
}
.composer-interaction-enter-active,
.composer-interaction-leave-active {
  overflow: hidden;
  transition: max-height 0.24s var(--ease-out), opacity 0.18s ease, transform 0.24s var(--ease-out);
}
.composer-interaction-enter-from,
.composer-interaction-leave-to {
  max-height: 0;
  opacity: 0;
  transform: translateY(12px);
}
.composer-interaction-enter-to,
.composer-interaction-leave-from {
  max-height: 520px;
  opacity: 1;
  transform: translateY(0);
}

/* 消息气泡与 ReAct 段落 */
.loop-message {
  margin: 0 0 22px;
  min-width: 0;
  overflow-wrap: anywhere;
  animation: loop-message-in 220ms var(--ease-out) both;
}
.loop-message header {
  display: flex;
  gap: 8px;
  align-items: center;
  font-size: var(--font-size-md);
  font-weight: 600;
  margin-bottom: 8px;
  color: var(--text-primary);
}
.loop-message header small {
  font-weight: 400;
  color: var(--text-tertiary);
}
.assistant-header {
  display: flex;
  align-items: center;
}
.assistant-identity {
  display: flex;
  min-width: 0;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.assistant-identity strong {
  font-weight: 650;
}
.assistant-identity time {
  color: var(--text-tertiary);
  font-size: var(--font-size-xs);
  font-weight: 400;
  font-variant-numeric: tabular-nums;
}
.loop-message.assistant.is-continuation {
  margin-top: 12px;
}
.loop-message.assistant.is-process {
  margin-bottom: 12px;
}
.loop-message.assistant.is-turn-summary {
  margin-top: 16px;
}
.loop-message.user {
  background: linear-gradient(135deg, var(--glass-bg-strong), var(--primary-weak));
  -webkit-backdrop-filter: blur(18px) saturate(160%);
  backdrop-filter: blur(18px) saturate(160%);
  border: 1px solid var(--glass-stroke);
  color: var(--text-primary);
  padding: 16px 20px;
  border-radius: 20px;
  box-shadow: var(--glass-shadow), inset 0 1px 0 var(--glass-rim-a);
}
.loop-message.user p {
  white-space: pre-wrap;
  margin: 0;
  line-height: 1.7;
  font-size: var(--font-size-chat);
}
.history-files {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}
.attempt-error {
  display: block;
  margin-top: 8px;
  color: var(--c-danger);
  line-height: 1.5;
}
.muted {
  color: var(--text-tertiary);
}

.turn-process-tool,
.turn-media-results,
.turn-end-toolbar {
  animation: loop-message-in 220ms var(--ease-out) both;
}
.turn-process-tool,
.turn-media-results {
  margin: 0 0 12px;
}
.turn-media-results > .turn-segment-label {
  margin: 0 0 2px;
}
.turn-media-results :deep(.media-preview) {
  margin: 8px 0 0;
}
.turn-process-tool > .turn-segment-label {
  margin: 0 0 6px;
}
.turn-segment-label {
  display: inline-flex;
  align-items: center;
  min-height: 22px;
  padding: 0 9px;
  border-radius: var(--radius-pill);
  font-size: var(--font-size-xs);
  font-weight: 550;
  line-height: 22px;
}
.turn-segment-label.process {
  color: var(--text-secondary);
  background: var(--bg-elevated);
  border: 1px solid var(--border-subtle);
}
.turn-segment-label.summary {
  color: var(--accent-ai);
  background: var(--primary-weak);
  border: 1px solid var(--primary-border);
}

/* 回合末尾操作与指标栏 */
.turn-end-toolbar {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-top: 4px;
  margin-bottom: 22px;
  padding: 0 4px;
  color: var(--text-tertiary);
  font-size: var(--font-size-xs);
  font-variant-numeric: tabular-nums;
  user-select: none;
}
.turn-end-actions {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}
.turn-end-actions .assistant-action {
  display: inline-grid;
  width: 28px;
  height: 28px;
  place-items: center;
  border: 0;
  border-radius: var(--radius-pill);
  background: transparent;
  color: var(--text-tertiary);
  padding: 0;
  cursor: pointer;
  transition: background-color var(--t-fast) var(--ease-out), color var(--t-fast) var(--ease-out);
}
.turn-end-actions .assistant-action:hover:not(:disabled) {
  background: var(--bg-hover);
  color: var(--text-primary);
}
.turn-end-actions .assistant-action:disabled {
  cursor: default;
  opacity: 0.35;
}
.turn-end-metrics {
  display: inline-flex;
  align-items: center;
  gap: 12px;
}
.turn-end-metric {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  color: var(--text-tertiary);
  font-size: var(--font-size-xs);
}

/* 右侧运行信息抽屉 & 状态提示 */
.loop-runtime {
  width: 248px;
  overflow: auto;
  padding: 18px;
  border-left: 1px solid var(--border-subtle);
  font-size: var(--font-size-sm);
  background: var(--glass-bg-strong);
  -webkit-backdrop-filter: blur(18px);
  backdrop-filter: blur(18px);
  color: var(--text-secondary);
}
.loop-runtime h3,
.loop-runtime h4 {
  color: var(--text-primary);
  margin: 0 0 10px;
}
.loop-runtime dd {
  margin: 4px 0 14px;
  color: var(--text-primary);
  overflow-wrap: anywhere;
}
.loop-runtime dt {
  color: var(--text-tertiary);
  font-size: var(--font-size-xs);
}
.runtime-close {
  float: right;
  border: 0;
  background: transparent;
  color: var(--text-secondary);
  cursor: pointer;
}
.runtime-close:hover {
  color: var(--text-primary);
}
.loop-notice {
  padding: 8px 16px;
  margin: 6px 14px;
  border-radius: 10px;
  background: var(--t-warning);
  color: var(--c-warning);
  font-size: var(--font-size-sm);
}
.loop-notice.error {
  background: var(--t-danger);
  color: var(--c-danger);
}
.loop-notice button,
.history-more {
  border: 0;
  background: transparent;
  color: inherit;
  text-decoration: underline;
  cursor: pointer;
}
.jump-bottom {
  position: absolute;
  bottom: 14px;
  right: 20px;
  border: 1px solid var(--border-subtle);
  background: var(--glass-bg-strong);
  -webkit-backdrop-filter: blur(16px);
  backdrop-filter: blur(16px);
  color: var(--text-primary);
  border-radius: var(--radius-pill);
  padding: 7px 15px;
  font-size: var(--font-size-sm);
  box-shadow: var(--shadow-md);
  cursor: pointer;
}

/* 短屏、放大字体和展开工作区选择器时，从顶部滚动，避免居中裁掉第一项。 */
.loop-chat-shell.is-empty {
  justify-content: safe center;
  padding: 24px 4px 44px;
  overflow-y: auto;
  container-type: inline-size;
}
.loop-center:has(.loop-chat-shell.is-empty) {
  background:
    radial-gradient(48% 46% at 27% 42%, color-mix(in srgb, var(--mesh-2) 46%, transparent), transparent 72%),
    radial-gradient(42% 42% at 78% 38%, color-mix(in srgb, var(--mesh-1) 30%, transparent), transparent 74%);
}
.loop-chat-shell.is-empty .loop-conversation.is-empty { display: none; }
.loop-chat-shell.is-empty .loop-composer-wrap { padding: 10px 0 16px; }
.loop-empty-hero {
  --mark-size: 52px;
  display: flex;
  flex-direction: column;
  align-items: center;
  flex: none;
  text-align: center;
  margin-bottom: 18px;
}
.empty-identity {
  position: relative;
  display: grid;
  place-items: center;
  width: 146px;
  height: 146px;
  margin-bottom: 2px;
}
.empty-thinking-orb {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
}
.empty-identity-mark {
  --mark-size: 44px;
  position: relative;
  z-index: 1;
  display: grid;
  place-items: center;
  width: 66px;
  height: 66px;
  border: 1px solid var(--glass-stroke);
  border-radius: 24px;
  background: var(--glass-fill-strong);
  box-shadow: var(--glass-shadow), inset 0 1px 0 var(--glass-rim-a);
  -webkit-backdrop-filter: blur(18px) saturate(170%);
  backdrop-filter: blur(18px) saturate(170%);
}
.hero-tagline {
  margin: 2px 0 8px;
  font-size: clamp(2rem, 4.8cqi, 3rem);
  font-weight: 300;
  letter-spacing: -0.03em;
  line-height: 1.18;
}
.hero-subline {
  font-size: var(--font-size-base);
  color: var(--text-secondary);
  line-height: 1.6;
}
.hero-subline span { display: inline-block; }
.loop-empty-prompts {
  display: grid;
  grid-template-columns: minmax(0, 1.12fr) minmax(0, 0.94fr) minmax(0, 0.94fr);
  flex: none;
  gap: 12px;
}
.empty-prompt-card {
  position: relative;
  isolation: isolate;
  display: grid;
  grid-template-columns: auto 1fr auto;
  align-items: center;
  gap: 8px 10px;
  padding: 15px 16px;
  border: 1px solid var(--glass-stroke);
  border-radius: var(--radius-lg);
  background: var(--glass-panel-fill);
  -webkit-backdrop-filter: blur(18px) saturate(165%);
  backdrop-filter: blur(18px) saturate(165%);
  color: var(--text-primary);
  text-align: left;
  box-shadow: var(--glass-shadow);
  transition: border-color var(--t-fast), box-shadow var(--t-fast), transform var(--t-fast) var(--ease-out);
}
.empty-prompt-card::before {
  content: '';
  position: absolute;
  inset: 0;
  z-index: -1;
  border-radius: inherit;
  pointer-events: none;
  background: linear-gradient(132deg, rgba(255, 255, 255, 0.26) 0%, transparent 42%);
}
.prompt-icon {
  display: grid;
  place-items: center;
  width: 32px;
  height: 32px;
  border-radius: var(--radius-md);
  color: var(--c-cases);
  background: var(--t-cases);
}
.prompt-icon.files { color: var(--c-datasets); background: var(--t-datasets); }
.prompt-icon.search { color: var(--c-reports); background: var(--t-reports); }
.prompt-title { font-weight: 600; font-size: var(--font-size-base); }
.prompt-text { grid-column: 1 / -1; font-size: var(--font-size-sm); color: var(--text-secondary); }
.prompt-arrow { color: var(--text-tertiary); }
.empty-prompt-card:hover {
  border-color: var(--primary-border);
  box-shadow: var(--glass-shadow-float);
  transform: translateY(-2px);
}
.empty-prompt-card:hover .prompt-arrow { color: var(--accent-ai); }

@container (max-width: 624px) {
  .loop-empty-prompts { grid-template-columns: 1fr; gap: 8px; }
  .empty-prompt-card { padding: 10px 12px; grid-template-columns: auto auto 1fr auto; }
  .prompt-text { grid-column: 3; grid-row: 1; text-align: right; }
  .loop-empty-hero { --mark-size: 44px; margin-bottom: 8px; }
  .empty-identity { width: 112px; height: 112px; }
  .empty-identity-mark { --mark-size: 36px; width: 54px; height: 54px; border-radius: 20px; }
}
@container (max-width: 420px) {
  .empty-prompt-card { grid-template-columns: auto 1fr auto; }
  .prompt-text { display: none; }
}

/* 拖拽式隐藏边缘调宽手柄 */
.loop-chat-shell.is-resizing {
  user-select: none;
  cursor: col-resize;
}
.loop-chat-shell.is-resizing * {
  user-select: none !important;
}
.loop-width-edge {
  position: absolute;
  z-index: 30;
  top: 0;
  bottom: 0;
  width: 28px;
  cursor: col-resize;
}
.loop-width-edge-left {
  left: -14px;
}
.loop-width-edge-right {
  right: -14px;
}
.loop-width-handle {
  position: absolute;
  left: 0;
  width: 28px;
  height: 100px;
  border: 0;
  border-radius: 0;
  background: transparent;
  cursor: col-resize;
  opacity: 0;
  touch-action: none;
  padding: 0;
  margin: 0;
  outline: none;
  transition: opacity 0.2s var(--ease-out);
  --resizer-rgb: 37, 34, 30;
  --resizer-alpha-core: 0.17;
  --resizer-alpha-mid: 0.12;
  --resizer-alpha-soft: 0.06;
  --resizer-alpha-tip: 0.02;
  --resizer-scale-x: 1;
}
.loop-width-handle.is-visible,
.loop-width-handle.is-active,
.loop-width-handle:focus-visible {
  opacity: 1;
}
.loop-width-handle:hover {
  --resizer-alpha-core: 0.32;
  --resizer-alpha-mid: 0.22;
  --resizer-alpha-soft: 0.1;
  --resizer-alpha-tip: 0.03;
  --resizer-scale-x: 1.25;
}
.loop-width-handle.is-active {
  --resizer-alpha-core: 0.48;
  --resizer-alpha-mid: 0.34;
  --resizer-alpha-soft: 0.16;
  --resizer-alpha-tip: 0.05;
  --resizer-scale-x: 1.35;
}
[data-theme='dark'] .loop-width-handle {
  --resizer-rgb: 241, 238, 232;
  --resizer-alpha-core: 0.22;
  --resizer-alpha-mid: 0.15;
  --resizer-alpha-soft: 0.07;
  --resizer-alpha-tip: 0.02;
}
[data-theme='dark'] .loop-width-handle:hover {
  --resizer-alpha-core: 0.38;
  --resizer-alpha-mid: 0.26;
  --resizer-alpha-soft: 0.12;
  --resizer-alpha-tip: 0.04;
}
[data-theme='dark'] .loop-width-handle.is-active {
  --resizer-alpha-core: 0.54;
  --resizer-alpha-mid: 0.38;
  --resizer-alpha-soft: 0.18;
  --resizer-alpha-tip: 0.06;
}
.loop-width-handle span {
  display: block;
  width: 2px;
  height: 100%;
  margin: auto;
  border-radius: 999px;
  background: linear-gradient(
    to bottom,
    rgba(var(--resizer-rgb), 0) 0%,
    rgba(var(--resizer-rgb), var(--resizer-alpha-tip)) 10%,
    rgba(var(--resizer-rgb), var(--resizer-alpha-soft)) 20%,
    rgba(var(--resizer-rgb), var(--resizer-alpha-mid)) 30%,
    rgba(var(--resizer-rgb), var(--resizer-alpha-core)) 38%,
    rgba(var(--resizer-rgb), var(--resizer-alpha-core)) 62%,
    rgba(var(--resizer-rgb), var(--resizer-alpha-mid)) 70%,
    rgba(var(--resizer-rgb), var(--resizer-alpha-soft)) 80%,
    rgba(var(--resizer-rgb), var(--resizer-alpha-tip)) 90%,
    rgba(var(--resizer-rgb), 0) 100%
  );
  transform: scaleX(var(--resizer-scale-x));
  transform-origin: center center;
  transition: transform 0.15s ease, background 0.15s ease;
  pointer-events: none;
}

/* 输入框上方工作区选择器（C1 胶囊 + G1 液态弹窗） */
.composer-top-bar {
  display: flex;
  align-items: center;
  gap: 8px;
  min-height: 28px;
  margin-bottom: 6px;
  padding: 0 4px;
}
.composer-ws-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  border: 1px solid transparent;
  border-radius: var(--radius-pill);
  background: transparent;
  padding: 4px 10px;
  color: var(--text-secondary);
  font-size: var(--font-size-md);
  font-weight: 550;
  cursor: pointer;
  position: relative;
  z-index: 1;
  transition: background-color var(--t-fast) var(--ease-out), color var(--t-fast) var(--ease-out), border-color var(--t-fast) var(--ease-out), box-shadow var(--t-fast) var(--ease-out);
  user-select: none;
}
.composer-ws-btn:hover {
  background: var(--bg-hover);
  color: var(--text-primary);
}
.composer-ws-btn.is-draft:hover {
  border-color: var(--border-subtle);
}
.composer-ws-btn.is-open {
  background: var(--primary-weak);
  border-color: var(--primary-border);
  color: var(--accent-ai);
  box-shadow: var(--shadow-sm);
}
.composer-ws-btn.is-open .ws-btn-arrow {
  transform: rotate(180deg);
  color: var(--accent-ai);
}
.ws-btn-folder-icon {
  display: inline-flex;
  align-items: center;
  color: var(--text-tertiary);
}
.composer-ws-btn:hover .ws-btn-folder-icon,
.composer-ws-btn.is-open .ws-btn-folder-icon {
  color: var(--accent-ai);
}
.ws-btn-name {
  max-width: 180px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.ws-btn-arrow {
  display: inline-flex;
  align-items: center;
  color: var(--text-tertiary);
  margin-left: -1px;
  transition: transform 0.24s var(--ease-out), color var(--t-fast) var(--ease-out);
}

.ws-popover-card {
  width: 304px;
  max-width: calc(100vw - 32px);
  background: var(--glass-bg-strong);
  -webkit-backdrop-filter: blur(22px) saturate(165%);
  backdrop-filter: blur(22px) saturate(165%);
  border-radius: 16px;
  padding: 14px;
  box-shadow: var(--shadow-lg);
  border: 1px solid var(--border-subtle);
  font-size: var(--font-size-md);
  transform-origin: 22px 0;
  animation: workspace-popover-enter 0.28s var(--ease-out) both;
}
@keyframes workspace-popover-enter {
  from {
    opacity: 0;
    transform: translate3d(0, -6px, 0) scale(0.985);
  }
  to {
    opacity: 1;
    transform: translate3d(0, 0, 0) scale(1);
  }
}
:deep(.workspace-popover-layer) {
  border: 0;
  border-radius: 16px;
  box-shadow: none;
  overflow: visible;
}
.ws-popover-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 6px;
}
.ws-popover-title {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-weight: 650;
  color: var(--text-primary);
}
.ws-popover-badge,
.ws-popover-badge-draft {
  font-size: var(--font-size-xs);
  font-weight: 600;
  padding: 2px 8px;
  border-radius: var(--radius-pill);
  background: var(--bg-elevated);
  color: var(--text-secondary);
}
.ws-popover-badge.is-active {
  background: var(--primary-weak);
  color: var(--accent-ai);
}
.ws-popover-tip {
  margin: 0 0 10px;
  font-size: var(--font-size-xs);
  color: var(--text-tertiary);
  line-height: 1.45;
}
.ws-popover-loading,
.ws-popover-empty {
  padding: 14px 0;
  text-align: center;
  color: var(--text-tertiary);
  font-size: var(--font-size-sm);
}
.ws-popover-list {
  max-height: 190px;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 3px;
  margin-bottom: 10px;
  padding-right: 2px;
}
.ws-popover-item {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
  padding: 7px 10px;
  border: 1px solid transparent;
  border-radius: 10px;
  background: transparent;
  color: var(--text-secondary);
  text-align: left;
  cursor: pointer;
  transition: background-color var(--t-fast) var(--ease-out), border-color var(--t-fast) var(--ease-out), color var(--t-fast) var(--ease-out);
  font-size: var(--font-size-sm);
}
.ws-popover-item:hover:not(:disabled) {
  background: var(--bg-hover);
  color: var(--text-primary);
}
.ws-popover-item.is-selected {
  background: var(--primary-weak);
  border-color: var(--primary-border);
  color: var(--accent-ai);
  font-weight: 600;
}
.ws-popover-item:disabled {
  cursor: default;
}
.ws-item-folder {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  color: var(--text-tertiary);
  flex-shrink: 0;
}
.ws-popover-item.is-selected .ws-item-folder,
.ws-item-check {
  color: var(--accent-ai);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}
.ws-item-name {
  flex: 1;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.ws-popover-error {
  margin: 0 0 8px;
  font-size: var(--font-size-sm);
  line-height: 1.45;
  color: var(--c-warning);
}
.ws-popover-retry {
  margin-left: 8px;
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--accent-ai);
  font: inherit;
  font-size: var(--font-size-sm);
  cursor: pointer;
  text-decoration: underline;
}
.ws-popover-footer {
  display: flex;
  align-items: flex-start;
  gap: 6px;
  padding-top: 8px;
  border-top: 1px solid var(--border-subtle);
}
.ws-popover-name {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.ws-name-count {
  font-size: var(--font-size-xs);
  color: var(--text-tertiary);
  line-height: 1.3;
}
.ws-popover-input {
  flex: 1;
  min-width: 0;
  height: 34px;
  box-sizing: border-box;
  padding: 6px 10px;
  border: 1px solid var(--border-subtle);
  border-radius: 10px;
  background: var(--bg-surface);
  font-size: var(--font-size-base);
  color: var(--text-primary);
  outline: none !important;
  transition: border-color var(--t-fast) var(--ease-out), box-shadow var(--t-fast) var(--ease-out);
}
.ws-popover-input:focus,
.ws-popover-input:focus-visible {
  outline: none !important;
  border-color: var(--accent-ai) !important;
  box-shadow: var(--focus-ring) !important;
}
.ws-popover-create-btn {
  height: 34px;
  box-sizing: border-box;
  padding: 0 14px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border: 0;
  border-radius: var(--radius-pill);
  background: var(--btn-primary-bg);
  color: var(--btn-primary-fg);
  font-size: var(--font-size-sm);
  font-weight: 550;
  cursor: pointer;
  transition: background-color var(--t-fast) var(--ease-out), opacity var(--t-fast) var(--ease-out);
  white-space: nowrap;
}
.ws-popover-create-btn:hover:not(:disabled) {
  background: var(--btn-primary-hover);
}
.ws-popover-create-btn:disabled {
  background: var(--bg-elevated);
  color: var(--text-tertiary);
  cursor: not-allowed;
}

/* 页面底部指标条 */
.loop-bottom-metrics {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: center;
  gap: 8px 24px;
  padding: 8px 20px 10px;
  color: var(--text-tertiary);
  font-size: var(--font-size-xs);
  font-variant-numeric: tabular-nums;
  border-top: 1px solid var(--border-subtle);
  background: var(--glass-bg);
  -webkit-backdrop-filter: blur(12px);
  backdrop-filter: blur(12px);
  flex-shrink: 0;
}
.loop-bottom-metrics span {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  white-space: nowrap;
}
.loop-bottom-metrics svg {
  color: var(--text-tertiary);
  flex-shrink: 0;
}

@keyframes pulse {
  50% {
    opacity: 0.35;
  }
}
@keyframes loop-message-in {
  from {
    opacity: 0;
    transform: translateY(6px);
  }
  to {
    opacity: 1;
    transform: none;
  }
}

@media (min-width: 769px) and (max-width: 1024px) {
  .loop-chat-shell { width: calc(100% - 32px); max-width: calc(100% - 32px); }
}
@media (max-width: 768px) {
  .loop-runtime {
    position: absolute;
    inset: 0 0 0 auto;
    max-width: calc(100% - 35px);
    z-index: 30;
    box-shadow: var(--shadow-lg);
  }
  .loop-tabs {
    padding: 0 12px;
    gap: 12px;
  }
  .loop-tabs .workspace-tab { padding: 0 4px; }
  .loop-status {
    font-size: var(--font-size-xs);
  }
  .loop-message header {
    flex-wrap: wrap;
  }
  .loop-chat-shell.is-empty { padding: 18px 12px 24px; }
  .loop-chat-shell {
    width: 100% !important;
    max-width: none;
    min-width: 0;
    margin: 0;
  }
  .loop-chat-shell .loop-composer-wrap {
    padding: 8px;
  }
  .loop-chat-shell.has-interaction .loop-conversation {
    min-height: 72px;
    padding-bottom: 8px;
  }
  .loop-width-edge {
    display: none;
  }
  .loop-chat-shell .loop-conversation {
    padding: 16px 12px;
  }
}
@media (max-height: 640px) {
  .ws-popover-list {
    max-height: 132px;
  }
}
@media (prefers-reduced-motion: reduce) {
  .loop-workspace *,
  .ws-popover-card {
    animation: none !important;
    transition: none !important;
  }
}
</style>

<style scoped>
/* 智能体光学增强：活体轨道、背景呼吸、标签光束与提示卡错峰入场。 */
@keyframes agent-ring-spin {
  to { transform: translate(-50%, -50%) rotate(360deg); }
}

@keyframes agent-aura-pulse {
  0%, 100% { transform: translate(-50%, -50%) scale(0.88); opacity: 0.34; }
  50% { transform: translate(-50%, -50%) scale(1.14); opacity: 0.72; }
}

@keyframes agent-mark-float {
  0%, 100% { transform: translateY(0); }
  50% { transform: translateY(-3px); }
}

.loop-tabs .workspace-tab.active::after {
  box-shadow: 0 0 12px color-mix(in srgb, var(--beam-c2) 42%, transparent);
}

.loop-tabs .workspace-tab.active {
  text-shadow: 0 0 18px color-mix(in srgb, var(--accent-ai) 26%, transparent);
}

.empty-identity::before,
.empty-identity::after {
  content: '';
  position: absolute;
  top: 50%;
  left: 50%;
  border-radius: 50%;
  pointer-events: none;
}

.empty-identity::before {
  width: 126px;
  height: 126px;
  background: conic-gradient(
    from var(--beam-angle),
    transparent 0deg 178deg,
    color-mix(in srgb, var(--beam-c1) 84%, transparent) 226deg,
    color-mix(in srgb, var(--beam-c2) 92%, transparent) 282deg,
    color-mix(in srgb, var(--beam-c3) 86%, transparent) 328deg,
    transparent 356deg
  );
  -webkit-mask: radial-gradient(farthest-side, transparent calc(100% - 2px), #fff calc(100% - 1.5px));
  mask: radial-gradient(farthest-side, transparent calc(100% - 2px), #fff calc(100% - 1.5px));
  animation: agent-ring-spin 13s linear infinite;
  opacity: 0.72;
  filter: saturate(1.2);
}

.empty-identity::after {
  width: 92px;
  height: 92px;
  background: radial-gradient(
    circle,
    color-mix(in srgb, var(--beam-c1) 42%, transparent) 0%,
    color-mix(in srgb, var(--beam-c2) 32%, transparent) 42%,
    color-mix(in srgb, var(--beam-c3) 22%, transparent) 66%,
    transparent 76%
  );
  filter: blur(14px);
  animation: agent-aura-pulse 4.8s ease-in-out infinite;
}

.empty-thinking-orb {
  z-index: 1;
}

.empty-identity-mark {
  z-index: 2;
  box-shadow: var(--glass-shadow), inset 0 1px 0 var(--glass-rim-a), 0 0 30px -9px var(--beam-c2);
  animation: agent-mark-float 5.6s ease-in-out infinite;
}

.empty-prompt-card {
  animation: prompt-card-rise 480ms var(--ease-out) both;
  transition: border-color 220ms ease, box-shadow 260ms ease, transform 260ms var(--ease-out);
}
.empty-prompt-card:nth-child(1) { animation-delay: 500ms; }
.empty-prompt-card:nth-child(2) { animation-delay: 580ms; }
.empty-prompt-card:nth-child(3) { animation-delay: 660ms; }

.empty-prompt-card::before {
  background: linear-gradient(
    132deg,
    rgba(255, 255, 255, 0.38) 0%,
    rgba(255, 255, 255, 0.08) 34%,
    transparent 58%
  );
}

[data-theme='dark'] .empty-prompt-card::before {
  background-image: linear-gradient(
    132deg,
    rgba(255, 255, 255, 0.12) 0%,
    rgba(226, 212, 183, 0.05) 36%,
    transparent 62%
  );
}

.empty-prompt-card:hover {
  transform: translateY(-4px) scale(1.008);
  box-shadow: var(--glass-shadow-float), 0 0 28px -14px var(--beam-c2);
}

.jump-bottom:hover {
  border-color: var(--primary-border);
  box-shadow: var(--glass-shadow-float), 0 0 22px -10px var(--beam-c2);
}

@media (prefers-reduced-motion: reduce) {
  .loop-tabs .workspace-tab.active::after,
  .empty-identity::before,
  .empty-identity::after,
  .empty-identity-mark,
  .empty-prompt-card {
    animation: none !important;
  }

  .empty-prompt-card,
  .empty-prompt-card:hover {
    transform: none !important;
    transition: none !important;
  }
}
</style>
