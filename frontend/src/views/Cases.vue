<template>
  <div class="cases-workbench" @keydown="onWorkbenchKeydown">
    <div class="cases-pagebar">
      <span>用例库 <span class="pagebar-hint">生成、审核与入库</span></span>
      <button class="btn btn-secondary btn-md" aria-label="打开生成记录" :aria-expanded="recordsOpen" @click="setRecordsOpen(true)">
        <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><rect x="4" y="3" width="16" height="18" rx="2" /><path d="M8 8h8M8 12h8M8 16h5" /></svg>
        生成记录
      </button>
    </div>
    <div class="nordic-layout" :class="{ 'tree-collapsed': caseTreeCollapsed }" :style="{ '--tree-w': treeWidth + 'px' }">
      <!-- ─── 左侧：用例集资源树侧边栏 ─── -->
      <aside v-show="!caseTreeCollapsed" id="case-set-resources" class="nordic-sidebar">
        <div class="sidebar-header">
          <div class="sidebar-title-row">
            <div class="sidebar-title">
              <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" class="title-icon">
                <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
                <polyline points="14 2 14 8 20 8" />
                <line x1="16" y1="13" x2="8" y2="13" />
                <line x1="16" y1="17" x2="8" y2="17" />
                <polyline points="10 9 9 9 8 9" />
              </svg>
              <span>用例集资源</span>
            </div>
            <div class="sidebar-actions">
              <button class="btn btn-ghost-subtle btn-xs" aria-label="导入 Excel 用例" @click="showImportExcel = true">
                导入 Excel
              </button>
              <button class="btn btn-ghost-subtle btn-xs" title="通过 PRD 或接口需求自动推导用例集" aria-label="PRD 用例推导向导" @click="openAiGenDrawer">
                + PRD 推导
              </button>
              <button class="btn btn-ghost-subtle btn-xs" title="新建空用例集" aria-label="新建空用例集" @click="createEmptyCaseSet">
                + 新建
              </button>
            </div>
          </div>

          <!-- 搜索输入框 -->
          <div class="search-box">
            <svg class="search-icon" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <circle cx="11" cy="11" r="8" />
              <line x1="21" y1="21" x2="16.65" y2="16.65" />
            </svg>
            <input v-model="treeSearch" class="search-input" placeholder="搜索用例集..." aria-label="搜索用例集" />
            <button v-if="treeSearch" class="clear-search-btn" aria-label="清空搜索" @click="treeSearch = ''">✕</button>
          </div>
        </div>

        <!-- 目录树内容区 -->
        <div class="tree-content custom-scroll">
          <div v-for="folder in filteredFolders" :key="folder.id" class="folder-group" :data-fid="folder.id">
            <!-- 文件夹节点 -->
            <div
              class="tree-node folder-node"
              :class="{ open: folder.open }"
              @click="folder.open = !folder.open"
              @contextmenu.prevent.stop="openCtxMenu($event, 'folder', folder.id)"
            >
              <span class="chevron-icon" :class="{ rotated: folder.open }">
                <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
                  <polyline points="9 18 15 12 9 6" />
                </svg>
              </span>
              <svg class="folder-icon" width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
                <path v-if="folder.open" d="m6 14 1.5-2.9A2 2 0 0 1 9.24 10H20a2 2 0 0 1 1.94 2.5l-1.54 6a2 2 0 0 1-1.95 1.5H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h3.9a2 2 0 0 1 1.69.9l.81 1.2a2 2 0 0 0 1.67.9H18a2 2 0 0 1 2 2v2" />
                <path v-else d="M20 20a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.9a2 2 0 0 1-1.69-.9L9.6 3.9A2 2 0 0 0 7.93 3H4a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2Z" />
              </svg>
              <span class="node-name">{{ folder.name }}</span>
              <span class="node-badge">{{ folder.items.length }}</span>
            </div>

            <!-- 用例集子项目 -->
            <div v-if="folder.open" class="folder-children">
              <div
                v-for="item in folder.items"
                :key="item.id"
                class="tree-node file-node"
                :class="{ active: activeSetId === item.id }"
                :title="`${item.name} · ${caseSetStatusLabel(item.status)}`"
                @click="requestSelectCaseSet(item.id)"
                @contextmenu.prevent.stop="openCtxMenu($event, 'file', item.id)"
              >
                <span class="file-icon case-set" :class="`status-${item.status}`">
                  <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                    <polyline points="9 11 12 14 22 4" />
                    <path d="M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11" />
                  </svg>
                </span>
                <span class="node-name">{{ item.name }}</span>
                <span class="version-badge" :class="`badge-${item.status}`">
                  {{ caseSetStatusLabel(item.status) }}
                </span>
                <span v-if="item.status === 'generated'" class="pending-dot" title="AI 自动生成草稿，待确认"></span>
              </div>
            </div>
          </div>

          <div v-if="!filteredFolders.length" class="tree-empty">
            <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" class="empty-icon">
              <circle cx="11" cy="11" r="8" />
              <line x1="21" y1="21" x2="16.65" y2="16.65" />
            </svg>
            <p>{{ treeSearch.trim() ? `无匹配结果「${treeSearch.trim()}」` : '暂无用例集，点击上方「+ PRD 推导」或「+ 新建」' }}</p>
          </div>
        </div>

        <!-- 调宽手柄 -->
        <div
          class="sidebar-resizer"
          :class="{ active: treeResizing }"
          title="拖拽调整侧栏宽度 · 双击复位为 280px"
          @mousedown="startTreeResize"
          @dblclick="resetTreeWidth"
        >
          <div class="resizer-bar"></div>
        </div>
      </aside>

      <!-- ─── 右侧：主用例工作台 ─── -->
      <main v-if="currentSet" class="nordic-main">
        <!-- 1. 顶栏：层级分明的操作区与检索 -->
        <div class="main-toolbar">
          <div class="toolbar-default">
            <button class="btn btn-secondary btn-md btn-icon-only" :aria-label="caseTreeCollapsed ? '展开用例集资源' : '收起用例集资源'" :title="caseTreeCollapsed ? '展开用例集资源' : '收起用例集资源，留出更多阅读空间'" :aria-expanded="!caseTreeCollapsed" aria-controls="case-set-resources" @click="caseTreeCollapsed = !caseTreeCollapsed">
              <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><rect x="3" y="4" width="18" height="16" rx="2" /><path d="M9 4v16" /></svg>
            </button>
            <div class="toolbar-title-group">
              <div class="title-row">
                <span class="main-dataset-title">{{ currentSet.name }}</span>
                <span class="status-badge" :class="`status-${currentSet.status}`">
                  {{ currentSet.status === 'confirmed' ? '已确认入库' : currentSet.status === 'cancelled' ? '已废弃' : confirmationExpired ? '确认已超时' : '草稿待审' }}
                </span>
                <span v-if="currentSet.status === 'generated' && !confirmationExpired && countdownHours !== null" class="status-badge-amber">
                  剩余 {{ countdownHours }}h 确认
                </span>
              </div>
              <div class="breadcrumb-row">
                <span>用例库</span>
                <span class="sep">/</span>
                <span class="cur">{{ currentSet.name }}</span>
              </div>
            </div>

            <!-- 表格内即时搜索过滤框 (Instant Grid Filter) -->
            <div class="table-search-box">
              <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" class="table-search-icon">
                <circle cx="11" cy="11" r="8" /><line x1="21" y1="21" x2="16.65" y2="16.65" />
              </svg>
              <input v-model="gridSearch" class="table-search-input" placeholder="在当前用例集中极速筛选 (⌘F)..." aria-label="在当前用例集中极速筛选" />
              <span v-if="gridSearch" class="grid-search-count mono">{{ displayedCases.length }}/{{ cases.length }}</span>
              <button v-if="gridSearch" class="clear-search-btn" aria-label="清空表内搜索" @click="gridSearch = ''">✕</button>
            </div>

            <div class="grow"></div>

            <!-- 右侧操作组（操作金字塔） -->
            <div class="toolbar-action-group">
              <template v-if="currentSet.status === 'generated'">
                <!-- 中频操作组 -->
                <div class="action-btn-group">
                  <button class="btn btn-secondary btn-md" :disabled="!canEditCases" aria-label="新增测试用例" @click="addCase">
                    <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><line x1="12" y1="5" x2="12" y2="19" /><line x1="5" y1="12" x2="19" y2="12" /></svg>
                    新增用例
                  </button>
                  <button class="btn btn-secondary btn-md" :disabled="!canEditCases" aria-label="新增扩展属性列" @click="openAddColModal">
                    <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><line x1="12" y1="5" x2="12" y2="19" /><line x1="5" y1="12" x2="19" y2="12" /></svg>
                    新增列
                  </button>
                  <button
                    v-if="currentSet"
                    class="btn btn-secondary btn-md"
                    aria-label="AI 评审当前用例集"
                    @click="reviewOpen = true"
                  >
                    AI 评审
                  </button>
                  <button
                    v-if="currentSet"
                    class="btn btn-secondary btn-md"
                    aria-label="打开评审工作台"
                    @click="reviewFlowOpen = true"
                  >
                    评审工作台
                  </button>
                  <button
                    v-if="currentSet"
                    class="btn btn-secondary btn-md"
                    aria-label="查看需求覆盖与缺口"
                    @click="coverageOpen = true"
                  >
                    需求覆盖
                  </button>
                  <button class="btn btn-secondary btn-md" aria-label="打开 PRD 用例推导向导" @click="openAiGenDrawer">
                    PRD 推导向导
                  </button>
                </div>

                <!-- 保存修改按钮 -->
                <button
                  class="btn btn-save btn-md"
                  :class="{ dirty: hasUnsavedChanges, saved: justSaved }"
                  :disabled="!canEditCases || !hasUnsavedChanges || savingCases"
                  title="快捷键 Ctrl/⌘ + S"
                  aria-label="保存用例修改"
                  @click="persistCases"
                >
                  <span v-if="justSaved" class="saved-icon">✓</span>
                  {{ savingCases ? '保存中…' : justSaved ? '已保存' : '保存修改' }}
                  <kbd class="shortcut-key">⌘S</kbd>
                </button>

                <!-- 主操作 CTA：确认入库 -->
                <button class="btn btn-primary btn-md primary-cta btn-success-solid" :disabled="!canEditCases" aria-label="确认入库用例集" @click="confirmCaseSet()">
                  <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                    <polyline points="20 6 9 17 4 12" />
                  </svg>
                  确认入库
                </button>

                <!-- 更多操作下拉 -->
                <n-dropdown :options="moreMenuOptions" trigger="click" @select="handleMoreMenuSelect">
                  <button class="btn btn-ghost-subtle btn-md btn-icon-only" title="更多用例操作" aria-label="更多操作">
                    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                      <circle cx="12" cy="12" r="1"></circle>
                      <circle cx="19" cy="12" r="1"></circle>
                      <circle cx="5" cy="12" r="1"></circle>
                    </svg>
                  </button>
                </n-dropdown>
              </template>

              <!-- 已确认或已废弃时仅提供只读操作 -->
              <template v-else>
                <div class="action-btn-group">
                  <button class="btn btn-secondary btn-md" @click="exportExcel">
                    导出 Excel
                  </button>
                </div>

                <!-- 更多操作下拉 -->
                <n-dropdown :options="moreMenuOptions" trigger="click" @select="handleMoreMenuSelect">
                  <button class="btn btn-ghost-subtle btn-md btn-icon-only" title="更多用例操作" aria-label="更多操作">
                    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                      <circle cx="12" cy="12" r="1"></circle>
                      <circle cx="19" cy="12" r="1"></circle>
                      <circle cx="5" cy="12" r="1"></circle>
                    </svg>
                  </button>
                </n-dropdown>
              </template>
            </div>
          </div>
        </div>

        <AgentGenerationScopePanel v-if="currentSet.task_id && loadedSetId === activeSetId && !loadingCases"
          :key="currentSet.id" :scope="currentSet.agent_generation_scope" :can-edit="canEditCases"
          :disabled="!canSupplementBaseline && !aiGen.supplementing" :busy="aiGen.supplementing"
          @coverage="coverageOpen = true" @supplement="requestManualSupplement" />

        <!-- 2. 六大策略分布可交互胶囊筛选条 -->
        <div class="metrics-strip">
          <div class="strip-left">
            <span class="strip-label">策略筛选:</span>
            <div class="strategy-pills-bar">
              <button
                class="strategy-pill"
                :class="{ active: filterStrategy === '' }"
                @click="filterStrategy = ''"
              >
                全部 <b class="pill-num">{{ cases.length }}</b>
              </button>
              <button
                v-for="(count, st) in strategyDistribution"
                :key="st"
                class="strategy-pill"
                :class="[`pill-${st}`, { active: filterStrategy === st }]"
                @click="filterStrategy = filterStrategy === st ? '' : st"
              >
                {{ st }} <b class="pill-num">{{ count }}</b>
              </button>
            </div>

            <span class="strip-divider"></span>
            <span v-if="isSixStrategyCovered" class="status-indicator-success">
              ✓ 6 大策略完备覆盖
            </span>
            <span v-else class="status-indicator-warning">
              缺失个别策略覆盖
            </span>
          </div>

          <div class="grow"></div>

          <!-- 键盘流提示仅在仍可编辑的草稿上展示 -->
          <div v-if="canEditCases" class="keyboard-flow-hint" title="支持键盘方向键与快捷键无障碍操作">
            <span class="kbd-hint"><kbd>↑↓←→</kbd> 移动</span>
            <span class="kbd-hint"><kbd>Enter</kbd> 编辑</span>
            <span class="kbd-hint"><kbd>Space</kbd> 勾选</span>
          </div>
          <!-- 只读原因跟集合状态走：已入库、已废弃、确认超时不能共用一句「已入库」 -->
          <div v-else-if="readonlyHint" class="readonly-hint" :title="readonlyHint.title">
            <svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
              <rect x="3" y="11" width="18" height="11" rx="2" />
              <path d="M7 11V7a5 5 0 0 1 10 0v4" />
            </svg>
            {{ readonlyHint.label }}
          </div>
        </div>

        <div class="review-summary" aria-label="用例草稿审核信息">
          <span class="review-count">待补全 {{ pendingCompleteCount }} 条 · 缺步骤 {{ missingStepsCount }} 条（可暂存草稿，补齐后才能入库）</span>
          <span v-if="!qualityChecks.length" class="review-clear">结构自检：无提示</span>
          <span v-for="check in qualityChecks" :key="check.code" class="review-check" :class="`check-${check.level}`">{{ check.message }}</span>
          <span v-if="aiReviewStatus" class="review-check" :class="aiReviewNeedsWork ? 'check-error' : 'review-clear'">{{ aiReviewStatus }}</span>
        </div>

        <div class="table-view-bar" aria-label="用例表格显示设置">
          <span>横向滚动查看全部字段 · 双击用例或点击详情查看完整内容</span>
          <button class="btn btn-ghost-subtle btn-sm" :aria-pressed="expandCaseText" @click="expandCaseText = !expandCaseText">{{ expandCaseText ? '收起长文本' : '展开长文本' }}</button>
        </div>

        <!-- 3. 用例表格：分页网格 + 居中自定义多选框 -->
        <div ref="tableContainerRef" class="table-container custom-scroll" tabindex="0">
          <table class="nordic-table" :class="{ 'show-full-text': expandCaseText, 'table-readonly': !canEditCases }" aria-label="测试用例业务字段">
            <!-- 八个业务字段保持固定阅读顺序；编号与选择属于辅助操作列。 -->
            <colgroup>
              <col class="col-check" />
              <col class="col-code" />
              <col class="col-module" />
              <col class="col-submodule" />
              <col class="col-feature" />
              <col class="col-name" />
              <col class="col-precondition" />
              <col class="col-steps" />
              <col class="col-expected" />
              <col class="col-classification" />
              <col v-for="col in customCols" :key="col.key" class="col-extra" />
              <col class="col-actions" />
            </colgroup>
            <thead>
              <tr>
                <th class="th-chk sticky-check" scope="col" title="全选当前页用例" @click.stop="toggleCurrentPageCasesDirect">
                  <div class="clean-chk-box" :class="{ checked: isCurrentPageAllChecked }" role="checkbox" :aria-checked="isCurrentPageAllChecked">
                    <svg v-if="isCurrentPageAllChecked" class="chk-icon" width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="#FFFFFF" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round">
                      <polyline points="20 6 9 17 4 12" />
                    </svg>
                  </div>
                </th>
                <th class="sticky-code" scope="col">用例编号</th>
                <th scope="col" data-case-field="module">模块</th>
                <th scope="col" data-case-field="submodule">子模块</th>
                <th scope="col" data-case-field="feature_point">测试点描述</th>
                <th scope="col" data-case-field="name">用例描述 <span class="req-star">*</span></th>
                <th scope="col" data-case-field="precondition">前提条件</th>
                <th scope="col" data-case-field="steps">操作步骤</th>
                <th scope="col" data-case-field="expected">预期结果 <span class="req-star">*</span></th>
                <th scope="col" data-case-field="priority">用例分类</th>
                <th v-for="col in customCols" :key="col.key" class="custom-th" scope="col">
                  <div class="th-flex">
                    <span>{{ col.name }}</span>
                    <button class="th-del-btn" :disabled="!canEditCases" title="删除该列" :aria-label="`删除扩展列 ${col.name}`" @click.stop="removeCustomCol(col.key)">✕</button>
                  </div>
                </th>
                <th scope="col" style="text-align: right">操作</th>
              </tr>
            </thead>

            <tbody>
              <!-- 当前页切片用例行 -->
              <tr
                v-for="(c, pageIdx) in pagedCases"
                :key="c.id || c.code"
                class="data-row"
                :class="{
                  'row-checked': isCaseChecked(c),
                  'row-incomplete': !c.name.trim() || !c.expected_result.trim(),
                  'row-focused': focusedCell?.rowIdx === getDisplayedIndex(c)
                }"
                @contextmenu.prevent="openCtxMenu($event, 'row', '', getOriginalCaseIndex(c))"
                @dblclick="openCaseEditModal(getOriginalCaseIndex(c))"
              >
                <!-- 居中自定义多选框列 (支持直击与 Shift 连选) -->
                <td class="td-chk sticky-check" :class="{ 'cell-cursor': isCellCursor(c, 'chk') }" @click.stop="handleCaseCheckClick(c, $event)">
                  <div class="clean-chk-box" :class="{ checked: isCaseChecked(c) }" :title="`勾选用例 ${c.code}（支持 Shift 连选）`" role="checkbox" :aria-checked="isCaseChecked(c)">
                    <svg v-if="isCaseChecked(c)" class="chk-icon" width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="#FFFFFF" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round">
                      <polyline points="20 6 9 17 4 12" />
                    </svg>
                  </div>
                </td>

                <!-- 合并行号与编码，横向滚动时仍能辨认当前用例。 -->
                <td class="sticky-code" :class="{ 'cell-cursor': isCellCursor(c, 'code') }" @click="setCellCursor(c, 'code')">
                  <span class="case-row-number mono">#{{ (page - 1) * pageSize + pageIdx + 1 }}</span>
                  <button class="case-code-link mono-bold" :aria-label="`查看用例 ${c.code} 详情`" @click.stop="openCaseEditModal(getOriginalCaseIndex(c))">{{ c.code }}</button>
                </td>

                <!-- 模块 -->
                <td class="cell-edit" data-case-field="module" :class="{ 'cell-cursor': isCellCursor(c, 'module') }" @click="handleCellClick(c, 'module')">
                  <input
                    v-if="editingCell?.row === c && editingCell?.field === 'module'"
                    v-model="c.module"
                    class="inline-input"
                    placeholder="输入模块..."
                    maxlength="100"
                    :aria-label="`编辑用例 ${c.code} 模块`"
                    autofocus
                    @blur="finishEditing"
                    @keydown.enter.stop.prevent="finishEditing"
                    @keyup.esc="cancelEditing"
                  />
                  <!-- eslint-disable-next-line vue/no-v-html -- highlightText 逐段转义后只插入 <mark> -->
                  <div v-else class="cell-content" v-html="highlightMatch(c.module || '通用')"></div>
                </td>

                <!-- 子模块独立编辑，不再藏在原始数据中。 -->
                <td class="cell-edit" data-case-field="submodule" :class="{ 'cell-cursor': isCellCursor(c, 'submodule') }" @click="handleCellClick(c, 'submodule')">
                  <input
                    v-if="editingCell?.row === c && editingCell?.field === 'submodule'"
                    v-model="c.submodule"
                    class="inline-input"
                    placeholder="输入子模块..."
                    maxlength="100"
                    :aria-label="`编辑用例 ${c.code} 子模块`"
                    autofocus
                    @blur="finishEditing"
                    @keydown.enter.stop.prevent="finishEditing"
                    @keyup.esc="cancelEditing"
                  />
                  <!-- eslint-disable-next-line vue/no-v-html -- highlightText 逐段转义后只插入 <mark> -->
                  <div v-else class="cell-content" :class="{ placeholder: !c.submodule }" v-html="highlightMatch(c.submodule || '—')"></div>
                </td>

                <!-- 测试点描述沿用 feature_point 契约字段。 -->
                <td class="cell-edit" data-case-field="feature_point" :class="{ 'cell-cursor': isCellCursor(c, 'feature_point') }" @click="handleCellClick(c, 'feature_point')">
                  <input
                    v-if="editingCell?.row === c && editingCell?.field === 'feature_point'"
                    v-model="c.feature_point"
                    class="inline-input"
                    maxlength="100"
                    :aria-label="`编辑用例 ${c.code} 测试点描述`"
                    autofocus
                    @blur="finishEditing"
                    @keydown.enter.stop.prevent="finishEditing"
                    @keyup.esc="cancelEditing"
                  />
                  <!-- eslint-disable-next-line vue/no-v-html -- highlightText 逐段转义后只插入 <mark> -->
                  <div v-else class="cell-content cell-multiline" :class="{ placeholder: !c.feature_point }" :title="c.feature_point" v-html="highlightMatch(c.feature_point || '—')"></div>
                </td>

                <!-- 用例描述保持多行编辑，Enter 不再截断输入。 -->
                <td class="cell-edit" data-case-field="name" :class="{ 'cell-invalid': !c.name.trim(), 'cell-cursor': isCellCursor(c, 'name') }" @click="handleCellClick(c, 'name')">
                  <textarea
                    v-if="editingCell?.row === c && editingCell?.field === 'name'"
                    v-model="c.name"
                    class="inline-input inline-textarea"
                    rows="3"
                    maxlength="200"
                    placeholder="输入用例描述..."
                    :aria-label="`编辑用例 ${c.code} 用例描述`"
                    autofocus
                    @blur="finishEditing"
                    @keydown.ctrl.enter.stop.prevent="finishEditing"
                    @keydown.meta.enter.stop.prevent="finishEditing"
                    @keyup.esc="cancelEditing"
                  ></textarea>
                  <!-- eslint-disable-next-line vue/no-v-html -- highlightText 逐段转义后只插入 <mark> -->
                  <div v-else class="cell-content cell-multiline primary-text" :class="{ empty: !c.name.trim() }" :title="c.name" v-html="highlightMatch(c.name || '（空用例描述 · 点击录入）')"></div>
                </td>

                <!-- 前提条件与输入数据保留原始换行。 -->
                <td class="cell-edit" data-case-field="precondition" :class="{ 'cell-cursor': isCellCursor(c, 'preconditions') }" @click="handleCellClick(c, 'preconditions')">
                  <textarea
                    v-if="editingCell?.row === c && editingCell?.field === 'preconditions'"
                    v-model="c.preconditions"
                    class="inline-input inline-textarea"
                    rows="3"
                    placeholder="输入前提条件..."
                    :aria-label="`编辑用例 ${c.code} 前提条件`"
                    autofocus
                    @blur="finishEditing"
                    @keydown.ctrl.enter.stop.prevent="finishEditing"
                    @keydown.meta.enter.stop.prevent="finishEditing"
                    @keyup.esc="cancelEditing"
                  ></textarea>
                  <!-- eslint-disable-next-line vue/no-v-html -- highlightText 逐段转义后只插入 <mark> -->
                  <div v-else class="cell-content cell-multiline" :class="{ placeholder: !c.preconditions }" :title="c.preconditions" v-html="highlightMatch(c.preconditions || '—')"></div>
                </td>

                <!-- 步骤按原始行显示，点击或键盘 Enter 打开完整编辑。 -->
                <td class="cell-edit cell-steps" data-case-field="steps" :class="{ 'cell-cursor': isCellCursor(c, 'steps') }" @click="handleCellClick(c, 'steps')">
                  <!-- eslint-disable-next-line vue/no-v-html -- highlightText 逐段转义后只插入 <mark> -->
                  <div class="cell-content cell-multiline" :class="{ placeholder: !c.steps?.some(step => step.trim()) }" :title="c.steps?.join('\n')" v-html="highlightMatch(c.steps?.join('\n') || '—')"></div>
                </td>

                <!-- 预期结果 -->
                <td class="cell-edit" data-case-field="expected" :class="{ 'cell-invalid': !c.expected_result.trim(), 'cell-cursor': isCellCursor(c, 'expected_result') }" @click="handleCellClick(c, 'expected_result')">
                  <textarea
                    v-if="editingCell?.row === c && editingCell?.field === 'expected_result'"
                    v-model="c.expected_result"
                    class="inline-input inline-textarea"
                    rows="3"
                    placeholder="输入预期结果..."
                    :aria-label="`编辑用例 ${c.code} 预期结果`"
                    autofocus
                    @blur="finishEditing"
                    @keydown.ctrl.enter.stop.prevent="finishEditing"
                    @keydown.meta.enter.stop.prevent="finishEditing"
                    @keyup.esc="cancelEditing"
                  ></textarea>
                  <!-- eslint-disable-next-line vue/no-v-html -- highlightText 逐段转义后只插入 <mark> -->
                  <div v-else class="cell-content cell-multiline" :class="{ empty: !c.expected_result.trim() }" :title="c.expected_result" v-html="highlightMatch(c.expected_result || '（空预期结果 · 点击录入）')"></div>
                </td>

                <!-- 五种业务分类沿用 priority；旧 ZD 只读保留，不自动换类。 -->
                <td class="cell-edit" data-case-field="priority" :class="{ 'cell-cursor': isCellCursor(c, 'priority') }" @click="handleCellClick(c, 'priority')">
                  <select
                    v-if="editingCell?.row === c && editingCell?.field === 'priority'"
                    v-model="c.priority"
                    class="inline-select"
                    :aria-label="`选择用例 ${c.code} 用例分类`"
                    autofocus
                    @blur="finishEditing"
                    @change="finishEditing"
                    @keyup.esc="cancelEditing"
                  >
                    <option v-for="option in caseClassificationOptions(c.priority)" :key="option.value" :value="option.value" :disabled="option.disabled">{{ option.label }}</option>
                  </select>
                  <div v-else class="cell-content">
                    <span class="priority-badge" :class="`prio-${c.priority}`" :title="caseClassificationLabel(c.priority)">{{ c.priority }}{{ c.priority === 'ZD' ? '（历史）' : '' }}</span>
                  </div>
                </td>

                <!-- 自定义扩展列 -->
                <td v-for="col in customCols" :key="col.key" class="cell-edit" :class="{ 'cell-cursor': isCellCursor(c, col.key) }" @click="handleCellClick(c, col.key)">
                  <input
                    v-if="editingCell?.row === c && editingCell?.field === col.key && c.extras"
                    v-model="c.extras[col.key]"
                    class="inline-input"
                    :placeholder="`输入 ${col.name}...`"
                    :aria-label="`编辑用例 ${c.code} ${col.name}`"
                    autofocus
                    @blur="finishEditing"
                    @keydown.enter.stop.prevent="finishEditing"
                    @keyup.esc="cancelEditing"
                  />
                  <div v-else class="cell-content" :class="{ placeholder: !getCaseExtra(c, col.key) }">
                    {{ getCaseExtra(c, col.key) || '—' }}
                  </div>
                </td>

                <!-- 操作区 -->
                <td class="td-actions">
                  <div class="action-links">
                    <button class="icon-link" :title="canEditCases ? '详细编辑' : '查看详情'" :aria-label="canEditCases ? `详细编辑用例 ${c.code}` : `查看用例 ${c.code} 完整内容`" @click.stop="openCaseEditModal(getOriginalCaseIndex(c))">
                      <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7" /><path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z" /></svg>
                    </button>
                    <button class="icon-link danger" :disabled="!canEditCases" title="删除用例" :aria-label="`删除用例 ${c.code}`" @click.stop="deleteCase(getOriginalCaseIndex(c))">
                      <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="3 6 5 6 21 6" /><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2" /></svg>
                    </button>
                  </div>
                </td>
              </tr>
            </tbody>
          </table>

          <!-- 空列表提示：表格横向可滚动，空态放在表格外，避免被 1700px 表格宽度裁切 -->
          <div v-if="!displayedCases.length" class="cases-empty">
            <div class="empty-message">
              <template v-if="gridSearch.trim() || filterStrategy">
                <p style="margin-bottom: 8px;">未找到符合条件的测试用例（当前检索：{{ gridSearch.trim() ? `「${gridSearch.trim()}」` : '' }}{{ filterStrategy ? ` [${filterStrategy}策略]` : '' }}）。</p>
                <button class="btn btn-secondary btn-sm" @click="clearAllFilters">
                  清空搜索与筛选条件
                </button>
              </template>
              <span v-else>当前用例集暂无用例，点击上方「新增用例」或「PRD 推导向导」开始录入。</span>
            </div>
          </div>
        </div>

        <!-- 4. 底部固定分页工具栏 (Table Pagination Bar) -->
        <div v-if="cases.length > 0" class="table-pagination-bar">
          <div class="pagination-info">
            <span class="pagination-total">
              共 <strong class="mono">{{ displayedCases.length }}</strong> 条用例
              <span class="pagination-pages mono">（第 {{ page }} / {{ totalPages }} 页）</span>
            </span>
            <span v-if="gridSearch.trim() || filterStrategy !== ''" class="pagination-filter-tag">
              已从全部 {{ cases.length }} 条中过滤
            </span>
            <span v-if="selectedCaseIds.length > 0" class="pagination-selection-tag">
              已勾选 {{ selectedCaseIds.length }} 条
            </span>
          </div>
          <div class="pagination-controls">
            <n-pagination
              v-model:page="page"
              v-model:page-size="pageSize"
              :item-count="displayedCases.length"
              :page-sizes="[10, 20, 50, 100]"
              show-size-picker
              show-quick-jumper
            />
          </div>
        </div>

        <!-- 5. 底部浮动批量操作栏 (Floating Action Dock) -->
        <transition name="slide-up">
          <div v-if="selectedCaseIds.length > 0" class="floating-batch-dock">
            <div class="batch-dock-info">
              <span class="batch-dock-badge">{{ selectedCaseIds.length }}</span>
              <span class="batch-dock-text">已选择 / 筛选共 {{ displayedCases.length }} 条</span>
            </div>
            <div class="batch-dock-actions">
              <button
                v-if="selectedCaseIds.length < displayedCases.length"
                class="btn btn-ghost btn-sm"
                @click="checkAllDisplayedCases"
              >
                全选所有筛选用例 ({{ displayedCases.length }})
              </button>
              <button v-if="canEditCases" class="btn btn-danger btn-sm" @click="batchDeleteCases">
                批量删除 ({{ selectedCaseIds.length }})
              </button>
              <span v-else class="small tertiary">该用例集仅供查看</span>
              <button class="btn btn-ghost btn-sm" @click="uncheckAllCases">
                取消选择
              </button>
            </div>
          </div>
        </transition>
      </main>

      <!-- 空态页面 (精致矢量引导态) -->
      <main v-else class="nordic-main empty-main">
        <div class="empty-box">
          <div class="empty-icon-wrapper">
            <svg width="44" height="44" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
              <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
              <polyline points="14 2 14 8 20 8" />
              <line x1="16" y1="13" x2="8" y2="13" />
              <line x1="16" y1="17" x2="8" y2="17" />
              <polyline points="10 9 9 9 8 9" />
            </svg>
          </div>
          <h3>{{ pendingTaskId ? missingTaskTitle : '尚未选择或创建用例集' }}</h3>
          <p v-if="pendingTaskId" class="empty-desc">{{ missingTaskDescription }}</p>
          <p v-else class="empty-desc">您可以基于 PRD 或接口需求文档一键自动推导六大策略测试用例，或新建空集手动录入。</p>
          <div class="empty-buttons">
            <button v-if="pendingTaskId" class="btn btn-secondary btn-md" @click="loadCaseSets">刷新用例集</button>
            <button class="btn btn-primary btn-md primary-cta" @click="openAiGenDrawer">
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 2v4M12 18v4M4.93 4.93l2.83 2.83M16.24 16.24l2.83 2.83M2 12h4M18 12h4M4.93 19.07l2.83-2.83M16.24 7.76l2.83-2.83"/></svg>
              PRD 用例推导向导
            </button>
            <button class="btn btn-secondary btn-md" @click="createEmptyCaseSet">
              + 新建空用例集
            </button>
          </div>
        </div>
      </main>
    </div>

    <ImportCasesExcelModal v-model:show="showImportExcel" :current-set="importCurrentSet" @imported="onCasesImported" />
    <CaseReviewDrawer
      v-model:show="reviewOpen"
      :set-id="currentSet?.id || ''"
      :set-name="currentSet?.name"
      :case-count="cases.length"
      :set-revision="loadedRevision"
      :has-unsaved-changes="hasUnsavedChanges"
      :busy="savingCases || loadingCases || confirmingSet"
      @reviewed="onAiReviewed"
    />
    <CaseReviewFlowDrawer
      v-model:show="reviewFlowOpen"
      :set-id="currentSet?.id || ''"
      :set-name="currentSet?.name"
      :case-set-status="currentSet?.status"
      :cases="cases"
      @restored="onReviewRestored"
    />
    <RequirementCoverageDrawer
      :key="currentSet?.id || ''"
      v-model:show="coverageOpen"
      :set-id="currentSet?.id || ''"
      :set-name="currentSet?.name"
      :baseline-id="currentSet?.requirement_baseline_id"
      :supplement-enabled="canSupplementBaseline"
      :supplementing="aiGen.supplementing"
      @linked="onRequirementLinked"
      @supplement="requestBaselineSupplement"
    />

    <!-- ─── 右侧滑出抽屉：PRD 用例推导向导 ─── -->
    <n-drawer v-model:show="aiGen.show" :width="drawerWidth" placement="right" :mask-closable="!aiGen.applying && !aiGen.supplementing" :close-on-esc="!aiGen.supplementing">
      <n-drawer-content title="PRD 用例智能推导向导" :closable="!aiGen.applying && !aiGen.supplementing">
        <div class="drawer-step-bar">
          <div class="step-badge" :class="{ active: aiGen.step === 1, done: aiGen.step === 2 }">
            <span class="step-idx">1</span>
            <span>PRD 需求与策略配置</span>
          </div>
          <span class="step-divider-line"></span>
          <div class="step-badge" :class="{ active: aiGen.step === 2 }">
            <span class="step-idx">2</span>
            <span>候选用例审核与采纳</span>
          </div>
        </div>

        <div v-show="aiGen.step === 1" class="drawer-body">
          <div class="field">
            <label class="field-label">需求来源</label>
            <div class="candidate-targets">
              <label class="candidate-target"><input v-model="aiGen.sourceMode" type="radio" value="text" :disabled="aiBusy" />粘贴需求文本</label>
              <label class="candidate-target"><input v-model="aiGen.sourceMode" type="radio" value="file" :disabled="aiBusy" />上传需求文件</label>
            </div>
          </div>
          <template v-if="aiGen.sourceMode === 'text'">
          <div class="field">
            <label class="field-label">PRD 需求预设模板</label>
            <n-select v-model:value="aiGen.preset" :options="presetOptions" :disabled="aiBusy" placeholder="可选示例，非真实需求来源" @update:value="onPresetChange" />
          </div>

          <div class="field">
            <label class="field-label">PRD 需求描述 / 业务规则 / 接口规范 <span class="req">*</span></label>
            <n-input v-model:value="aiGen.prdText" class="mono" type="textarea" :disabled="aiBusy" :autosize="{ minRows: 4, maxRows: 8 }" placeholder="粘贴需求文档段落、状态转移逻辑或 OpenAPI 规范..." />
          </div>
          </template>
          <div v-else class="field">
            <label class="field-label">需求文件（文本、Word、PDF 或 Excel）</label>
            <input ref="sourceFileInput" type="file" accept=".txt,.md,.csv,.json,.yaml,.yml,.xlsx,.docx,.pdf" class="source-file-input" aria-label="选择需求文件" :disabled="aiGen.sourceUploading || aiBusy" @change="uploadSourceFile" />
            <button class="btn btn-secondary btn-md" :disabled="aiGen.sourceUploading || aiBusy" @click="sourceFileInput?.click()">{{ aiGen.sourceUploading ? `上传中 ${aiGen.sourceUploadPercent}%…` : '选择需求文件' }}</button>
            <p v-if="aiGen.sourceUploading" class="field-hint" role="status">已上传 {{ aiGen.sourceUploadPercent }}%，等待服务端保存…</p>
            <p class="field-hint">{{ aiGen.sourceFileName || '尚未选择文件；支持文本、Markdown、CSV、DOCX、带文字层 PDF 和 XLSX，不支持扫描件 OCR。' }}</p>
          </div>

          <div class="divider-title">六策略生成配比</div>
          <div class="strategy-weight-grid">
            <label v-for="strategy in STRATEGY_OPTIONS" :key="strategy.key" class="strategy-weight-field">
              <span>{{ strategy.label }}</span>
              <input v-model.number="aiGen.strategyWeights[strategy.key]" type="number" min="0" max="100" step="1" :disabled="aiBusy" :aria-label="`${strategy.label}策略百分比`" />
              <span>%</span>
            </label>
          </div>
          <p class="field-hint" :class="{ 'strategy-weight-error': !strategyWeightsValid }" aria-live="polite">合计 {{ strategyWeightTotal }}%，须为 100%；填 0 可关闭策略。</p>

          <div class="divider-title">生成参数</div>
          <div class="form-row-3">
            <div class="field">
              <label class="field-label">用例规模 (<b class="mono">{{ aiGen.count }}</b> 条)</label>
              <n-slider v-model:value="aiGen.count" :min="1" :max="80" :step="1" :disabled="aiBusy" />
            </div>
            <p class="field-hint">生成结果仅为候选；审核并保存草稿后才能确认入库。</p>
          </div>

          <div class="divider-title">对比两个模型</div>
          <p class="field-hint"><router-link to="/model-compare" target="_blank" rel="noopener">在新页打开完整用例对比工作台</router-link>，保留当前草稿和候选，查看八字段左右对照、原文规则及逐条合并。下面保留原有整组候选采纳入口。</p>
          <div class="form-row">
            <div class="field">
              <label class="field-label">模型 A</label>
              <n-select v-model:value="aiGen.compareLeft" :options="compareProfileOptions" :disabled="aiBusy || aiGen.sourceUploading" placeholder="选择协议档" />
            </div>
            <div class="field">
              <label class="field-label">模型 B</label>
              <n-select v-model:value="aiGen.compareRight" :options="compareProfileOptions" :disabled="aiBusy || aiGen.sourceUploading" placeholder="选择另一个协议档" />
            </div>
          </div>
          <p class="field-hint">同一需求、同一策略配比并行生成。分数只说明这一轮候选的完整度和可执行性，不是长期排名。</p>
          <p v-if="compareProfileOptions.length < 2" class="field-hint">至少需要两个已启用 agent 用途的协议档。</p>
          <div v-if="aiGen.comparison" class="candidate-notices" role="status" aria-live="polite">
            <p v-if="aiGen.comparison.sourceTruncated" class="candidate-notice check-warning">来源已裁剪到前 20000 字符，不能据此认为需求被完整覆盖。</p>
            <p class="candidate-notice">{{ aiGen.comparison.comparison.summary }}</p>
            <article v-for="(run, index) in aiGen.comparison.runs" :key="run.profile_id || index" class="candidate-card">
              <div class="candidate-card-head">
                <span class="bold">{{ run.profile_name || '未命名协议档' }}</span>
                <span class="mono">{{ compareScoreText(index) }}</span>
              </div>
              <p v-if="run.error" class="candidate-notice check-error">{{ run.error.message }}</p>
              <p v-else class="field-hint">{{ compareIssueText(index) }} · {{ run.elapsed_ms }} ms · {{ run.items.length }} 条</p>
              <button v-if="run.ok" class="btn btn-secondary btn-md" type="button" :disabled="aiBusy" @click="adoptCompareRun(index)">采用这组候选</button>
            </article>
            <p v-if="aiGen.comparison.comparison.shared_points.length" class="field-hint">共有功能点：{{ aiGen.comparison.comparison.shared_points.join('、') }}</p>
            <p v-if="aiGen.comparison.comparison.only_a.length" class="field-hint">仅模型 A：{{ aiGen.comparison.comparison.only_a.join('、') }}</p>
            <p v-if="aiGen.comparison.comparison.only_b.length" class="field-hint">仅模型 B：{{ aiGen.comparison.comparison.only_b.join('、') }}</p>
          </div>
        </div>

        <div v-show="aiGen.step === 2" class="drawer-body">
          <!-- 候选阶段即展示自检与裁剪提示：不必保存入库后才发现缺项 -->
          <div v-if="aiGen.checks.length || aiGen.sourceTruncated || aiDroppedTotal" class="candidate-notices" role="status" aria-live="polite">
            <p v-if="aiGen.sourceTruncated" class="candidate-notice check-warning">
              需求超过 20000 字符，仅前 20000 字符参与生成；未读取部分可在下方补选原文。
            </p>
            <p v-if="aiDroppedTotal" class="candidate-notice check-warning">
              按所选策略整理：<template v-if="aiGen.droppedDuplicate">完全相同用例去重 {{ aiGen.droppedDuplicate }} 条，</template><template v-if="aiGen.droppedWording">仅措辞不同的近似重复整理 {{ aiGen.droppedWording }} 条，</template>策略不匹配丢弃 {{ aiGen.droppedUnknown }} 条，超出配额丢弃 {{ aiGen.droppedOverQuota }} 条。
            </p>
            <p v-for="check in aiGen.checks" :key="check.code" class="candidate-notice" :class="`check-${check.level}`">{{ check.message }}</p>
          </div>
          <CaseGenerationGaps
            v-if="aiGen.step === 2 && aiGen.candidates.length"
            :scope="aiGen.generationScope" :source-truncated="aiGen.sourceTruncated" :unread-text="unreadCandidateText"
            :disabled="aiGen.applying || aiGen.generating || aiGen.comparing || aiGen.coverageLoading || !!aiGen.appliedToSetId"
            :busy="aiGen.supplementing" :remaining="Math.max(0, 80 - aiGen.candidates.length)" :reset-key="aiGen.supplementReset"
            @supplement="runCandidateSupplement"
          />
          <div v-if="aiGen.lastSupplement" class="candidate-notices" role="status" aria-live="polite">
            <p class="candidate-notice">本次补生成返回 {{ aiGen.lastSupplement.count }} 条候选，尚未入库。</p>
            <p v-for="(check, index) in aiGen.lastSupplement.checks" :key="index" class="candidate-notice" :class="`check-${check.level}`">{{ check.message }}</p>
          </div>
          <div class="field">
            <div class="row-between">
              <label class="field-label">需求覆盖检查</label>
              <button
                class="btn btn-secondary btn-sm"
                type="button"
                :disabled="aiGen.coverageLoading || aiBusy"
                @click="runCoverageCheck"
              >
                {{ aiGen.coverageLoading ? '检查中…' : '检查需求覆盖' }}
              </button>
            </div>
            <p class="field-hint">额外调用一次模型，找出需求中未被候选覆盖的功能点；不修改候选内容。</p>
            <div v-if="aiGen.coverage" class="coverage-result" role="status" aria-live="polite">
              <p v-if="!aiGen.coverage.uncovered.length" class="coverage-ok">
                未发现明显未覆盖的功能点（已检查 {{ aiGen.coverage.caseCount }} 条候选）。
              </p>
              <template v-else>
                <p class="coverage-title">可能未覆盖 {{ aiGen.coverage.uncovered.length }} 处：</p>
                <ul class="coverage-list">
                  <li v-for="(item, index) in aiGen.coverage.uncovered" :key="index">
                    <strong>{{ item.requirement }}</strong>
                    <span v-if="item.reason" class="coverage-reason">{{ item.reason }}</span>
                  </li>
                </ul>
              </template>
              <p v-if="aiGen.coverage.notes" class="coverage-notes">{{ aiGen.coverage.notes }}</p>
            </div>
          </div>
          <div class="field">
            <label class="field-label">采纳目标</label>
            <div class="candidate-targets">
              <label v-if="canEditCases && (!aiGen.supplementSetId || aiGen.supplementSetId === currentSet?.id)" class="candidate-target"><input v-model="aiGen.target" type="radio" value="current" :disabled="aiBusy || !!aiGen.appliedToSetId" />追加到当前草稿「{{ currentSet?.name }}」</label>
              <label class="candidate-target"><input v-model="aiGen.target" type="radio" value="new" :disabled="aiBusy || !!aiGen.appliedToSetId" />新建草稿并保存候选</label>
            </div>
            <n-input v-if="aiGen.target === 'new'" v-model:value="aiGen.newSetName" :input-props="{ 'aria-label': '新草稿名称' }" placeholder="输入新草稿名称" />
          </div>
          <div class="row-between mb8">
            <span class="bold" style="font-size: var(--font-size-md)">候选用例列表 (共 {{ aiGen.candidates.length }} 条)</span>
            <button class="link-btn" :disabled="aiGen.applying || !!aiGen.appliedToSetId" @click="toggleAllCandidates">全选 / 全不选</button>
          </div>
          <div class="candidate-list custom-scroll">
            <article v-for="(cand, ci) in aiGen.candidates" :key="ci" class="candidate-card">
              <div class="candidate-card-head">
                <label><input v-model="cand.selected" type="checkbox" :disabled="aiGen.applying || !!aiGen.appliedToSetId" :aria-label="`采纳候选 ${ci + 1}`" />候选 {{ ci + 1 }}</label>
                <span v-if="candidateNeedsClarification(cand)" class="status-badge-amber">待澄清</span>
                <button class="link-btn danger" :disabled="aiGen.applying || !!aiGen.appliedToSetId" @click="aiGen.candidates.splice(ci, 1)">移除</button>
              </div>
              <fieldset class="candidate-fields" :disabled="aiGen.applying || !!aiGen.appliedToSetId">
                <div class="field"><label class="field-label">模块</label><n-input v-model:value="cand.module" :maxlength="100" :input-props="{ 'aria-label': `候选 ${ci + 1} 模块` }" /></div>
                <div class="field"><label class="field-label">子模块</label><n-input v-model:value="cand.submodule" :maxlength="100" :input-props="{ 'aria-label': `候选 ${ci + 1} 子模块` }" /></div>
                <div class="field candidate-wide"><label class="field-label">测试点描述</label><n-input v-model:value="cand.feature_point" type="textarea" :maxlength="100" :autosize="{ minRows: 2, maxRows: 4 }" :input-props="{ 'aria-label': `候选 ${ci + 1} 测试点描述` }" /></div>
                <div class="field candidate-wide"><label class="field-label">用例描述</label><n-input v-model:value="cand.name" type="textarea" :maxlength="200" :autosize="{ minRows: 2, maxRows: 4 }" :input-props="{ 'aria-label': `候选 ${ci + 1} 用例描述` }" /></div>
                <div class="field candidate-wide"><label class="field-label">前提条件</label><n-input v-model:value="cand.preconditions" type="textarea" :autosize="{ minRows: 2, maxRows: 4 }" :input-props="{ 'aria-label': `候选 ${ci + 1} 前提条件` }" /></div>
                <div class="field candidate-wide"><label class="field-label">操作步骤（每行一步）</label><n-input v-model:value="cand.stepsText" type="textarea" :autosize="{ minRows: 3, maxRows: 8 }" :input-props="{ 'aria-label': `候选 ${ci + 1} 操作步骤` }" /></div>
                <div class="field candidate-wide"><label class="field-label">预期结果</label><n-input v-model:value="cand.expected_result" type="textarea" :autosize="{ minRows: 2, maxRows: 5 }" :input-props="{ 'aria-label': `候选 ${ci + 1} 预期结果` }" /></div>
                <div class="field candidate-wide"><label class="field-label">用例分类</label><n-select v-model:value="cand.priority" :disabled="aiGen.applying || !!aiGen.appliedToSetId" :options="caseClassificationOptions(cand.priority)" :aria-label="`候选 ${ci + 1} 用例分类`" /></div>
                <details class="case-advanced candidate-wide">
                  <summary>高级信息：测试策略</summary>
                  <div class="field"><label class="field-label">测试策略（用于生成配比与质量检查）</label><n-select v-model:value="cand.strategy" :disabled="aiGen.applying || !!aiGen.appliedToSetId" :options="STRATEGIES.map(s => ({ label: s, value: s }))" :aria-label="`候选 ${ci + 1} 策略`" /></div>
                </details>
              </fieldset>
            </article>
          </div>
        </div>

        <template #footer>
          <div class="drawer-footer-row">
            <n-button v-if="aiGen.step === 2" :disabled="aiBusy || !!aiGen.appliedToSetId" @click="aiGen.step = 1">← 返回调整 PRD</n-button>
            <span v-else></span>
            <div class="row" style="gap: 8px">
              <n-button v-if="aiGen.appliedToSetId && !aiGen.applying" :disabled="savingCases" @click="moveCandidatesToNewDraft">{{ aiGen.rehomePending ? '返回当前草稿' : '改存新草稿' }}</n-button>
              <n-button :disabled="aiGen.applying || aiGen.supplementing" @click="aiGen.show = false">取消</n-button>
              <n-button v-if="aiGen.step === 1" :loading="aiGen.comparing" :disabled="aiGen.sourceUploading || aiBusy || !strategyWeightsValid || !canCompareModels" @click="runAiCompare()">对比两个模型</n-button>
              <n-button v-if="aiGen.step === 1" type="primary" :loading="aiGen.generating" :disabled="aiGen.sourceUploading || aiBusy || !strategyWeightsValid" @click="runAiGenerateCases()">
                {{ aiGen.generating ? '正在推导用例中…' : '推导候选用例 →' }}
              </n-button>
              <n-button v-else type="primary" :loading="aiGen.applying" :disabled="aiSelectedCount === 0 || aiBusy || (!!aiGen.appliedToSetId && !aiGen.rehomePending && saveConflict)" @click="commitAiCandidates">
                {{ aiGen.rehomePending ? `采纳并保存候选 (${aiSelectedCount} 条)` : aiGen.appliedToSetId ? (saveConflict ? '版本冲突，请先核对' : '重试保存候选') : `采纳并保存候选 (${aiSelectedCount} 条)` }}
              </n-button>
            </div>
          </div>
        </template>
      </n-drawer-content>
    </n-drawer>

    <!-- 弹窗与抽屉组件 (全居中显示) -->
    <n-dropdown
      trigger="manual"
      placement="bottom-start"
      :show="ctxMenu.show"
      :x="ctxMenu.x"
      :y="ctxMenu.y"
      :options="ctxMenuOptions"
      @select="handleCtxSelect"
      @clickoutside="closeCtxMenu"
    />

    <n-modal v-model:show="caseEdit.show" preset="card" :title="`${isCaseEditReadonly ? '用例详情' : '编辑用例'} ${caseEdit.code}`" class="center-dialog-card case-edit-dialog" style="width: 800px; max-width: calc(100vw - 32px)" :content-style="{ maxHeight: 'calc(100dvh - 180px)', overflowY: 'auto' }">
      <p class="case-edit-meta">用例编号 {{ caseEdit.code }}<span v-if="isCaseEditReadonly"> · 当前版本只读</span></p>
      <div class="form-row">
        <div class="field">
          <label class="field-label">模块</label>
          <n-input v-model:value="caseEdit.module" :readonly="isCaseEditReadonly" :maxlength="100" :input-props="{ 'aria-label': '编辑模块' }" placeholder="所属业务模块" />
        </div>
        <div class="field">
          <label class="field-label">子模块</label>
          <n-input v-model:value="caseEdit.submodule" :readonly="isCaseEditReadonly" :maxlength="100" :input-props="{ 'aria-label': '编辑子模块' }" placeholder="模块内的具体功能" />
        </div>
      </div>
      <div class="field">
        <label class="field-label">测试点描述</label>
        <n-input v-model:value="caseEdit.feature_point" :readonly="isCaseEditReadonly" type="textarea" :maxlength="100" :autosize="{ minRows: 2, maxRows: 4 }" :input-props="{ 'aria-label': '编辑测试点描述' }" placeholder="输入需要验证的功能或需求规则" />
      </div>
      <div class="field">
        <label class="field-label">用例描述 <span class="req">*</span></label>
        <n-input v-model:value="caseEdit.name" :readonly="isCaseEditReadonly" type="textarea" :maxlength="200" :autosize="{ minRows: 2, maxRows: 4 }" :input-props="{ 'aria-label': '编辑用例描述' }" placeholder="输入用例描述..." />
      </div>
      <div class="field">
        <label class="field-label">前提条件</label>
        <n-input v-model:value="caseEdit.preconditions" :readonly="isCaseEditReadonly" type="textarea" :autosize="{ minRows: 2, maxRows: 6 }" :input-props="{ 'aria-label': '编辑前提条件' }" placeholder="输入执行用例所需的状态、账号或测试数据..." />
      </div>
      <div class="field">
        <label class="field-label">操作步骤（每行一步）</label>
        <n-input v-model:value="caseEdit.stepsText" :readonly="isCaseEditReadonly" type="textarea" :autosize="{ minRows: 3, maxRows: 12 }" :input-props="{ 'aria-label': '编辑操作步骤' }" placeholder="每行输入一个操作步骤" />
      </div>
      <div class="field">
        <label class="field-label">预期结果 <span class="req">*</span></label>
        <n-input v-model:value="caseEdit.expected_result" :readonly="isCaseEditReadonly" type="textarea" :autosize="{ minRows: 2, maxRows: 8 }" :input-props="{ 'aria-label': '编辑预期结果' }" placeholder="输入可观察、可判定的预期结果..." />
      </div>
      <div class="field">
        <label class="field-label">用例分类</label>
        <n-select v-model:value="caseEdit.priority" :disabled="isCaseEditReadonly" :options="caseClassificationOptions(caseEdit.priority)" aria-label="编辑用例分类" />
      </div>
      <details class="case-advanced">
        <summary>高级信息：测试策略</summary>
        <div class="field">
          <label class="field-label">测试策略（用于生成配比与质量检查）</label>
          <n-select v-model:value="caseEdit.strategy" :disabled="isCaseEditReadonly" :options="STRATEGIES.map(s => ({ label: s, value: s }))" aria-label="编辑测试策略" />
        </div>
      </details>
      <template #footer>
        <div style="display: flex; justify-content: flex-end; gap: 8px">
          <n-button @click="caseEdit.show = false">{{ isCaseEditReadonly ? '关闭' : '取消' }}</n-button>
          <n-button v-if="!isCaseEditReadonly" type="primary" @click="saveCaseEdit">保存修改</n-button>
        </div>
      </template>
    </n-modal>

    <n-modal v-model:show="addCol.show" preset="card" title="新增用例扩展属性列" class="center-dialog-card" style="width: 440px; max-width: calc(100vw - 32px)">
      <div class="field">
        <label class="field-label">字段 Key (英文字母/下划线) <span class="req">*</span></label>
        <n-input v-model:value="addCol.key" class="mono" placeholder="如 env, api_path" />
      </div>
      <div class="field">
        <label class="field-label">列显示名称 <span class="req">*</span></label>
        <n-input v-model:value="addCol.name" placeholder="如 运行环境, 接口路径" />
      </div>
      <template #footer>
        <div style="display: flex; justify-content: flex-end; gap: 8px">
          <n-button @click="addCol.show = false">取消</n-button>
          <n-button type="primary" @click="confirmAddCol">确认添加</n-button>
        </div>
      </template>
    </n-modal>

    <n-modal v-model:show="nameDialog.show" preset="card" :title="nameDialog.title" class="center-dialog-card" style="width: 440px; max-width: calc(100vw - 32px)">
      <div class="field">
        <label class="field-label">{{ nameDialog.label }} <span class="req">*</span></label>
        <n-input v-model:value="nameDialog.value" placeholder="请输入名称" autofocus @keyup.enter="confirmNameDialog" />
      </div>
      <template #footer>
        <div style="display: flex; justify-content: flex-end; gap: 8px">
          <n-button @click="nameDialog.show = false">取消</n-button>
          <n-button type="primary" :loading="nameDialogBusy" @click="confirmNameDialog">确认</n-button>
        </div>
      </template>
    </n-modal>

    <GenerationRecordsDrawer :show="recordsOpen" :task-id="recordTaskId" :initial-history="route.query.history === '1'" @update:show="setRecordsOpen" @resume="resumeRecordedJob" @open-set="openRecordedSet" />

    <n-modal v-model:show="p0Waiver.show" preset="card" title="P0 未覆盖，确认前需说明" class="center-dialog-card" style="width: 480px; max-width: calc(100vw - 32px)">
      <p class="field-hint">这些 P0 编号还没有对应用例：{{ p0Waiver.missing }}。可以补用例后再确认，或写下至少 4 个字的豁免原因。</p>
      <div class="field" style="margin-top: 12px">
        <label class="field-label" for="p0-waiver-reason">豁免原因 <span class="req">*</span></label>
        <n-input id="p0-waiver-reason" v-model:value="p0Waiver.reason" type="textarea" placeholder="例如：本轮范围不含撤回，下个版本补用例" :autosize="{ minRows: 3, maxRows: 6 }" />
      </div>
      <template #footer>
        <div style="display: flex; justify-content: flex-end; gap: 8px">
          <n-button @click="p0Waiver.show = false">取消</n-button>
          <n-button type="primary" :loading="confirmingSet" :disabled="p0Waiver.reason.trim().length < 4" @click="confirmWithWaiver">确认入库</n-button>
        </div>
      </template>
    </n-modal>
  </div>
</template>

<script setup lang="ts">
import { copyText } from '../utils/clipboard'
import { ref, computed, reactive, onMounted, onUnmounted, watch, nextTick } from 'vue'
import { useRoute, useRouter, onBeforeRouteLeave } from 'vue-router'
import { useMessage, useDialog, type DropdownOption } from 'naive-ui'
import { api } from '../api/http'
import type { CaseSet, TestCase, TestCaseInput, TestCaseCheck, CaseAiJobDetail, CaseCompareResult, CaseCoverageResult, CaseGenerateInput, CaseGenerationScope, ColumnSchemaItem, Profile, TaskStatus } from '../api/types'
import { highlightText, renderIcon } from '../utils/render'
import CaseReviewDrawer from '../components/drawers/CaseReviewDrawer.vue'
import CaseReviewFlowDrawer from '../components/drawers/CaseReviewFlowDrawer.vue'
import RequirementCoverageDrawer from '../components/drawers/RequirementCoverageDrawer.vue'
import ImportCasesExcelModal from '../components/modals/ImportCasesExcelModal.vue'
import GenerationRecordsDrawer from '../components/drawers/GenerationRecordsDrawer.vue'
import CaseGenerationGaps from '../components/cases/CaseGenerationGaps.vue'
import AgentGenerationScopePanel from '../components/cases/AgentGenerationScopePanel.vue'
import { getErrorMessage, getErrorStatus, getErrorFields } from '../utils/error'
import { caseClassificationLabel, caseClassificationOptions, type CaseClassification } from '../utils/caseClassification'
import { supplementSource, SUPPLEMENT_MAX_CASES, SUPPLEMENT_SOURCE_LIMIT } from '../utils/caseSupplement'

/** 六策略仅用于测试设计与质量检查，业务分类沿用 priority 存储键。 */
type CaseStrategy = '正向' | '反向' | '边界' | '状态迁移' | '场景' | '等价类'
type CasePriority = CaseClassification

/** 页面编辑字段与服务端原始行并存，保存时保留未直接展示的固定字段。 */
interface ExtendedTestCase {
  id: string
  set_id?: string
  code: string
  name: string
  module: string
  submodule: string
  feature_point: string
  strategy: CaseStrategy
  priority: CasePriority
  preconditions: string
  expected_result: string
  steps?: string[]
  target_dataset_id?: string
  checked?: boolean
  extras?: Record<string, unknown>
  source?: TestCase
}

/** 扩展列沿用服务端完整定义，包含排序和必填属性。 */
type CustomColumn = ColumnSchemaItem

type CtxMenuType = 'file' | 'folder' | 'row'

const STRATEGIES: CaseStrategy[] = ['正向', '反向', '边界', '等价类', '状态迁移', '场景']
const STRATEGY_OPTIONS = [
  { label: '正向', key: 'positive', weight: 40 },
  { label: '反向', key: 'negative', weight: 25 },
  { label: '边界', key: 'boundary', weight: 15 },
  { label: '等价类', key: 'equivalence', weight: 10 },
  { label: '状态迁移', key: 'state', weight: 5 },
  { label: '场景', key: 'scenario', weight: 5 },
] as const

// ─── 右键菜单 SVG 图标辅助渲染 ───
const message = useMessage()
const dialog = useDialog()
const route = useRoute()
const router = useRouter()
const recordsOpen = ref(route.query.view === 'records')
let recordSetRequest = 0
const recordTaskId = computed(() => typeof route.query.record_task_id === 'string' ? route.query.record_task_id : undefined)

/** 记录深链与集合选择参数分开；关闭面板不会重新加载或清空当前草稿。 */
function setRecordsOpen(show: boolean) {
  recordsOpen.value = show
  const query = { ...route.query }
  if (show) query.view = 'records'
  else {
    ++recordSetRequest
    if (query.view === 'records') delete query.view
    delete query.record_task_id
    delete query.history
  }
  void router.replace({ path: route.path, query, hash: route.hash }).catch(err => {
    message.warning(getErrorMessage(err, '生成记录地址同步失败，当前用例修改仍保留'))
  })
}
watch(() => route.query.view, value => { recordsOpen.value = value === 'records' })

const treeSearch = ref('')
const gridSearch = ref('')
const caseTreeCollapsed = ref(false)
const expandCaseText = ref(false)
const caseSets = ref<CaseSet[]>([])
const activeSetId = ref('')
const cases = ref<ExtendedTestCase[]>([])
const savingCases = ref(false)
const loadingCases = ref(false)
const loadedSetId = ref('')
const loadedRevision = ref<number | null>(null)
const saveConflict = ref(false)
let loadVersion = 0
let saveRequest: Promise<boolean> | null = null
const justSaved = ref(false)
const hasUnsavedChanges = ref(false)
const showImportExcel = ref(false)
const confirmingSet = ref(false)
const p0Waiver = reactive({ show: false, missing: '', reason: '' })
const filterStrategy = ref('')
const reviewOpen = ref(false)
const reviewFlowOpen = ref(false)
const coverageOpen = ref(false)
const selectedCaseIds = ref<string[]>([])
const editingCell = ref<{ row: ExtendedTestCase; field: string; original: string } | null>(null)
const focusedCell = ref<{ rowIdx: number; field: string } | null>(null)
const tableContainerRef = ref<HTMLElement | null>(null)

// ─── 更多操作下拉菜单配置 ───
const moreMenuOptions = computed<DropdownOption[]>(() => [
  {
    label: '导出为 Excel (XLSX)',
    key: 'export-excel',
    icon: renderIcon(['M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z', 'M14 2v6h6']),
  },
  {
    label: '导出为 XMind 脑图',
    key: 'export-xmind',
    icon: renderIcon(['M18 6L6 18', 'M6 6l12 12']),
  },
])

function handleMoreMenuSelect(key: string) {
  if (key === 'export-excel') exportExcel()
  else if (key === 'export-xmind') exportXMind()
}

// ─── 侧边栏拖拽调宽 ───
const TREE_W_KEY = 'ae_ft_w_cases_nordic'
const treeWidth = ref(Math.min(500, Math.max(200, +(localStorage.getItem(TREE_W_KEY) || 280))))
const treeResizing = ref(false)

function applyTreeWidth(w: number) {
  treeWidth.value = Math.min(500, Math.max(200, Math.round(w)))
}

let stopTreeResize: (() => void) | null = null
function startTreeResize(e: MouseEvent) {
  e.preventDefault()
  stopTreeResize?.()
  treeResizing.value = true
  const startX = e.clientX
  const startW = treeWidth.value
  const move = (ev: MouseEvent) => applyTreeWidth(startW + ev.clientX - startX)
  const up = () => {
    treeResizing.value = false
    localStorage.setItem(TREE_W_KEY, String(treeWidth.value))
    window.removeEventListener('mousemove', move)
    window.removeEventListener('mouseup', up)
    stopTreeResize = null
  }
  stopTreeResize = up
  window.addEventListener('mousemove', move)
  window.addEventListener('mouseup', up)
}

function resetTreeWidth() {
  applyTreeWidth(280)
  localStorage.setItem(TREE_W_KEY, '280')
  message.info('侧栏宽度已复位为 280px')
}

const drawerWidth = computed(() => (typeof window !== 'undefined' && window.innerWidth <= 720 ? '100%' : 640))

interface TreeFolder {
  id: string
  name: string
  open: boolean
  items: CaseSet[]
}
const folders = ref<TreeFolder[]>([{ id: 'cases', name: '用例集目录', open: true, items: [] }])

const currentSet = computed<CaseSet | undefined>(() => caseSets.value.find((s: CaseSet) => s.id === activeSetId.value))
/** 导入当前集必须使用已加载的修订号；未保存编辑只能导入为新集。 */
const importCurrentSet = computed<CaseSet | null>(() => {
  const set = currentSet.value
  if (!set || hasUnsavedChanges.value || loadedSetId.value !== set.id || loadedRevision.value === null) return null
  return { ...set, revision: loadedRevision.value }
})

async function onCasesImported(setId: string) {
  await loadCaseSets()
  requestSelectCaseSet(setId)
}
const missingTaskStatus = ref<TaskStatus | 'missing' | 'unavailable' | null>(null)
const pendingTaskId = computed(() => {
  const taskId = route.query.task_id
  return typeof taskId === 'string' && !caseSets.value.some(s => s.task_id === taskId) ? taskId : ''
})
const missingTaskTitle = computed(() => {
  if (missingTaskStatus.value === 'failed') return '测试用例生成失败'
  if (missingTaskStatus.value === 'cancelled') return '测试用例生成已取消'
  if (missingTaskStatus.value === 'unavailable') return '暂时无法获取任务状态'
  if (missingTaskStatus.value === 'missing' || ['succeeded', 'awaiting_case_confirm'].includes(missingTaskStatus.value || '')) return '未找到关联用例集'
  return '测试用例生成中'
})
const missingTaskDescription = computed(() => {
  const id = pendingTaskId.value
  if (missingTaskStatus.value === 'failed') return `任务 ${id} 已失败，请打开生成记录查看原因或重新生成。`
  if (missingTaskStatus.value === 'cancelled') return `任务 ${id} 已取消，不会再生成用例集。`
  if (missingTaskStatus.value === 'unavailable') return `暂时无法读取任务 ${id}，请稍后刷新。`
  if (missingTaskStatus.value === 'missing') return `未找到任务 ${id}，请检查任务链接。`
  if (['succeeded', 'awaiting_case_confirm'].includes(missingTaskStatus.value || '')) return `任务 ${id} 没有可访问的用例集。`
  return `任务 ${id} 尚未生成对应用例集，完成后刷新即可查看草稿。`
})
function caseSetStatusLabel(status: CaseSet['status']): string {
  return status === 'confirmed' ? '已入库' : status === 'cancelled' ? '已废弃' : '草稿'
}

/** 确认期限已过时，接口会拒绝保存、确认和废弃；页面不能继续表现成可编辑草稿。 */
function confirmationDeadlinePassed(set: { status?: string; expires_at?: string | null } | undefined): boolean {
  if (!set || set.status !== 'generated' || !set.expires_at) return false
  const deadline = new Date(set.expires_at).getTime()
  return Number.isFinite(deadline) && deadline <= Date.now()
}

const confirmationExpired = computed(() => confirmationDeadlinePassed(currentSet.value))
const canEditCases = computed(() => currentSet.value?.status === 'generated'
  && !confirmationExpired.value
  && loadedSetId.value === activeSetId.value && !loadingCases.value && !confirmingSet.value)
const readonlyHint = computed(() => {
  if (!currentSet.value || canEditCases.value) return null
  if (currentSet.value.status === 'cancelled') return { label: '已废弃只读', title: '已废弃的草稿只读，不能再确认入库' }
  if (confirmationExpired.value) return { label: '确认已超时', title: '确认期限已过，不能再入库或废弃，请重新生成' }
  if (currentSet.value.status === 'confirmed') return { label: '已入库只读', title: '已确认入库的用例集为只读；如需修改请重新生成或导入草稿' }
  return null
})

const countdownHours = computed(() => {
  const expires = currentSet.value?.expires_at || (currentSet.value as any)?.confirm_deadline
  if (!expires || confirmationExpired.value) return null
  const deadline = new Date(expires).getTime()
  const now = Date.now()
  const diff = deadline - now
  if (diff <= 0) return 0
  return Math.max(1, Math.round(diff / 3600000))
})

// 六大策略分布
const strategyDistribution = computed(() => {
  const map: Record<string, number> = {}
  STRATEGIES.forEach(s => { map[s] = 0 })
  cases.value.forEach(c => {
    if (map[c.strategy] !== undefined) map[c.strategy]++
  })
  return map
})
const isSixStrategyCovered = computed(() => STRATEGIES.every(s => (strategyDistribution.value[s] || 0) > 0))
// 完整性提示覆盖步骤与显式待澄清；最终入库门禁始终由后端重新读取实际行决定。
/** 草稿与候选共用显式待澄清识别，避免把业务状态词误判为占位。 */
function hasClarificationMarker(value: string) {
  // 仅识别完整占位词或显式「待澄清：」标记，不误判「验证待确认状态」等业务描述。
  return /^(待澄清|待确认|待补全|待定|tbd|todo)$/i.test(value.trim())
    || /^\s*(?:\d+[.)、]\s*)?(?:待澄清|待确认|待补全|待定|tbd|todo)\s*[:：]/im.test(value)
}
const pendingCompleteCount = computed(() => cases.value.filter(c => !c.name.trim() || !c.expected_result.trim()
  || !c.steps?.some(step => step.trim())
  || [c.name, c.expected_result, c.source?.test_type || '', ...(c.steps || [])].some(hasClarificationMarker)).length)
const missingStepsCount = computed(() => cases.value.filter(c => !c.steps?.some(step => step.trim())).length)
const qualityChecks = computed(() => (currentSet.value?.checks || []).filter(check => check.kind !== 'ai_review'))
const currentAiReview = computed(() => [...(currentSet.value?.checks || [])].reverse().find(check => check.kind === 'ai_review'))
const aiReviewNeedsWork = computed(() => !!currentAiReview.value && (hasUnsavedChanges.value
  || !Number.isInteger(currentAiReview.value.revision) || currentAiReview.value.revision !== loadedRevision.value
  || currentAiReview.value.verdict !== 'pass' || !Number.isFinite(currentAiReview.value.score)
  || (currentAiReview.value.score || 0) < 80 || (currentAiReview.value.score || 0) > 100
  || currentAiReview.value.case_count !== cases.value.length))
const aiReviewStatus = computed(() => {
  // 旧评审无修订号同样视为过期，避免用户误把历史高分当成本轮通过。
  const review = currentAiReview.value
  if (!review) return ''
  if (hasUnsavedChanges.value) return 'AI 评审仅适用于已保存版本，当前修改尚未评审'
  if (!Number.isInteger(review.revision) || review.revision !== loadedRevision.value) return 'AI 评审已过期，请对当前修订重新评审后入库'
  if (review.case_count !== cases.value.length) return 'AI 评审未覆盖当前全部用例，请重新评审'
  return aiReviewNeedsWork.value ? `AI 评审未通过（${review.score ?? '—'} 分），请修复后重评`
    : `AI 评审通过（${review.score} 分）`
})

/** 仅同步当前已加载修订的真实评审响应，旧请求不能改写新选择的质量提示。 */
function onAiReviewed(setId: string, review: Awaited<ReturnType<typeof api.cases.reviewSet>>): void {
  if (setId !== loadedSetId.value || !Number.isInteger(review.revision) || review.revision !== loadedRevision.value) return
  const set = caseSets.value.find(item => item.id === setId)
  if (!set) return
  set.checks = [...(set.checks || []).filter(check => check.kind !== 'ai_review'), { kind: 'ai_review', ...review }]
}

// ─── 分页与即时搜索过滤 (Pagination & Instant Filter) ───
const page = ref(1)
const pageSize = ref(20)

const displayedCases = computed(() => {
  let list = cases.value
  if (filterStrategy.value) {
    list = list.filter(c => c.strategy === filterStrategy.value)
  }
  const q = gridSearch.value.trim().toLowerCase()
  if (q) {
    list = list.filter(c =>
      c.code.toLowerCase().includes(q) ||
      c.name.toLowerCase().includes(q) ||
      c.module.toLowerCase().includes(q) ||
      c.submodule.toLowerCase().includes(q) ||
      c.feature_point.toLowerCase().includes(q) ||
      c.strategy.toLowerCase().includes(q) ||
      c.priority.toLowerCase().includes(q) ||
      c.preconditions.toLowerCase().includes(q) ||
      (c.steps || []).some(step => step.toLowerCase().includes(q)) ||
      c.expected_result.toLowerCase().includes(q) ||
      (c.extras && Object.values(c.extras).some(v => String(v).toLowerCase().includes(q))),
    )
  }
  return list
})

// 监听搜索或策略筛选变化，自动重置页码为 1
watch([gridSearch, filterStrategy], () => {
  page.value = 1
})

const totalPages = computed(() => Math.max(1, Math.ceil(displayedCases.value.length / pageSize.value)))

// 当前页切片
const pagedCases = computed(() => {
  const start = (page.value - 1) * pageSize.value
  return displayedCases.value.slice(start, start + pageSize.value)
})

function getOriginalCaseIndex(c: ExtendedTestCase): number {
  return cases.value.findIndex(item => item.id === c.id)
}
function getDisplayedIndex(c: ExtendedTestCase): number {
  return displayedCases.value.findIndex(item => item.id === c.id)
}

function clearAllFilters() {
  gridSearch.value = ''
  filterStrategy.value = ''
  page.value = 1
}

function checkAllDisplayedCases() {
  selectedCaseIds.value = displayedCases.value.map(c => c.id || c.code)
}

function highlightMatch(text: string): string {
  return highlightText(text, gridSearch.value)
}

// ─── 键盘流网格导航 (Keyboard Flow) ───
const NAV_FIELDS = computed(() => {
  // 导航与八个业务字段的实际表头顺序一致，步骤在完整编辑窗口中处理。
  const base = ['chk', 'code', 'module', 'submodule', 'feature_point', 'name', 'preconditions', 'steps', 'expected_result', 'priority']
  const extras = customCols.value.map(c => c.key)
  return [...base, ...extras]
})

function isCellCursor(c: ExtendedTestCase, field: string): boolean {
  if (!focusedCell.value) return false
  const idx = getDisplayedIndex(c)
  return focusedCell.value.rowIdx === idx && focusedCell.value.field === field
}

function setCellCursor(c: ExtendedTestCase, field: string) {
  // 已入库用例集为只读：不再点亮单元格光标，避免暗示「可以编辑」。
  if (!canEditCases.value) return
  const idx = getDisplayedIndex(c)
  focusedCell.value = { rowIdx: idx, field }
}

function handleCellClick(c: ExtendedTestCase, field: string) {
  setCellCursor(c, field)
  editCell(c, field)
}

function onWorkbenchKeydown(e: KeyboardEvent) {
  if (editingCell.value) {
    if (e.key === 'Escape') {
      cancelEditing()
      e.preventDefault()
    }
    return
  }

  // 快捷键 ⌘F 聚焦表内搜索
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'f') {
    e.preventDefault()
    const input = document.querySelector('.table-search-input') as HTMLInputElement
    input?.focus()
    input?.select()
    return
  }

  // 只读（已入库）用例集不参与网格键盘流，保留 ⌘F 搜索能力。
  if (!canEditCases.value) return

  // 网格导航只接管网格本身的按键，不吞掉搜索输入或详情按钮的默认行为。
  if (e.target !== tableContainerRef.value) return

  if (!focusedCell.value) {
    if (['ArrowDown', 'ArrowUp', 'ArrowLeft', 'ArrowRight'].includes(e.key) && displayedCases.value.length) {
      focusedCell.value = { rowIdx: 0, field: 'name' }
      e.preventDefault()
    }
    return
  }

  const { rowIdx, field } = focusedCell.value
  const fields = NAV_FIELDS.value
  const fIdx = fields.indexOf(field)

  switch (e.key) {
    case 'ArrowUp':
      if (rowIdx > 0) {
        const nextIdx = rowIdx - 1
        focusedCell.value = { rowIdx: nextIdx, field }
        const targetPage = Math.floor(nextIdx / pageSize.value) + 1
        if (targetPage !== page.value) page.value = targetPage
        e.preventDefault()
      }
      break
    case 'ArrowDown':
      if (rowIdx < displayedCases.value.length - 1) {
        const nextIdx = rowIdx + 1
        focusedCell.value = { rowIdx: nextIdx, field }
        const targetPage = Math.floor(nextIdx / pageSize.value) + 1
        if (targetPage !== page.value) page.value = targetPage
        e.preventDefault()
      }
      break
    case 'ArrowLeft':
      if (fIdx > 0) {
        focusedCell.value = { rowIdx, field: fields[fIdx - 1] }
        e.preventDefault()
      }
      break
    case 'ArrowRight':
      if (fIdx < fields.length - 1) {
        focusedCell.value = { rowIdx, field: fields[fIdx + 1] }
        e.preventDefault()
      }
      break
    case 'Tab':
      e.preventDefault()
      if (e.shiftKey) {
        if (fIdx > 0) focusedCell.value = { rowIdx, field: fields[fIdx - 1] }
        else if (rowIdx > 0) {
          const nextIdx = rowIdx - 1
          focusedCell.value = { rowIdx: nextIdx, field: fields[fields.length - 1] }
          const targetPage = Math.floor(nextIdx / pageSize.value) + 1
          if (targetPage !== page.value) page.value = targetPage
        }
      } else {
        if (fIdx < fields.length - 1) focusedCell.value = { rowIdx, field: fields[fIdx + 1] }
        else if (rowIdx < displayedCases.value.length - 1) {
          const nextIdx = rowIdx + 1
          focusedCell.value = { rowIdx: nextIdx, field: fields[0] }
          const targetPage = Math.floor(nextIdx / pageSize.value) + 1
          if (targetPage !== page.value) page.value = targetPage
        }
      }
      break
    case ' ':
      e.preventDefault()
      if (displayedCases.value[rowIdx]) {
        toggleCaseChecked(displayedCases.value[rowIdx])
      }
      break
    case 'Enter':
      e.preventDefault()
      if (displayedCases.value[rowIdx] && !['chk', 'row_no', 'code'].includes(field)) {
        editCell(displayedCases.value[rowIdx], field)
      }
      break
  }
}

/** 多行用例高度不固定，按真实单元格位置滚动，不再假设每行只有 48px。 */
async function scrollToFocusedRow(idx: number) {
  await nextTick()
  const container = tableContainerRef.value
  const cursor = container?.querySelector<HTMLElement>('.cell-cursor')
  if (!container || !cursor || focusedCell.value?.rowIdx !== idx) return
  const bounds = container.getBoundingClientRect()
  const cellBounds = cursor.getBoundingClientRect()
  const headerHeight = container.querySelector('thead')?.getBoundingClientRect().height || 0
  if (cellBounds.top < bounds.top + headerHeight) container.scrollTop += cellBounds.top - bounds.top - headerHeight
  else if (cellBounds.bottom > bounds.bottom) container.scrollTop += cellBounds.bottom - bounds.bottom
  // 左侧辅助列固定；业务单元格应滚到固定列之后，避免光标被编号盖住。
  const pinnedWidth = (container.querySelector('.sticky-check')?.getBoundingClientRect().width || 0)
    + (container.querySelector('.sticky-code')?.getBoundingClientRect().width || 0)
  if (!['chk', 'code'].includes(focusedCell.value.field)) {
    if (cellBounds.left < bounds.left + pinnedWidth) container.scrollLeft += cellBounds.left - bounds.left - pinnedWidth
    else if (cellBounds.right > bounds.right) container.scrollLeft += cellBounds.right - bounds.right
  }
}

watch(focusedCell, cell => { if (cell) void scrollToFocusedRow(cell.rowIdx) })

const filteredFolders = computed(() => {
  const keyword = treeSearch.value.trim().toLowerCase()
  if (!keyword) return folders.value
  return folders.value.map(folder => ({
    ...folder,
    items: folder.items.filter((item: CaseSet) => item.name.toLowerCase().includes(keyword)),
  })).filter(folder => folder.items.length > 0)
})

// 自定义列
const customColsMap = ref<Record<string, CustomColumn[]>>({})
const customCols = computed<CustomColumn[]>(() => {
  const s = currentSet.value
  return s ? customColsMap.value[s.id] || [] : []
})

function getCaseExtra(c: ExtendedTestCase, key: string): string {
  return String(c.extras?.[key] ?? '')
}

// 批量勾选
const isCurrentPageAllChecked = computed(() => pagedCases.value.length > 0 && pagedCases.value.every(c => isCaseChecked(c)))
const lastCheckedCaseIdx = ref<number>(-1)

function isCaseChecked(c: ExtendedTestCase): boolean {
  const id = c.id || c.code
  return selectedCaseIds.value.includes(id)
}

function toggleCaseChecked(c: ExtendedTestCase) {
  const id = c.id || c.code
  const idx = selectedCaseIds.value.indexOf(id)
  if (idx >= 0) selectedCaseIds.value.splice(idx, 1)
  else selectedCaseIds.value.push(id)
}

function toggleCurrentPageCasesDirect() {
  const target = !isCurrentPageAllChecked.value
  pagedCases.value.forEach(c => {
    const id = c.id || c.code
    const idx = selectedCaseIds.value.indexOf(id)
    if (target && idx < 0) selectedCaseIds.value.push(id)
    else if (!target && idx >= 0) selectedCaseIds.value.splice(idx, 1)
  })
}

function handleCaseCheckClick(c: ExtendedTestCase, e: MouseEvent) {
  const currentIdx = getDisplayedIndex(c)
  const isCurrentlyChecked = isCaseChecked(c)
  if (e.shiftKey && lastCheckedCaseIdx.value !== -1 && lastCheckedCaseIdx.value !== currentIdx) {
    const start = Math.min(lastCheckedCaseIdx.value, currentIdx)
    const end = Math.max(lastCheckedCaseIdx.value, currentIdx)
    const targetChecked = !isCurrentlyChecked
    for (let i = start; i <= end; i++) {
      const item = displayedCases.value[i]
      if (item) {
        const id = item.id || item.code
        const existIdx = selectedCaseIds.value.indexOf(id)
        if (targetChecked && existIdx < 0) selectedCaseIds.value.push(id)
        else if (!targetChecked && existIdx >= 0) selectedCaseIds.value.splice(existIdx, 1)
      }
    }
  } else {
    toggleCaseChecked(c)
    lastCheckedCaseIdx.value = currentIdx
  }
}

function uncheckAllCases() {
  selectedCaseIds.value = []
  lastCheckedCaseIdx.value = -1
}

function batchDeleteCases() {
  if (!canEditCases.value) return
  const count = selectedCaseIds.value.length
  if (!count) return
  dialog.warning({
    title: '批量删除用例确认',
    content: `确认删除已选的 ${count} 条用例？保存后将同步生效。`,
    positiveText: '确认删除',
    negativeText: '取消',
    onPositiveClick: () => {
      cases.value = cases.value.filter(c => !selectedCaseIds.value.includes(c.id || c.code))
      selectedCaseIds.value = []
      hasUnsavedChanges.value = true
      const maxPage = Math.max(1, Math.ceil(displayedCases.value.length / pageSize.value))
      if (page.value > maxPage) {
        page.value = maxPage
      }
      message.info(`已删除 ${count} 条用例，点击“保存修改”后落库`)
    },
  })
}

// 单元格即时编辑
function editCell(row: ExtendedTestCase, field: string) {
  // 步骤是多行数组，不能走单值恢复逻辑；只读版本也允许查看完整步骤。
  if (field === 'steps') {
    openCaseEditModal(getOriginalCaseIndex(row))
    return
  }
  if (!canEditCases.value) return
  const original = String((row as any)[field] ?? (row.extras ? row.extras[field] : '') ?? '')
  editingCell.value = { row, field, original }
  void nextTick(() => tableContainerRef.value?.querySelector<HTMLElement>('.inline-input, .inline-select')?.focus())
}

/** 键盘结束编辑后回到网格；失焦提交不抢走其他表单或新单元格的焦点。 */
function finishEditing(event?: Event) {
  if (!editingCell.value) return
  editingCell.value = null
  hasUnsavedChanges.value = true
  if (event instanceof KeyboardEvent) void nextTick(() => tableContainerRef.value?.focus({ preventScroll: true }))
}

function cancelEditing() {
  const cell = editingCell.value
  if (cell) {
    if (cell.field in cell.row) {
      (cell.row as any)[cell.field] = cell.original
    } else if (cell.row.extras) {
      cell.row.extras[cell.field] = cell.original
    }
  }
  editingCell.value = null
  void nextTick(() => {
    // 取消会卸载当前编辑器，只在未跳到其他控件时恢复键盘流。
    if (document.activeElement === document.body) tableContainerRef.value?.focus({ preventScroll: true })
  })
}

async function selectCaseSet(id: string) {
  if (confirmingSet.value) return
  activeSetId.value = id
  editingCell.value = null
  selectedCaseIds.value = []
  page.value = 1
  gridSearch.value = ''
  filterStrategy.value = ''
  focusedCell.value = null
  if (!id) {
    loadVersion += 1
    loadedSetId.value = ''
    loadedRevision.value = null
    loadingCases.value = false
    cases.value = []
    hasUnsavedChanges.value = false
    return
  }
  await loadCases(id)
}

function requestSelectCaseSet(id: string, after?: () => void) {
  if (caseEdit.value.show) {
    message.warning('请先保存或关闭当前用例编辑窗口')
    return
  }
  if (id === activeSetId.value) {
    after?.()
    return
  }
  if (!hasUnsavedChanges.value) {
    void selectCaseSet(id).then(() => after?.())
    return
  }
  dialog.warning({
    title: '存在未保存的用例修改',
    content: '当前用例集有未落库的编辑，切换前请选择处理方式。',
    positiveText: '保存并切换',
    negativeText: '放弃修改',
    onPositiveClick: async () => {
      if (!await persistCases() || hasUnsavedChanges.value) return false
      await selectCaseSet(id)
      after?.()
    },
    onNegativeClick: () => {
      if (aiGen.value.appliedToSetId === activeSetId.value) {
        aiGen.value.appliedToSetId = ''
        aiGen.value.rehomePending = false
        aiGen.value.appliedCaseIds = []
        aiGen.value.appliedBaseSnapshot = ''
      }
      void selectCaseSet(id).then(() => after?.())
    },
  })
}

function createEmptyCaseSet() {
  openNameDialog('新建空用例集', '用例集名称', '新用例集', async (val) => {
    const created = await api.cases.createSet({ name: val })
    await loadCaseSets()
    requestSelectCaseSet(created.id)
    message.success(`已创建「${created.name}」`)
  })
}

function buildEmptyCase(): ExtendedTestCase {
  const nextNum = cases.value.length + 1
  const code = `TC-${String(nextNum).padStart(3, '0')}`
  return {
    id: `temp-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
    set_id: activeSetId.value,
    code,
    name: '',
    module: '通用',
    submodule: '',
    feature_point: '',
    strategy: '正向',
    priority: 'HX',
    preconditions: '',
    steps: [],
    expected_result: '',
    target_dataset_id: undefined,
    extras: {},
  }
}

function addCase() {
  if (!canEditCases.value) return
  const newCase = buildEmptyCase()
  cases.value.push(newCase)
  hasUnsavedChanges.value = true
  const newPage = Math.ceil(displayedCases.value.length / pageSize.value)
  page.value = Math.max(1, newPage)
  nextTick(() => {
    editCell(newCase, 'name')
  })
  message.info('已新增用例行，填写后点击“保存修改”落库')
}

function deleteCase(idx: number) {
  if (!canEditCases.value) return
  cases.value.splice(idx, 1)
  hasUnsavedChanges.value = true
  const maxPage = Math.max(1, Math.ceil(displayedCases.value.length / pageSize.value))
  if (page.value > maxPage) {
    page.value = maxPage
  }
  message.info('已删除用例行，保存后生效')
}

/** 固定字段使用契约名称；扩展键与未展示的固定字段完整保留。 */
function casePayload(c: ExtendedTestCase): TestCaseInput {
  return {
    ...c.source,
    ...c.extras,
    id: c.id.startsWith('temp-') ? undefined : c.id,
    code: c.code,
    name: c.name,
    module: c.module,
    submodule: c.submodule,
    feature_point: c.feature_point,
    strategy: c.strategy,
    priority: c.priority,
    precondition: c.preconditions,
    steps: c.steps?.join('\n') || '',
    expected: c.expected_result,
    ...(c.target_dataset_id ? { target_dataset_id: c.target_dataset_id } : {}),
  }
}

/** 保存使用提交时快照；并发调用共享结果，迟到响应仅更新相同视图。 */
async function persistCases(): Promise<boolean> {
  if (saveRequest) return saveRequest
  const set = currentSet.value
  if (!set || set.status !== 'generated' || loadedSetId.value !== set.id || loadedRevision.value === null || loadingCases.value) return false
  const version = loadVersion
  const expectedRevision = loadedRevision.value
  const rows = cases.value.slice()
  const submittedIds = new Set(rows.map(row => row.id))
  const snapshot = JSON.stringify(rows.map(casePayload))
  const columns = JSON.stringify(customCols.value)
  const sourceJobId = aiGen.value.appliedToSetId === set.id && aiGen.value.appliedCaseIds.length > 0
    && aiGen.value.appliedCaseIds.every(id => submittedIds.has(id)) ? aiGen.value.sourceJobId : ''
  saveConflict.value = false
  savingCases.value = true
  saveRequest = (async () => {
    try {
      const saved = await api.cases.saveCases(set.id, JSON.parse(snapshot), expectedRevision, JSON.parse(columns), sourceJobId || undefined)
      set.revision = saved.revision
      set.column_schema = JSON.parse(columns)
      if (saved.checks) set.checks = saved.checks
      if (version !== loadVersion || activeSetId.value !== set.id) return false
      loadedRevision.value = saved.revision
      const unchanged = snapshot === JSON.stringify(cases.value.map(casePayload))
        && columns === JSON.stringify(customCols.value)
      // 新增行按本次提交顺序回写真实 ID；保留保存期间的编辑、增删及勾选。
      rows.forEach((row, index) => {
        const item = saved.items[index]
        if (!item || !cases.value.includes(row)) return
        selectedCaseIds.value = selectedCaseIds.value.map(id => id === row.id ? item.id : id)
        row.id = item.id
        row.source = item
      })
      hasUnsavedChanges.value = !unchanged
      if (aiGen.value.appliedToSetId === set.id && aiGen.value.appliedCaseIds.length > 0
        && aiGen.value.appliedCaseIds.every(id => submittedIds.has(id))) {
        aiGen.value.appliedToSetId = ''
        aiGen.value.rehomePending = false
        aiGen.value.appliedCaseIds = []
        aiGen.value.appliedBaseSnapshot = ''
        aiGen.value.candidates = []
        aiGen.value.sourceJobId = ''
      }
      justSaved.value = unchanged
      setTimeout(() => { justSaved.value = false }, 1800)
      message.success(unchanged ? '已保存用例集修改' : '已保存提交版本，后续修改仍待保存')
      return unchanged
    } catch (err: unknown) {
      if (getErrorStatus(err) === 409) {
        if (version === loadVersion && activeSetId.value === set.id) {
          saveConflict.value = true
          hasUnsavedChanges.value = true
        }
        message.warning('用例已在其他窗口更新；本地修改已保留，请备份后刷新核对')
      } else message.error(getErrorMessage(err, '保存用例集失败'))
      return false
    } finally {
      savingCases.value = false
      saveRequest = null
    }
  })()
  return saveRequest
}

async function confirmCaseSet(reason = '') {
  if (!currentSet.value || !canEditCases.value) return
  const set = currentSet.value
  confirmingSet.value = true
  try {
    // 本次点击先保存的草稿需让用户核对服务端自检，再由第二次点击确认入库。
    if (!reason && (hasUnsavedChanges.value || savingCases.value)) {
      if (!await persistCases()) return
      if (activeSetId.value !== set.id || hasUnsavedChanges.value) return
      message.info('修改已保存，请核对最新自检提示后再次点击“确认入库”')
      return
    }
    if (activeSetId.value !== set.id || hasUnsavedChanges.value) return
    if (loadedRevision.value === null) return
    await api.cases.confirmSet(set.id, {
      ok: true,
      expected_revision: loadedRevision.value,
      ...(reason.trim() ? { p0_waiver_reason: reason.trim() } : {}),
    })
    set.status = 'confirmed'
    p0Waiver.show = false
    message.success(reason.trim() ? '已按豁免原因确认入库，当前版本已锁定' : '用例集已确认入库，当前版本已锁定')
    await loadCases(set.id)
  } catch (err: unknown) {
    const fields = getErrorFields(err)
    if (getErrorStatus(err) === 409) message.warning('用例已在其他窗口更新，请刷新核对后再确认入库')
    else if (fields?.p0_waiver_reason) {
      p0Waiver.missing = fields.missing_p0 || ''
      p0Waiver.reason = reason
      p0Waiver.show = true
    } else message.error(getErrorMessage(err, '确认入库失败'))
  } finally {
    confirmingSet.value = false
  }
}

function confirmWithWaiver() {
  if (p0Waiver.reason.trim().length < 4) return
  void confirmCaseSet(p0Waiver.reason.trim())
}

/** 下载成功前不展示成功消息；当前草稿先保存，避免导出旧内容。 */
async function exportCaseSet(fmt: 'xlsx' | 'xmind', set = currentSet.value) {
  if (!set) return
  if (set.id === activeSetId.value && (hasUnsavedChanges.value || savingCases.value) && !await persistCases()) return
  try {
    const blob = await api.cases.exportSet(set.id, fmt)
    const url = URL.createObjectURL(blob)
    const anchor = document.createElement('a')
    anchor.href = url
    anchor.download = `${set.name}.${fmt}`
    anchor.click()
    setTimeout(() => URL.revokeObjectURL(url), 0)
    message.success(`已导出「${set.name}」`)
  } catch (err: unknown) {
    message.error(getErrorMessage(err, '导出用例集失败'))
  }
}
function exportExcel() {
  void exportCaseSet('xlsx')
}
function exportXMind() {
  void exportCaseSet('xmind')
}

/** 旧别名只在读取边界兼容，页面筛选和保存统一使用服务端规范名称。 */
function normalizeCaseStrategy(strategy: TestCase['strategy']): CaseStrategy {
  if (strategy === '等价') return '等价类'
  if (strategy === '状态') return '状态迁移'
  return strategy || '正向'
}

/** 服务端将扩展字段平铺；固定字段之外的值进入页面扩展列，不丢弃未知数据。 */
function editableCase(c: TestCase, setId: string, index: number): ExtendedTestCase {
  const fixed = new Set(['id', 'code', 'name', 'module', 'strategy', 'priority', 'precondition',
    'steps', 'expected', 'submodule', 'feature_point', 'test_type', 'mapped', 'pending_complete'])
  return {
    id: c.id || `temp-${Date.now()}-${index}`,
    set_id: setId,
    code: c.code || `TC-${String(index + 1).padStart(3, '0')}`,
    name: c.name || '',
    module: c.module || '通用',
    submodule: c.submodule || '',
    feature_point: c.feature_point || '',
    strategy: normalizeCaseStrategy(c.strategy),
    priority: c.priority || 'HX',
    preconditions: c.precondition || '',
    expected_result: c.expected || '',
    steps: Array.isArray(c.steps) ? c.steps.filter((step): step is string => typeof step === 'string') : typeof c.steps === 'string' ? c.steps.split('\n') : [],
    target_dataset_id: typeof c.target_dataset_id === 'string' ? c.target_dataset_id : undefined,
    extras: Object.fromEntries(Object.entries(c).filter(([key]) => !fixed.has(key))),
    source: { ...c },
  }
}

/** 只有最后一次选择可提交读取结果，失败或旧响应不得覆盖当前草稿。 */
async function loadCases(setId: string) {
  const version = ++loadVersion
  loadingCases.value = true
  loadedSetId.value = ''
  loadedRevision.value = null
  cases.value = []
  hasUnsavedChanges.value = false
  try {
    const setObj = await api.cases.getSet(setId)
    if (version !== loadVersion || activeSetId.value !== setId) return
    cases.value = (setObj.cases || []).map((c, index) => editableCase(c, setId, index))
    customColsMap.value[setId] = setObj.column_schema || []
    const set = caseSets.value.find(item => item.id === setId)
    if (set) Object.assign(set, setObj)
    loadedSetId.value = setId
    loadedRevision.value = setObj.revision
    saveConflict.value = false
    hasUnsavedChanges.value = false
  } catch (err: unknown) {
    if (version === loadVersion) message.error(getErrorMessage(err, '加载用例列表失败'))
  } finally {
    if (version === loadVersion) loadingCases.value = false
  }
}

let caseSetListRequest = 0
async function loadCaseSets() {
  const request = ++caseSetListRequest
  missingTaskStatus.value = null
  try {
    const list = await api.cases.listSets()
    if (request !== caseSetListRequest) return
    const activeDraft = hasUnsavedChanges.value ? caseSets.value.find(s => s.id === activeSetId.value) : undefined
    if (activeDraft && !list.some(s => s.id === activeDraft.id)) {
      list.unshift(activeDraft)
      message.warning('当前草稿不在最新列表中；本地修改已保留，请核对后处理')
    }
    caseSets.value = list
    let root = folders.value.find(f => f.id === 'cases')
    if (!root) {
      root = { id: 'cases', name: '用例集目录', open: true, items: [] }
      folders.value = [root]
    }
    root.items = list
    const requested = hasCaseSetQuery() ? requestedCaseSet(list) : undefined
    if (hasCaseSetQuery() && !requested) {
      requestSelectCaseSet('')
      const taskId = route.query.task_id
      if (typeof taskId === 'string' && taskId) {
        try {
          const task = await api.tasks.get(taskId)
          if (request === caseSetListRequest && route.query.task_id === taskId) missingTaskStatus.value = task.status || 'missing'
        } catch (err: unknown) {
          if (request === caseSetListRequest && route.query.task_id === taskId) missingTaskStatus.value = getErrorStatus(err) === 404 ? 'missing' : 'unavailable'
        }
      }
      return
    }
    const selected = requested || list.find((s: CaseSet) => s.id === activeSetId.value) || list[0]
    if (selected) {
      if (selected.id !== activeSetId.value) requestSelectCaseSet(selected.id)
      else if (!hasUnsavedChanges.value) await selectCaseSet(selected.id)
    } else requestSelectCaseSet('')
  } catch (err: unknown) {
    if (request !== caseSetListRequest) return
    if (!hasUnsavedChanges.value) caseSets.value = []
    missingTaskStatus.value = 'unavailable'
    message.error(getErrorMessage(err, '加载用例集失败'))
  }
}

/** 深链可按用例集 ID，或按生成任务 ID 定位到同一份草稿。 */
function requestedCaseSet(list: CaseSet[]): CaseSet | undefined {
  const setId = route.query.set_id
  if (typeof setId === 'string' && setId) return list.find(s => s.id === setId)
  const taskId = route.query.task_id
  if (typeof taskId === 'string' && taskId) return list.find(s => s.task_id === taskId)
  return undefined
}

function hasCaseSetQuery(): boolean {
  return Boolean(route.query.set_id || route.query.task_id)
}

watch(() => [route.query.set_id, route.query.task_id], () => {
  void loadCaseSets()
})

watch(() => route.query.generate, value => {
  if (value === '1') openAiGenDrawer()
})

// 右键上下文菜单
const ctxMenu = ref<{ show: boolean; x: number; y: number; type: CtxMenuType; targetId: string; rowIdx: number }>({
  show: false,
  x: 0,
  y: 0,
  type: 'file',
  targetId: '',
  rowIdx: -1,
})

function openCtxMenu(e: MouseEvent, type: CtxMenuType, targetId = '', rowIdx = -1) {
  ctxMenu.value = { show: true, x: e.clientX, y: e.clientY, type, targetId, rowIdx }
}
function closeCtxMenu() {
  ctxMenu.value.show = false
}

// ─── 右键菜单配齐 SVG 图标 ───
const ctxMenuOptions = computed<DropdownOption[]>(() => {
  if (ctxMenu.value.type === 'file') {
    const s = caseSets.value.find((item: any) => item.id === ctxMenu.value.targetId)
    return [
      { label: '确认入库', key: 'confirm-set', disabled: s?.status !== 'generated' || confirmationDeadlinePassed(s), icon: renderIcon('M20 6L9 17l-5-5', '#15803D') },
      { type: 'divider', key: 'd1' },
      { label: '导出 Excel', key: 'export-excel', icon: renderIcon(['M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4', 'M7 10l5 5 5-5', 'M12 15V3']) },
      { label: '导出 XMind', key: 'export-xmind', icon: renderIcon(['M18 8A6 6 0 0 0 6 8c0 7-3 9-3 9h18s-3-2-3-9', 'M13.73 21a2 2 0 0 1-3.46 0']) },
      { label: '重命名', key: 'rename', icon: renderIcon('M17 3a2.828 2.828 0 1 1 4 4L7.5 20.5 2 22l1.5-5.5L17 3z') },
      { label: '复制用例集 ID', key: 'copy-id', icon: renderIcon(['M8 4v12a2 2 0 0 0 2 2h8a2 2 0 0 0 2-2V7.242a2 2 0 0 0-.602-1.43L16.083 2.57A2 2 0 0 0 14.685 2H10a2 2 0 0 0-2 2z', 'M16 18v2a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V9a2 2 0 0 1 2-2h2']) },
      { type: 'divider', key: 'd2' },
      { label: '废弃草稿用例集', key: 'delete-set', disabled: s?.status !== 'generated' || confirmationDeadlinePassed(s), props: { style: 'color: #DC2626' }, icon: renderIcon(['M3 6h18', 'M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2'], '#DC2626') },
      { label: '删除用例集', key: 'remove-set', props: { style: 'color: #DC2626' }, icon: renderIcon(['M3 6h18', 'M8 6V4h8v2', 'M6 6l1 14h10l1-14'], '#DC2626') },
    ]
  }
  if (ctxMenu.value.type === 'folder') {
    return [
      { label: '新建空用例集', key: 'new-set', icon: renderIcon(['M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z', 'M12 11v6', 'M9 14h6']) },
    ]
  }
  const c = cases.value[ctxMenu.value.rowIdx]
  return [
    { label: '详细编辑', key: 'edit', icon: renderIcon(['M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7', 'M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z']) },
    { label: '复制为 JSON', key: 'copy-json', icon: renderIcon(['M8 4v12a2 2 0 0 0 2 2h8a2 2 0 0 0 2-2V7.242a2 2 0 0 0-.602-1.43L16.083 2.57A2 2 0 0 0 14.685 2H10a2 2 0 0 0-2 2z', 'M16 18v2a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V9a2 2 0 0 1 2-2h2']) },
    { label: isCaseChecked(c) ? '取消勾选' : '勾选本行', key: 'toggle-check', icon: renderIcon(['M9 11l3 3L22 4', 'M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11']) },
    { type: 'divider', key: 'd1' },
    { label: '上方插入用例', key: 'insert-above', icon: renderIcon(['M12 19V5', 'M5 12l7-7 7 7']) },
    { label: '下方插入用例', key: 'insert-below', icon: renderIcon(['M12 5v14', 'M19 12l-7 7-7-7']) },
    { label: '创建用例副本', key: 'duplicate-case', icon: renderIcon(['M16 4h2a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h2', 'M9 14l2 2 4-4']) },
    { type: 'divider', key: 'd2' },
    { label: '删除本用例', key: 'delete-case', props: { style: 'color: #DC2626' }, icon: renderIcon(['M3 6h18', 'M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2'], '#DC2626') },
  ]
})

function handleCtxSelect(key: string | number) {
  const { type, targetId, rowIdx } = ctxMenu.value
  closeCtxMenu()
  const action = String(key)
  if (type === 'file') void handleFileCtxAction(action, targetId)
  else if (type === 'folder') void handleFolderCtxAction(action, targetId)
  else void handleRowCtxAction(action, rowIdx)
}

async function handleFileCtxAction(key: string, targetId: string) {
  const s = caseSets.value.find((item: any) => item.id === targetId)
  if (!s) return
  switch (key) {
    case 'confirm-set':
      requestSelectCaseSet(targetId, () => { void confirmCaseSet() })
      break
    case 'export-excel':
      await exportCaseSet('xlsx', s)
      break
    case 'export-xmind':
      await exportCaseSet('xmind', s)
      break
    case 'rename':
      openNameDialog('重命名用例集', '用例集名称', s.name, async (val) => {
        const updated = await api.cases.updateSet(targetId, { name: val })
        const idx = caseSets.value.findIndex((item: any) => item.id === targetId)
        if (idx !== -1) caseSets.value[idx] = updated
        await loadCaseSets()
        message.success('重命名成功')
      })
      break
    case 'copy-id':
      if (await copyText(targetId)) message.success('已复制用例集 ID')
      else message.error('复制失败，请手动选择文本')
      break
    case 'delete-set':
      confirmDeleteCaseSet(s)
      break
    case 'remove-set':
      confirmRemoveCaseSet(s)
      break
  }
}

function confirmDeleteCaseSet(s: CaseSet) {
  if (s.status !== 'generated') return
  dialog.warning({
    title: '废弃草稿用例集',
    content: `确认废弃「${s.name}」？它仍会保留在列表中供查看，但无法继续编辑或入库。`,
    positiveText: '确认废弃',
    negativeText: '取消',
    onPositiveClick: async () => {
      try {
        const revision = s.id === loadedSetId.value ? loadedRevision.value : s.revision
        if (revision === null) return
        await api.cases.cancelSet(s.id, revision, '用户废弃草稿用例集')
        if (s.id === activeSetId.value) hasUnsavedChanges.value = false
        await loadCaseSets()
        message.success(`已废弃「${s.name}」`)
      } catch (err: unknown) {
        if (getErrorStatus(err) === 409) message.warning('用例已在其他窗口更新，请刷新核对后再废弃')
        else message.error(getErrorMessage(err, '废弃失败'))
      }
    },
  })
}

/** 删除用例集：草稿不可恢复，已入库只归档隐藏（版本与评审记录保留）。 */
function confirmRemoveCaseSet(s: CaseSet) {
  const draft = s.status === 'generated' || s.status === 'cancelled'
  dialog.warning({
    title: '删除用例集',
    content: draft
      ? `确认删除「${s.name}」？该草稿及其用例将被移除，无法恢复。`
      : `「${s.name}」已入库。删除后将从列表隐藏，历史版本与评审记录仍保留供追溯。`,
    positiveText: '删除',
    negativeText: '取消',
    onPositiveClick: async () => {
      try {
        await api.cases.removeSet(s.id)
        if (s.id === activeSetId.value) {
          activeSetId.value = ''
          hasUnsavedChanges.value = false
          cases.value = []
        }
        await loadCaseSets()
        message.success(`已删除「${s.name}」`)
      } catch (err: unknown) {
        message.error(getErrorMessage(err, '删除失败'))
      }
    },
  })
}

async function handleFolderCtxAction(key: string, _folderId: string) {
  if (key === 'new-set') createEmptyCaseSet()
}

async function handleRowCtxAction(key: string, rowIdx: number) {
  const c = cases.value[rowIdx]
  if (!c) return
  if (!canEditCases.value && !['copy-json', 'toggle-check'].includes(key)) return
  switch (key) {
    case 'edit':
      openCaseEditModal(rowIdx)
      break
    case 'copy-json':
      if (await copyText(JSON.stringify(c, null, 2))) message.success('已复制用例 JSON')
      else message.error('复制失败，请手动选择文本')
      break
    case 'toggle-check':
      toggleCaseChecked(c)
      break
    case 'insert-above':
      cases.value.splice(rowIdx, 0, buildEmptyCase())
      hasUnsavedChanges.value = true
      message.info('已在上方插入用例')
      break
    case 'insert-below':
      cases.value.splice(rowIdx + 1, 0, buildEmptyCase())
      hasUnsavedChanges.value = true
      message.info('已在下方插入用例')
      break
    case 'duplicate-case': {
      const copy: ExtendedTestCase = {
        ...c,
        id: `temp-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
        code: `TC-${String(cases.value.length + 1).padStart(3, '0')}`,
        extras: { ...c.extras },
      }
      cases.value.splice(rowIdx + 1, 0, copy)
      hasUnsavedChanges.value = true
      message.success(`已复制用例 ${c.code}`)
      break
    }
    case 'delete-case':
      deleteCase(rowIdx)
      break
  }
}

// 弹窗状态
const nameDialog = ref<{ show: boolean; title: string; label: string; value: string; action: ((val: string) => void | Promise<void>) | null }>({
  show: false,
  title: '',
  label: '',
  value: '',
  action: null,
})
const nameDialogBusy = ref(false)

function openNameDialog(title: string, label: string, initial: string, action: (val: string) => void | Promise<void>) {
  nameDialog.value = { show: true, title, label, value: initial, action }
}
async function confirmNameDialog() {
  const val = nameDialog.value.value.trim()
  if (!val) {
    message.warning('请输入名称')
    return
  }
  if (!nameDialog.value.action) return
  nameDialogBusy.value = true
  try {
    await nameDialog.value.action(val)
    nameDialog.value.show = false
  } catch (err: unknown) {
    message.error(getErrorMessage(err, '操作失败'))
  } finally {
    nameDialogBusy.value = false
  }
}

// 用例结构化编辑弹窗
/** 完整编辑与只读详情共用八字段，保存时仍复核集合与原行身份。 */
const caseEdit = ref<{
  show: boolean
  setId: string
  row: ExtendedTestCase | null
  code: string
  name: string
  module: string
  submodule: string
  feature_point: string
  strategy: CaseStrategy
  priority: CasePriority
  preconditions: string
  stepsText: string
  expected_result: string
}>({
  show: false,
  setId: '',
  row: null,
  code: '',
  name: '',
  module: '',
  submodule: '',
  feature_point: '',
  strategy: '正向',
  priority: 'HX',
  preconditions: '',
  stepsText: '',
  expected_result: '',
})

const isCaseEditReadonly = computed(() => !canEditCases.value || caseEdit.value.setId !== activeSetId.value
  || !caseEdit.value.row || !cases.value.includes(caseEdit.value.row))

/** 已入库用例也能查看全文，所有写控件与保存入口仍为只读。 */
function openCaseEditModal(idx: number) {
  if (loadingCases.value || loadedSetId.value !== activeSetId.value) return
  const c = cases.value[idx]
  if (!c) return
  caseEdit.value = {
    show: true,
    setId: activeSetId.value,
    row: c,
    code: c.code,
    name: c.name,
    module: c.module || '通用',
    submodule: c.submodule,
    feature_point: c.feature_point || '',
    strategy: c.strategy || '正向',
    priority: c.priority || 'HX',
    preconditions: c.preconditions || '',
    stepsText: c.steps?.join('\n') || '',
    expected_result: c.expected_result || '',
  }
}

function saveCaseEdit() {
  if (isCaseEditReadonly.value) return
  const c = caseEdit.value.row
  if (caseEdit.value.setId !== activeSetId.value || !c || !cases.value.includes(c)) {
    message.warning('原用例已切换或重新加载，请返回原草稿后重新打开编辑')
    return
  }
  c.name = caseEdit.value.name.trim()
  c.module = caseEdit.value.module.trim()
  c.submodule = caseEdit.value.submodule.trim()
  c.feature_point = caseEdit.value.feature_point.trim()
  c.strategy = caseEdit.value.strategy
  c.priority = caseEdit.value.priority
  c.preconditions = caseEdit.value.preconditions.trim()
  c.steps = caseEdit.value.stepsText.split('\n').map(step => step.trim()).filter(Boolean)
  c.expected_result = caseEdit.value.expected_result.trim()
  hasUnsavedChanges.value = true
  caseEdit.value.show = false
  message.success(`已更新用例 ${c.code}，保存后生效`)
}

// 自定义扩展列
const addCol = ref({ show: false, key: '', name: '' })
function openAddColModal() {
  addCol.value = { show: true, key: '', name: '' }
}
function confirmAddCol() {
  if (!canEditCases.value) return
  const s = currentSet.value
  if (!s) return
  const key = addCol.value.key.trim().toLowerCase()
  const name = addCol.value.name.trim()
  if (!/^[a-z][a-z0-9_]*$/.test(key)) {
    message.warning('字段 Key 需以字母开头，仅含小写字母/数字/下划线')
    return
  }
  if (!name) {
    message.warning('请填写列显示名称')
    return
  }
  const list = customColsMap.value[s.id] || []
  if (list.some(col => col.key === key)) {
    message.warning('该字段 Key 已存在')
    return
  }
  const nextCols: CustomColumn[] = [...list, { key, name, type: 'text' }]
  customColsMap.value[s.id] = nextCols
  cases.value.forEach(c => {
    if (!c.extras) c.extras = {}
    c.extras[key] = ''
  })
  hasUnsavedChanges.value = true
  addCol.value.show = false
  message.success(`已添加用例属性列「${name}」`)
}

function removeCustomCol(key: string) {
  if (!canEditCases.value) return
  const s = currentSet.value
  if (!s) return
  const prevCols = customColsMap.value[s.id] || []
  customColsMap.value[s.id] = prevCols.filter(col => col.key !== key)
  cases.value.forEach(c => {
    if (c.extras) delete c.extras[key]
    if (c.source) delete c.source[key]
  })
  hasUnsavedChanges.value = true
  message.info(`已移除列 ${key}`)
}

// 抽屉式 PRD 用例推导向导
const PRD_PRESETS = [
  { name: '收银台跨境支付与结算', desc: '用户在跨境电商结算时选用 Visa/MasterCard 外币快捷支付，涉及 3DS 认证、汇率换算与扣款回调。' },
  { name: '账户风控防刷与封禁', desc: '同一 IP 短时间内频繁注册或登录密码连续输错 5 次，系统触发图形验证码或人脸核身并临时冻结 30 分钟。' },
  { name: '全额退款与售后逆向', desc: '未发货订单申请全额退款原路退回；已发货订单需商家收货质检无误后 1-3 工作日释放资金。' },
]

/** 候选使用本轮实际提交的来源与策略，不从后续编辑表单倒推。 */
type GenerationInputSnapshot = CaseGenerateInput & { source_doc_id?: string }

/** 候选审核与用例表共用八个业务字段，原始扩展数据另外保留。 */
interface AiCaseCandidate {
  selected: boolean
  code: string
  name: string
  module: string
  submodule: string
  feature_point: string
  strategy: CaseStrategy
  priority: CasePriority
  preconditions: string
  stepsText: string
  expected_result: string
  source?: TestCase
}

const aiGen = ref({
  show: false,
  step: 1 as 1 | 2,
  preset: null as string | null,
  prdText: '',
  sourceMode: 'text' as 'text' | 'file',
  sourceDocId: '',
  sourceFileName: '',
  sourceUploading: false,
  sourceUploadPercent: 0,
  strategyWeights: Object.fromEntries(STRATEGY_OPTIONS.map(({ key, weight }) => [key, weight])) as Record<(typeof STRATEGY_OPTIONS)[number]['key'], number>,
  count: 10,
  generating: false,
  applying: false,
  target: 'new' as 'current' | 'new',
  newSetName: '',
  appliedToSetId: '',
  rehomePending: false,
  appliedCaseIds: [] as string[],
  appliedBaseSnapshot: '',
  appliedBaseUnsaved: false,
  sourceJobId: '',
  candidates: [] as AiCaseCandidate[],
  candidateInput: null as GenerationInputSnapshot | null,
  comparisonInput: null as GenerationInputSnapshot | null,
  generationScope: null as CaseGenerationScope | null,
  supplementing: false,
  supplementReset: 0,
  supplementSetId: '',
  lastSupplement: null as { count: number; checks: TestCaseCheck[] } | null,
  // 候选阶段的自检与裁剪信息：保存前就能看到缺项，而不是入库后才发现
  checks: [] as TestCaseCheck[],
  sourceTruncated: false,
  droppedUnknown: 0,
  droppedOverQuota: 0,
  droppedDuplicate: 0,
  droppedWording: 0,
  // 需求覆盖自检按需触发（额外一次模型调用），结果只做提示
  coverage: null as CaseCoverageResult | null,
  coverageLoading: false,
  comparing: false,
  compareLeft: null as string | null,
  compareRight: null as string | null,
  comparison: null as CaseCompareResult | null,
})
// 覆盖检查请求序号：连续检查或候选改选时只接受最后一次响应。
let coverageSeq = 0

const compareProfiles = ref<Profile[]>([])
const DIMENSION_LABELS: Record<string, string> = {
  complete: '完整度',
  actionable: '可执行',
  strategy: '策略贴合',
  review: '自检',
}

const presetOptions = computed(() => PRD_PRESETS.map(p => ({ label: `${p.name} · ${p.desc.slice(0, 30)}...`, value: p.desc })))
const aiSelectedCount = computed(() => aiGen.value.candidates.filter(c => c.selected).length)
const aiDroppedTotal = computed(() => aiGen.value.droppedUnknown + aiGen.value.droppedOverQuota + aiGen.value.droppedDuplicate + aiGen.value.droppedWording)
const strategyWeightTotal = computed(() => Object.values(aiGen.value.strategyWeights).reduce((sum, weight) => sum + Number(weight || 0), 0))
const strategyWeightsValid = computed(() => Object.values(aiGen.value.strategyWeights).every(weight => Number.isInteger(weight) && weight >= 0 && weight <= 100)
  && strategyWeightTotal.value === 100)
const aiBusy = computed(() => aiGen.value.generating || aiGen.value.comparing || aiGen.value.applying || aiGen.value.supplementing)
const canSupplementBaseline = computed(() => canEditCases.value && !savingCases.value && !confirmingSet.value && !aiBusy.value
  && !caseEdit.value.show && !aiGen.value.show && !aiGen.value.sourceUploading && !aiGen.value.candidates.length)
const unreadCandidateText = computed(() => {
  const source = aiGen.value.candidateInput?.source_text
  if (!aiGen.value.sourceTruncated || !source) return ''
  return Array.from(source).slice(SUPPLEMENT_SOURCE_LIMIT, SUPPLEMENT_SOURCE_LIMIT * 2).join('')
})
const compareProfileOptions = computed(() => compareProfiles.value.map(profile => ({
  label: `${profile.name}（${profile.model || '未填模型'}）`,
  value: profile.id,
})))
const canCompareModels = computed(() => Boolean(
  aiGen.value.compareLeft
  && aiGen.value.compareRight
  && aiGen.value.compareLeft !== aiGen.value.compareRight,
))
const sourceFileInput = ref<HTMLInputElement | null>(null)
let candidateVersion = 0
let supplementRun: AbortController | null = null
let coverageViewVersion = 0
// 切出再切回同一草稿，或关闭后重开抽屉，也不能接管旧视图的补生成结果。
watch([coverageOpen, () => currentSet.value?.id, () => currentSet.value?.requirement_baseline_id], () => {
  coverageViewVersion += 1
}, { flush: 'sync' })

function openAiGenDrawer() {
  const hasCandidates = aiGen.value.candidates.length > 0
  aiGen.value.show = true
  void loadCompareProfiles()
  aiGen.value.step = aiGen.value.generating ? 1 : hasCandidates ? 2 : 1
  if (aiGen.value.appliedToSetId) aiGen.value.target = aiGen.value.rehomePending ? 'new' : 'current'
  else if (!hasCandidates) aiGen.value.target = 'new'
  if (!aiGen.value.newSetName) aiGen.value.newSetName = `需求用例-${new Date().toISOString().slice(0, 10)}`
}

/** 新的基础候选替换快照；补生成是另一轮，不清空旧范围或用户编辑。 */
function setCandidateScope(input: GenerationInputSnapshot | null, scope?: CaseGenerationScope) {
  aiGen.value.candidateInput = input
  aiGen.value.generationScope = scope || null
  aiGen.value.lastSupplement = null
  aiGen.value.supplementSetId = ''
  aiGen.value.supplementReset += 1
}

/** 从记录查看结果时走原有草稿切换保护；不存在的集合不留下虚假入口。 */
async function openRecordedSet(id: string) {
  if (savingCases.value || loadingCases.value || confirmingSet.value || aiBusy.value || caseEdit.value.show) {
    message.warning('请先完成当前编辑或保存操作')
    return
  }
  const request = ++recordSetRequest
  try {
    const set = await api.cases.getSet(id)
    if (request !== recordSetRequest || !recordsOpen.value) return
    if (savingCases.value || loadingCases.value || confirmingSet.value || aiBusy.value || caseEdit.value.show) return
    const index = caseSets.value.findIndex(item => item.id === id)
    if (index < 0) caseSets.value.unshift(set)
    else if (id !== activeSetId.value || !hasUnsavedChanges.value) caseSets.value[index] = set
    const root = folders.value.find(folder => folder.id === 'cases')
    if (root) root.items = caseSets.value
    if (id === activeSetId.value && !hasUnsavedChanges.value) {
      await selectCaseSet(id)
      if (request === recordSetRequest) setRecordsOpen(false)
    } else requestSelectCaseSet(id, () => setRecordsOpen(false))
  } catch (err) { message.error(getErrorMessage(err, '结果用例集不存在或无法读取')) }
}

/** 恢复使用作业的真实需求快照，只进入原候选向导，不改当前草稿或历史质量证据。 */
function resumeRecordedJob(job: CaseAiJobDetail) {
  if (aiBusy.value || aiGen.value.sourceUploading || savingCases.value || caseEdit.value.show) {
    message.warning('请先完成当前候选操作或编辑')
    return
  }
  if (aiGen.value.appliedToSetId) {
    message.warning('当前候选已追加但尚未保存，请先保存该草稿或将这批候选改存新草稿')
    return
  }
  const request = job.request
  const result = job.result
  const weights = Object.fromEntries(STRATEGY_OPTIONS.map(({ key }) => [key, request?.strategy_weights?.[key] ?? 0])) as typeof aiGen.value.strategyWeights
  const validWeights = Object.values(weights).every(value => Number.isInteger(value) && value >= 0 && value <= 100)
    && Object.values(weights).reduce((sum, value) => sum + value, 0) === 100
  if (job.status !== 'succeeded' || job.kind === 'review' || !result || !request?.source_text?.trim()
    || !Number.isInteger(request.max_count) || request.max_count! < 1 || request.max_count! > 80 || !validWeights
    || (job.kind === 'generate' ? !result.items?.length : !result.runs?.some(run => run.ok && run.items.length) || !result.comparison)) {
    message.warning('该记录没有可恢复的候选或完整来源参数，请先查看详情核对')
    return
  }
  const restore = () => {
    aiGen.value.sourceMode = 'text'
    aiGen.value.sourceDocId = ''
    aiGen.value.sourceFileName = ''
    aiGen.value.preset = null
    aiGen.value.prdText = request.source_text!
    aiGen.value.count = request.max_count!
    aiGen.value.strategyWeights = weights
    const input = sourcePayload()
    setCandidateScope(job.kind === 'generate' ? input : null, result.generation_scope)
    aiGen.value.comparisonInput = job.kind === 'compare' ? input : null
    aiGen.value.sourceJobId = job.job_id
    aiGen.value.sourceTruncated = Boolean(request.source_truncated || result.source_truncated)
    aiGen.value.target = 'new'
    aiGen.value.newSetName = `需求用例-${new Date().toISOString().slice(0, 10)}`
    aiGen.value.rehomePending = false
    aiGen.value.appliedCaseIds = []
    aiGen.value.appliedBaseSnapshot = ''
    aiGen.value.coverage = null
    aiGen.value.checks = result.checks || []
    aiGen.value.droppedUnknown = result.dropped?.dropped_unknown_strategy || 0
    aiGen.value.droppedOverQuota = result.dropped?.dropped_over_quota || 0
    aiGen.value.droppedDuplicate = result.dropped?.dropped_duplicate || 0
    aiGen.value.droppedWording = result.dropped?.dropped_wording_duplicate || 0
    aiGen.value.candidates = job.kind === 'generate' ? casesToCandidates(result.items!) : []
    aiGen.value.comparison = job.kind === 'compare'
      ? { jobId: job.job_id, sourceTruncated: aiGen.value.sourceTruncated, runs: result.runs!, comparison: result.comparison! }
      : null
    aiGen.value.compareLeft = request.profile_ids?.[0] || null
    aiGen.value.compareRight = request.profile_ids?.[1] || null
    candidateVersion += 1
    setRecordsOpen(false)
    openAiGenDrawer()
    message.info('已恢复原需求与候选；当前用例草稿保持不变，请审核后再保存')
  }
  if (aiGen.value.candidates.length || aiGen.value.comparison || aiGen.value.prdText.trim() || aiGen.value.sourceDocId) {
    dialog.warning({ title: '替换当前候选与来源？', content: '当前向导中的来源和候选会被该记录替换；用例表的未保存修改不会改变。',
      positiveText: '确认恢复该记录', negativeText: '保留当前候选', onPositiveClick: restore })
  } else restore()
}
function onPresetChange(val: string) {
  aiGen.value.prdText = val
}

/** 上传完成后才替换现有来源，慢上行时展示进度并延长单次请求期限。 */
async function uploadSourceFile(e: Event) {
  const input = e.target as HTMLInputElement
  if (aiGen.value.generating || aiGen.value.applying || aiGen.value.sourceUploading) return
  const file = input.files?.[0]
  if (!file) return
  if (!/\.(txt|md|csv|json|yaml|yml|xlsx|docx|pdf)$/i.test(file.name)) {
    message.warning('仅支持 UTF-8 文本、Markdown、CSV、JSON、YAML、DOCX、带文字层 PDF 或 XLSX；不支持扫描件 OCR')
    input.value = ''
    return
  }
  aiGen.value.sourceUploading = true
  aiGen.value.sourceUploadPercent = 0
  try {
    const uploaded = await api.files.upload(file, percent => { aiGen.value.sourceUploadPercent = percent }, 180_000)
    aiGen.value.sourceDocId = uploaded.id
    aiGen.value.sourceFileName = uploaded.filename
  } catch (err: unknown) {
    aiGen.value.sourceUploadPercent = 0
    message.error(getErrorMessage(err, '需求文件上传失败'))
  } finally {
    aiGen.value.sourceUploading = false
    input.value = ''
  }
}
function candidateNeedsClarification(c: AiCaseCandidate): boolean {
  return !c.name.trim() || !c.expected_result.trim() || !c.stepsText.trim()
    || [c.name, c.expected_result, c.stepsText, c.source?.test_type || ''].some(hasClarificationMarker)
}

/** 将人工审核后的候选字段转为入库输入，保留后端未在页面展示的扩展字段。 */
function candidatePayload(c: AiCaseCandidate): TestCaseInput {
  return {
    ...c.source,
    id: undefined,
    code: c.code,
    name: c.name.trim(),
    module: c.module.trim(),
    submodule: c.submodule.trim(),
    feature_point: c.feature_point.trim(),
    strategy: c.strategy,
    priority: c.priority,
    precondition: c.preconditions.trim(),
    steps: c.stepsText.trim(),
    expected: c.expected_result.trim(),
  }
}

/** 协议档列表只取 agent 用途，对比必须落在能调用生成的档上。 */
async function loadCompareProfiles() {
  try {
    const list = await api.profiles.list()
    compareProfiles.value = list.filter(profile => profile.usages?.includes('agent'))
  } catch {
    compareProfiles.value = []
  }
}

function casesToCandidates(items: TestCase[]): AiCaseCandidate[] {
  return items.map((item, index) => {
    const raw = item as TestCase & {
      preconditions?: string
      expected_result?: string
      reference?: string
      question?: string
    }
    return {
      selected: true,
      code: item.code || `TC-${String(index + 1).padStart(3, '0')}`,
      name: item.name || raw.question || '',
      module: item.module || '通用',
      submodule: item.submodule || '',
      feature_point: item.feature_point || '',
      strategy: normalizeCaseStrategy(item.strategy),
      priority: (item.priority as CasePriority) || 'HX',
      preconditions: raw.preconditions || item.precondition || '',
      stepsText: Array.isArray(item.steps) ? (item.steps as unknown as string[]).join('\n') : typeof item.steps === 'string' ? item.steps : '',
      expected_result: raw.expected_result || item.expected || raw.reference || '',
      source: item,
    }
  })
}

function compareScoreText(index: number): string {
  const score = aiGen.value.comparison?.comparison.scores[index]
  if (!score || score.score === null) return '未生成'
  const parts = Object.entries(score.dimensions).map(([key, value]) => `${DIMENSION_LABELS[key] || key} ${Math.round(value * 100)}%`)
  return `${score.score} 分 ${score.grade || ''} · ${parts.join(' / ')}`
}

function compareIssueText(index: number): string {
  const issues = aiGen.value.comparison?.comparison.scores[index]?.issues || []
  return issues.length ? issues.join('；') : '本轮结构检查没有明显缺项'
}

function sourcePayload(): GenerationInputSnapshot {
  return {
    source_text: aiGen.value.sourceMode === 'text' ? aiGen.value.prdText.trim() : '',
    ...(aiGen.value.sourceMode === 'file' ? { source_doc_id: aiGen.value.sourceDocId } : {}),
    strategy_weights: { ...aiGen.value.strategyWeights },
    max_count: aiGen.value.count,
  }
}

function ensureSourceReady(): boolean {
  if (aiGen.value.sourceMode === 'text' && !aiGen.value.prdText.trim()) {
    message.warning('请填写需求描述')
    return false
  }
  if (aiGen.value.sourceMode === 'file' && !aiGen.value.sourceDocId) {
    message.warning('请先上传需求文件')
    return false
  }
  if (!strategyWeightsValid.value) {
    message.warning('六策略百分比须为 0 到 100 的整数，合计 100%')
    return false
  }
  return true
}

/** 采用某一侧候选进入现有审核，不另开入库路径。 */
function adoptCompareRun(index: number, replaceExisting = false) {
  const run = aiGen.value.comparison?.runs[index]
  if (!run?.ok || aiBusy.value) return
  if (aiGen.value.appliedToSetId) {
    message.warning('请先保存已追加的候选，再采用其它结果')
    return
  }
  const candidates = casesToCandidates(run.items)
  if (!candidates.length) {
    message.warning('这一侧没有可审核的候选')
    return
  }
  if (aiGen.value.candidates.length && !replaceExisting) {
    dialog.warning({ title: '替换已编辑的候选？', content: '当前候选会被这一侧模型结果替换，用例表保持不变。',
      positiveText: '确认采用这组候选', negativeText: '保留当前候选', onPositiveClick: () => adoptCompareRun(index, true) })
    return
  }
  aiGen.value.checks = run.checks || []
  aiGen.value.droppedUnknown = run.dropped?.dropped_unknown_strategy || 0
  aiGen.value.droppedOverQuota = run.dropped?.dropped_over_quota || 0
  aiGen.value.droppedDuplicate = run.dropped?.dropped_duplicate || 0
  aiGen.value.droppedWording = run.dropped?.dropped_wording_duplicate || 0
  aiGen.value.coverage = null
  aiGen.value.candidates = candidates
  aiGen.value.sourceTruncated = aiGen.value.comparison?.sourceTruncated || false
  setCandidateScope(aiGen.value.comparisonInput, run.generation_scope)
  aiGen.value.sourceJobId = aiGen.value.comparison?.jobId || ''
  candidateVersion += 1
  aiGen.value.appliedToSetId = ''
  aiGen.value.target = 'new'
  aiGen.value.step = 2
  message.success(`已采用「${run.profile_name || '该模型'}」的候选，请审核后保存`)
}

/** 两个协议档并行生成同一需求，结果留在第一步供人工选择。 */
async function runAiCompare() {
  if (aiBusy.value) return
  if (aiGen.value.appliedToSetId) { message.warning('请先保存已追加的候选，再发起模型对比'); return }
  if (!ensureSourceReady()) return
  if (!canCompareModels.value || !aiGen.value.compareLeft || !aiGen.value.compareRight) {
    message.warning('请选择两个不同的协议档')
    return
  }
  aiGen.value.comparing = true
  const input = sourcePayload()
  try {
    const compared = await api.cases.compareCases({
      ...input,
      profile_ids: [aiGen.value.compareLeft, aiGen.value.compareRight],
    })
    aiGen.value.comparison = compared
    aiGen.value.comparisonInput = input
    if (!compared.runs.some(run => run.ok)) message.warning(compared.comparison.summary || '两个模型都没有生成出候选')
  } catch (err: unknown) {
    message.error(getErrorMessage(err, '模型对比失败'))
  } finally {
    aiGen.value.comparing = false
  }
}

/** 仅在新候选成功生成后替换旧候选，失败时保留人工编辑。 */
async function runAiGenerateCases(replaceExisting = false) {
  if (aiBusy.value) return
  if (aiGen.value.appliedToSetId) { message.warning('请先保存已追加的候选，再重新生成'); return }
  if (!ensureSourceReady()) return
  if (aiGen.value.candidates.length && !replaceExisting) {
    dialog.warning({
      title: '重新生成候选？',
      content: '重新生成会覆盖已编辑的候选用例。',
      positiveText: '覆盖并重新生成',
      negativeText: '保留候选',
      onPositiveClick: () => runAiGenerateCases(true),
    })
    return
  }
  aiGen.value.generating = true
  const input = sourcePayload()
  const count = input.max_count
  const weights = input.strategy_weights
  try {
    let candidates: AiCaseCandidate[] = []
    let generatedResult: Awaited<ReturnType<typeof api.cases.generateCases>> | null = null
    if (api.isMock()) {
      await new Promise(resolve => setTimeout(resolve, 500))
      const strats = STRATEGY_OPTIONS.filter(({ key }) => weights[key] > 0).map(({ label }) => label)
      candidates = Array.from({ length: count }, (_, i) => ({
        selected: true,
        code: `TC-${String(i + 1).padStart(3, '0')}`,
        name: `验证跨境交易场景下的测试用例 #${i + 1}`,
        module: '收银支付',
        submodule: '跨境收银',
        feature_point: '跨境支付',
        strategy: strats[i % strats.length],
        priority: (i === 0 ? 'HX' : i % 2 === 0 ? 'FHX' : 'BJ') as CasePriority,
        preconditions: '账户处于正常状态，绑卡成功',
        stepsText: '1. 唤起收银台\n2. 选择外卡支付\n3. 完成 3DS 校验',
        expected_result: '返回扣款成功回调并在 100ms 内推送账单流水。',
      }))
    } else {
      const generated = await api.cases.generateCases(input)
      generatedResult = generated
      candidates = casesToCandidates(generated.items)
    }
    if (!candidates.length) {
      message.warning('未生成候选用例，请补充需求后重试')
      return
    }
    aiGen.value.candidates = candidates
    setCandidateScope(input, generatedResult?.generationScope)
    aiGen.value.sourceJobId = generatedResult?.jobId || ''
    aiGen.value.checks = generatedResult?.checks || []
    aiGen.value.sourceTruncated = generatedResult?.sourceTruncated || false
    aiGen.value.droppedUnknown = generatedResult?.dropped.dropped_unknown_strategy || 0
    aiGen.value.droppedOverQuota = generatedResult?.dropped.dropped_over_quota || 0
    aiGen.value.droppedDuplicate = generatedResult?.dropped.dropped_duplicate || 0
    aiGen.value.droppedWording = generatedResult?.dropped.dropped_wording_duplicate || 0
    aiGen.value.coverage = null
    aiGen.value.comparison = null
    aiGen.value.comparisonInput = null
    candidateVersion += 1
    aiGen.value.appliedToSetId = ''
    aiGen.value.target = 'new'
    aiGen.value.step = 2
  } catch (err: unknown) {
    message.error(getErrorMessage(err, '推导用例失败'))
  } finally {
    aiGen.value.generating = false
  }
}

/** 已确认基线的补漏与候选内补漏共用入队路径，不写用例或更改需求关联。 */
async function runCandidateSupplement(text: string, target?: { setId: string; baselineId?: string }) {
  const state = aiGen.value
  if (aiBusy.value || state.appliedToSetId || state.coverageLoading) return
  const scope = supplementSource([text])
  const maxCount = Math.min(SUPPLEMENT_MAX_CASES, 80 - state.candidates.length)
  if (!scope.valid || maxCount < 1) return
  const view = coverageViewVersion
  const load = loadVersion
  const targetMatches = () => !target || (view === coverageViewVersion && load === loadVersion && currentSet.value?.id === target.setId
    && (!target.baselineId || (coverageOpen.value && currentSet.value.requirement_baseline_id === target.baselineId)) && canEditCases.value)
  if (target ? (!canSupplementBaseline.value || !targetMatches()) : (!state.show || !state.candidates.length)) return

  const controller = new AbortController()
  const batch = candidateVersion
  supplementRun = controller
  state.supplementing = true
  const weights = target ? Object.fromEntries(STRATEGY_OPTIONS.map(({ key, weight }) => [key, weight]))
    : state.candidateInput?.strategy_weights || state.strategyWeights
  const input = { source_text: scope.text, max_count: maxCount, strategy_weights: { ...weights } }
  try {
    const result = await api.cases.generateCases(input, { signal: controller.signal })
    if (controller.signal.aborted || batch !== candidateVersion) return
    if (!targetMatches() || (!target && !state.show)) {
      message.info('补生成已结束，可从生成记录查看；当前候选和草稿未改动')
      return
    }
    if (!result.items.length || result.items.length > maxCount) {
      message.warning('补生成未返回有效数量的候选，原候选和草稿已保留')
      return
    }
    if (target) {
      setCandidateScope(input, result.generationScope)
      state.supplementSetId = target.setId
      state.target = 'current'
      state.newSetName = `补充用例-${new Date().toISOString().slice(0, 10)}`
      state.sourceJobId = result.jobId || ''
      state.sourceTruncated = result.sourceTruncated
      state.checks = []
      state.droppedUnknown = state.droppedOverQuota = state.droppedDuplicate = state.droppedWording = 0
      coverageOpen.value = false
      state.show = true
      state.step = 2
    }
    // 不改旧候选的内容、复选状态或原作业导航；不同关注点下的相似文本不自动合并。
    state.candidates.push(...casesToCandidates(result.items))
    state.coverage = null
    state.lastSupplement = { count: result.items.length, checks: result.checks }
    state.supplementReset += 1
    candidateVersion += 1
  } catch (err: unknown) {
    if (!controller.signal.aborted) message.error(getErrorMessage(err, '补生成失败，原候选和草稿已保留'))
  } finally {
    if (supplementRun === controller) {
      supplementRun = null
      state.supplementing = false
    }
  }
}

/** 锁定触发补漏的基线和草稿；未在原目标时只保留作业记录。 */
function requestBaselineSupplement(selection: { setId: string; baselineId: string; source: string }) {
  void runCandidateSupplement(selection.source, selection)
}

/** 原文补漏固定当前草稿和读取代数；迟到响应仅留在生成记录。 */
function requestManualSupplement(source: string) {
  if (currentSet.value) void runCandidateSupplement(source, { setId: currentSet.value.id })
}

function toggleAllCandidates() {
  if (aiGen.value.appliedToSetId || aiGen.value.applying || aiGen.value.generating) return
  const target = aiSelectedCount.value < aiGen.value.candidates.length
  aiGen.value.candidates.forEach(c => { c.selected = target })
}

/** 基线绑定/关联后同步本地用例集字段，避免再次打开抽屉时状态滞后。 */
function onRequirementLinked(baselineId: string, setId: string): void {
  const set = caseSets.value.find(item => item.id === setId)
  if (set) set.requirement_baseline_id = baselineId
}

/** 评审工作台回滚后会新建草稿；重新拉列表并选中新集合。 */
async function onReviewRestored(caseSetId: string): Promise<void> {
  await loadCaseSets()
  // 必须走统一的切换入口：回滚会换集合，若当前表格有未保存编辑，
  // 直接 selectCaseSet 会在 loadCases 里清空编辑且不给任何提示。
  requestSelectCaseSet(caseSetId)
}

/** 需求覆盖自检：独立请求，只提示未覆盖的功能点，不修改候选内容。 */
async function runCoverageCheck() {
  const state = aiGen.value
  if (state.coverageLoading || state.generating || state.applying) return
  const selected = state.candidates.filter(candidate => candidate.selected && candidate.name.trim())
  if (!selected.length) {
    message.warning('请先勾选至少一条有名称的候选')
    return
  }
  state.coverageLoading = true
  state.coverage = null
  const seq = ++coverageSeq
  const input = state.candidateInput || sourcePayload()
  // 覆盖结果必须对应当前勾选批次；检查期间候选被替换/改选时丢弃旧响应。
  const fingerprint = selected
    .map(candidate => [candidate.name.trim(), candidate.strategy, candidate.module, candidate.feature_point].join('|'))
    .join('\n')
  try {
    const result = await api.cases.checkCoverage({
      source_text: input.source_text,
      ...(input.source_doc_id ? { source_doc_id: input.source_doc_id } : {}),
      cases: selected.map(candidate => ({
        name: candidate.name.trim(),
        strategy: candidate.strategy,
        module: candidate.module,
        feature_point: candidate.feature_point,
      })),
    })
    const current = state.candidates
      .filter(candidate => candidate.selected && candidate.name.trim())
      .map(candidate => [candidate.name.trim(), candidate.strategy, candidate.module, candidate.feature_point].join('|'))
      .join('\n')
    if (fingerprint !== current) return
    state.coverage = result
  } catch (err: unknown) {
    if (seq !== coverageSeq || fingerprint !== state.candidates
      .filter(candidate => candidate.selected && candidate.name.trim())
      .map(candidate => [candidate.name.trim(), candidate.strategy, candidate.module, candidate.feature_point].join('|'))
      .join('\n')) return
    message.error(getErrorMessage(err, '需求覆盖检查失败'))
  } finally {
    if (seq === coverageSeq) state.coverageLoading = false
  }
}

/** 把已追加行的后续编辑同步回候选；原草稿只在新草稿创建成功后移除本批行。 */
function syncAppliedCandidateRows() {
  const state = aiGen.value
  const selected = state.candidates.filter(candidate => candidate.selected)
  selected.forEach((candidate, index) => {
    const row = cases.value.find(item => item.id === state.appliedCaseIds[index])
    if (!row) return
    candidate.name = row.name
    candidate.module = row.module
    candidate.submodule = row.submodule
    candidate.feature_point = row.feature_point
    candidate.strategy = row.strategy
    candidate.priority = row.priority
    candidate.preconditions = row.preconditions
    candidate.stepsText = row.steps?.join('\n') || ''
    candidate.expected_result = row.expected_result
    candidate.source = { ...candidate.source, ...row.extras } as TestCase
  })
}

function moveCandidatesToNewDraft() {
  const state = aiGen.value
  if (!state.appliedToSetId || state.applying || savingCases.value) return
  if (activeSetId.value !== state.appliedToSetId || loadedSetId.value !== state.appliedToSetId) {
    message.warning('请先返回原草稿核对候选，再改存新草稿')
    return
  }
  if (state.rehomePending) {
    state.rehomePending = false
    state.target = 'current'
    return
  }
  syncAppliedCandidateRows()
  state.rehomePending = true
  state.target = 'new'
  message.info('新草稿保存成功后才会从原草稿移除本批候选；原有编辑将保留')
}

function finishCandidateRehome() {
  const state = aiGen.value
  const ids = new Set(state.appliedCaseIds)
  cases.value = cases.value.filter(row => !ids.has(row.id))
  selectedCaseIds.value = selectedCaseIds.value.filter(id => !ids.has(id))
  hasUnsavedChanges.value = state.appliedBaseUnsaved
    || JSON.stringify(cases.value.map(casePayload)) !== state.appliedBaseSnapshot
  state.appliedToSetId = ''
  state.appliedCaseIds = []
  state.appliedBaseSnapshot = ''
  state.rehomePending = false
  state.target = 'new'
}

/** 新草稿原子创建，当前草稿采纳后保存；失败时保留候选以便核对与重试。 */
async function commitAiCandidates() {
  if (aiBusy.value) return
  const selected = aiGen.value.candidates.filter(c => c.selected)
  if (!selected.length) return
  const batch = candidateVersion
  aiGen.value.applying = true
  try {
    if (aiGen.value.target === 'new' && (!aiGen.value.appliedToSetId || aiGen.value.rehomePending)) {
      const name = aiGen.value.newSetName.trim()
      if (!name) {
        message.warning('请输入新草稿名称')
        return
      }
      if (aiGen.value.rehomePending) {
        if (activeSetId.value !== aiGen.value.appliedToSetId || loadedSetId.value !== aiGen.value.appliedToSetId) {
          message.warning('请先返回原草稿核对候选，再改存新草稿')
          return
        }
        syncAppliedCandidateRows()
      }
      const created = await api.cases.createSetFromCandidates({ name, cases: selected.map(candidatePayload),
        ...(aiGen.value.sourceJobId ? { source_job_id: aiGen.value.sourceJobId } : {}) })
      if (aiGen.value.rehomePending) finishCandidateRehome()
      caseSets.value.unshift(created)
      const root = folders.value.find(folder => folder.id === 'cases')
      if (root) root.items = caseSets.value
      if (batch === candidateVersion) {
        aiGen.value.candidates = []
        aiGen.value.sourceJobId = ''
        aiGen.value.show = false
      }
      message.success(`已保存 ${selected.length} 条候选到新草稿「${name}」，审核后再确认入库`)
      requestSelectCaseSet(created.id)
      return
    }
    if (!canEditCases.value || !currentSet.value) {
      message.warning('当前用例集已不可编辑，请改为新建草稿')
      return
    }
    if (aiGen.value.supplementSetId && aiGen.value.supplementSetId !== currentSet.value.id) {
      message.warning('请返回原草稿采纳补生成候选，或改为新建草稿')
      return
    }
    if (aiGen.value.appliedToSetId && aiGen.value.appliedToSetId !== currentSet.value.id) return
    if (!aiGen.value.appliedToSetId) {
      let baseNum = cases.value.length
      aiGen.value.appliedBaseUnsaved = hasUnsavedChanges.value
      aiGen.value.appliedBaseSnapshot = JSON.stringify(cases.value.map(casePayload))
      aiGen.value.appliedCaseIds = []
      selected.forEach(cand => {
        const id = `temp-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`
        aiGen.value.appliedCaseIds.push(id)
        cases.value.push({
          id,
          set_id: activeSetId.value,
          code: `TC-${String(++baseNum).padStart(3, '0')}`,
          name: cand.name,
          module: cand.module,
          submodule: cand.submodule,
          feature_point: cand.feature_point,
          strategy: cand.strategy,
          priority: cand.priority,
          preconditions: cand.preconditions,
          steps: cand.stepsText.split('\n').map(step => step.trim()).filter(Boolean),
          expected_result: cand.expected_result,
          checked: false,
          extras: {},
          source: cand.source,
        })
      })
      hasUnsavedChanges.value = true
      aiGen.value.appliedToSetId = currentSet.value.id
    }
    if (!await persistCases()) {
      if (!aiGen.value.appliedToSetId) {
        aiGen.value.show = false
        message.info('候选已保存，后续本地修改仍待保存')
        return
      }
      if (!saveConflict.value) message.warning('候选已保留在当前草稿，保存失败；可重试保存')
      return
    }
    aiGen.value.appliedToSetId = ''
    aiGen.value.rehomePending = false
    aiGen.value.appliedCaseIds = []
    aiGen.value.appliedBaseSnapshot = ''
    if (batch === candidateVersion) {
      aiGen.value.candidates = []
      aiGen.value.show = false
    }
    message.success(`已保存 ${selected.length} 条候选到当前草稿，审核后再确认入库`)
  } catch (err: unknown) {
    message.error(getErrorMessage(err, '采纳候选失败，候选仍保留在审核列表'))
  } finally {
    aiGen.value.applying = false
  }
}

function onGlobalKeydown(e: KeyboardEvent) {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') {
    if (hasUnsavedChanges.value && currentSet.value?.status === 'generated') {
      e.preventDefault()
      void persistCases()
    }
  }
}

/** 浏览器刷新/关闭时提示未保存修改，避免整页刷新静默丢失编辑。 */
function onBeforeUnload(event: BeforeUnloadEvent) {
  if (!hasUnsavedChanges.value) return
  event.preventDefault()
  event.returnValue = ''
}

onBeforeRouteLeave(async () => {
  if (!hasUnsavedChanges.value) return true
  if (savingCases.value) {
    message.warning('正在保存，请稍候再离开')
    return false
  }
  return await new Promise<boolean>((resolve) => {
    dialog.warning({
      title: '存在未保存的用例修改',
      content: '离开本页会丢失尚未保存的编辑；可先保存，或留在本页继续处理。',
      positiveText: '保存并离开',
      negativeText: '留在本页',
      onPositiveClick: async () => {
        const saved = await persistCases()
        if (!saved || hasUnsavedChanges.value) return false
        resolve(true)
        return true
      },
      onNegativeClick: () => resolve(false),
      onClose: () => resolve(false),
      onMaskClick: () => resolve(false),
    })
  })
})

onMounted(() => {
  void loadCaseSets()
  if (route.query.generate === '1') openAiGenDrawer()
  window.addEventListener('keydown', onGlobalKeydown)
  window.addEventListener('beforeunload', onBeforeUnload)
})

onUnmounted(() => {
  loadVersion++
  supplementRun?.abort()
  window.removeEventListener('keydown', onGlobalKeydown)
  window.removeEventListener('beforeunload', onBeforeUnload)
  // 拖拽中离开页面时 mouseup 不会到达：主动解绑，避免 window 监听泄漏。
  stopTreeResize?.()
})
</script>

<style scoped src="../styles/views/cases.css"></style>
