<template>
  <div class="user-workspaces-page" @keydown="handleGlobalKeydown">
    <!-- 顶部状态栏：工作区切换 + 容量水位 + 工作区管理 -->
    <div class="workspace-header-bar">
      <div class="header-left">
        <div class="workspace-selector-group">
          <label class="selector-label" for="workspace-selector">当前工作区</label>
          <select
            :value="selectedWorkspaceId"
            class="workspace-select"
            id="workspace-selector"
            :disabled="busy || loading || saving || uploading"
            @change="handleWorkspaceChange"
          >
            <option v-for="ws in items" :key="ws.id" :value="ws.id">
              {{ ws.name }} {{ ws.deleted ? '(已注销)' : '' }}
            </option>
          </select>
          <span v-if="currentWorkspace" :class="['status-pill', currentWorkspace.deleted ? 'pill-deleted' : 'pill-active']">
            {{ currentWorkspace.deleted ? '已注销' : '活跃' }}
          </span>
        </div>

        <!-- 远程工作区：显示连接目标，容量与本地目录无关 -->
        <div v-if="isRemoteWorkspace && currentWorkspace" class="storage-meter">
          <div class="meter-info">
            <span class="meter-title">远程目录:</span>
            <span class="mono meter-value">
              {{ currentWorkspace.ssh_user }}@{{ currentWorkspace.ssh_host }}:{{ currentWorkspace.remote_root }}
            </span>
            <span class="meter-count">（SFTP 读写 · 白名单主机）</span>
          </div>
        </div>
        <!-- 存储容量水位指示（仅本地工作区） -->
        <div v-else-if="currentWorkspace?.folder" class="storage-meter">
          <div class="meter-info">
            <span class="meter-title">容量用量:</span>
            <span class="mono meter-value">{{ formatBytes(currentWorkspace.folder.total_bytes) }}<template v-if="currentWorkspace.quota_bytes != null"> / {{ currentWorkspace.quota_bytes > 0 ? formatBytes(currentWorkspace.quota_bytes) : '不限' }}</template></span>
            <span class="meter-count">({{ currentWorkspace.folder.file_count }} 个文件)</span>
          </div>
          <div v-if="(currentWorkspace.quota_bytes ?? 0) > 0" class="meter-track">
            <div
              class="meter-fill"
              :style="{ width: `${storagePercent}%` }"
              :class="{ 'meter-warning': storagePercent > 80, 'meter-danger': storagePercent > 95 }"
            />
          </div>
        </div>
      </div>

      <div class="header-right">
        <button class="btn btn-sm btn-primary" :disabled="busy" @click="openCreateModal">
          <svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
            <line x1="12" y1="5" x2="12" y2="19" />
            <line x1="5" y1="12" x2="19" y2="12" />
          </svg>
          <span>新建工作区</span>
        </button>
        <template v-if="currentWorkspace && !currentWorkspace.deleted">
          <button class="btn btn-sm" :disabled="busy" @click="openRenameModal(currentWorkspace)">
            工作区改名
          </button>
          <button class="btn btn-sm btn-danger-soft" :disabled="busy" @click="confirmDelete(currentWorkspace)">
            注销
          </button>
        </template>
        <template v-else-if="currentWorkspace && currentWorkspace.deleted">
          <button class="btn btn-sm btn-danger-soft" :disabled="busy" @click="confirmPurge(currentWorkspace)">
            清空并删除
          </button>
        </template>
        <button class="btn btn-sm" :disabled="loading || busy" @click="toggleDeleted">
          {{ showDeleted ? '返回活跃' : '查看已注销' }}
        </button>
        <button class="btn btn-sm" :disabled="loading || busy" title="刷新工作区" @click="refreshAll">
          刷新
        </button>
      </div>
    </div>

    <!-- IDE 主工作台：左侧文件资源管理器 + 右侧多模画布 -->
    <div class="workspace-studio-container">
      <!-- 左侧：文件资源管理器 -->
      <div class="explorer-panel">
        <div class="explorer-header">
          <div class="explorer-title">
            <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2">
              <path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z" />
            </svg>
            <span>文件列表</span>
            <span v-if="isRemoteWorkspace && currentWorkspace && !currentWorkspace.deleted" class="readonly-pill">只读</span>
          </div>
          <div class="explorer-actions">
            <button class="icon-btn" :title="writeGuardTitle || '新建文件'" :disabled="!canWriteFiles" @click="promptCreate('file')">
              <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2">
                <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
                <polyline points="14 2 14 8 20 8" />
                <line x1="12" y1="18" x2="12" y2="12" />
                <line x1="9" y1="15" x2="15" y2="15" />
              </svg>
            </button>
            <button class="icon-btn" :title="writeGuardTitle || '新建文件夹'" :disabled="!canWriteFiles" @click="promptCreate('dir')">
              <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2">
                <path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z" />
                <line x1="12" y1="11" x2="12" y2="17" />
                <line x1="9" y1="14" x2="15" y2="14" />
              </svg>
            </button>
            <button
              v-if="!isRemoteWorkspace"
              class="icon-btn"
              title="上传文件 (支持音视频/图片/文档，可拖拽放入)"
              :disabled="!currentWorkspace || currentWorkspace.deleted || uploading"
              @click="triggerUpload"
            >
              <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" />
                <polyline points="17 8 12 3 7 8" />
                <line x1="12" y1="3" x2="12" y2="15" />
              </svg>
            </button>
            <input
              ref="fileUploadInputRef"
              type="file"
              style="display: none"
              multiple
              @change="handleFileInputChange"
            />
            <button
              v-if="needsSshPassword"
              class="icon-btn"
              :title="sshPwdSet ? 'SSH 密码已设置（点击修改）' : '设置 SSH 密码（仅本会话）'"
              :aria-label="sshPwdSet ? 'SSH 密码已设置（点击修改）' : '设置 SSH 密码（仅本会话）'"
              @click="openSshPwdModal"
            >
              <svg v-if="sshPwdSet" viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                <rect x="3" y="11" width="18" height="11" rx="2" />
                <path d="M7 11V7a5 5 0 0 1 9.9-1" />
              </svg>
              <svg v-else viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                <circle cx="7.5" cy="15.5" r="4.5" />
                <path d="m21 2-9.6 9.6M15.5 7.5 18 10" />
              </svg>
            </button>
            <button
              v-if="isRemoteWorkspace"
              class="icon-btn"
              title="在远程执行命令（提交后需确认）"
              :disabled="!currentWorkspace || currentWorkspace.deleted"
              @click="openExecModal"
            >
              ⌘
            </button>
            <button class="icon-btn" title="刷新文件树" :disabled="treeLoading" @click="loadTree">
              <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2">
                <polyline points="23 4 23 10 17 10" />
                <polyline points="1 20 1 14 7 14" />
                <path d="M3.51 9a9 9 0 0 1 14.85-3.36L23 10M1 14l4.64 4.36A9 9 0 0 0 20.49 15" />
              </svg>
            </button>
            <button class="icon-btn" :title="allExpanded ? '全部折叠' : '全部展开'" @click="toggleExpandAll">
              <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2">
                <g v-if="allExpanded">
                  <polyline points="4 14 10 14 10 20" />
                  <polyline points="20 10 14 10 14 4" />
                </g>
                <g v-else>
                  <polyline points="15 3 21 3 21 9" />
                  <polyline points="9 21 3 21 3 15" />
                </g>
              </svg>
            </button>
          </div>
        </div>

        <!-- 快速过滤搜索 -->
        <div class="explorer-filter">
          <input
            v-model="searchKeyword"
            type="text"
            class="filter-input"
            placeholder="过滤文件..."
          />
          <span v-if="searchKeyword" class="clear-search" @click="searchKeyword = ''"><GlyphIcon name="x" :size="14" /></span>
        </div>

        <!-- 树形节点列表（支持直接拖拽文件上传） -->
        <div
          class="tree-container"
          :class="{ 'is-dragging-over': isDraggingOver }"
          @dragover.prevent="isDraggingOver = true"
          @dragleave.prevent="isDraggingOver = false"
          @drop.prevent="handleDropUpload"
        >
          <div v-if="uploading" class="tree-loading">正在上传文件…</div>
          <div v-else-if="treeLoading" class="tree-loading">加载文件树…</div>
          <div v-else-if="!fileTree.length" class="tree-empty">
            {{ isRemoteWorkspace ? '远端目录为空；远程工作区仅支持浏览。' : '暂无文件，可新建或拖入文件。' }}
          </div>
          <div v-else class="tree-nodes">
            <template v-for="node in filteredTree" :key="node.path">
              <div
                class="tree-node-row"
                :class="{
                  'is-active': activeFile?.path === node.path,
                  'is-dir': node.kind === 'dir',
                }"
                :style="{ paddingLeft: `${node._depth * 16 + 8}px` }"
                @click="handleNodeClick(node)"
              >
                <!-- 目录折叠箭头 -->
                <span
                  v-if="node.kind === 'dir'"
                  class="expand-arrow"
                  :class="{ 'arrow-open': expandedKeys.has(node.path) }"
                  @click.stop="toggleExpand(node.path)"
                >
                  ▶
                </span>
                <span v-else class="arrow-placeholder" />

                <!-- 文件/目录语义化图标 -->
                <span class="file-icon">{{ getFileIcon(node) }}</span>

                <!-- 文件名 -->
                <span class="node-name" :title="node.path">{{ node.name }}</span>

                <!-- 悬浮快捷操作 -->
                <div class="node-hover-actions">
                  <button
                    class="node-act-btn"
                    :title="writeGuardTitle || '重命名'"
                    :disabled="!canWriteFiles"
                    @click.stop="openRenamePathModal(node)"
                  >
                    <svg viewBox="0 0 24 24" width="12" height="12" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                      <path d="M17 3a2.828 2.828 0 1 1 4 4L7.5 20.5 2 22l1.5-5.5L17 3z" />
                    </svg>
                  </button>
                  <button
                    class="node-act-btn btn-del"
                    title="删除"
                    :disabled="!currentWorkspace || currentWorkspace.deleted"
                    @click.stop="confirmDeletePath(node)"
                  >
                    <svg viewBox="0 0 24 24" width="12" height="12" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                      <polyline points="3 6 5 6 21 6" />
                      <path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2" />
                    </svg>
                  </button>
                </div>
              </div>
            </template>
          </div>
        </div>
      </div>

      <!-- 右侧：多模编辑与预览画布 -->
      <div class="canvas-panel">
        <!-- 未打开任何文件时的欢迎空态 -->
        <div v-if="!activeFile" class="canvas-empty-state">
          <div class="empty-hero">
            <div class="hero-logo">
              <svg viewBox="0 0 24 24" width="48" height="48" fill="none" stroke="currentColor" stroke-width="1.5">
                <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
                <polyline points="14 2 14 8 20 8" />
                <line x1="16" y1="13" x2="8" y2="13" />
                <line x1="16" y1="17" x2="8" y2="17" />
                <polyline points="10 9 9 9 8 9" />
              </svg>
            </div>
            <h2 class="hero-title">{{ currentWorkspace?.name || '我的工作区' }}</h2>
            <p class="hero-desc">从文件列表选择文件，预览内容或编辑代码和 Markdown。</p>

            <div class="hero-shortcuts">
              <div class="shortcut-card">
                <span class="shortcut-key">{{ modifierKey }} + S</span>
                <span class="shortcut-desc">快捷保存当前修改</span>
              </div>
              <div class="shortcut-card">
                <span class="shortcut-key">媒体预览</span>
                <span class="shortcut-desc">视频倍速播放与原图画廊</span>
              </div>
              <div class="shortcut-card">
                <span class="shortcut-key">分屏对照</span>
                <span class="shortcut-desc">Markdown 实时渲染</span>
              </div>
            </div>

            <div class="quick-create-strip">
              <button
                class="btn btn-sm"
                :disabled="!canWriteFiles"
                :title="writeGuardTitle || '新建 Python 脚本'"
                @click="quickCreateCode"
              >
                <svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                  <line x1="12" y1="5" x2="12" y2="19" />
                  <line x1="5" y1="12" x2="19" y2="12" />
                </svg>
                <span>新建 Python 脚本</span>
              </button>
              <button
                class="btn btn-sm"
                :disabled="!canWriteFiles"
                :title="writeGuardTitle || '新建 Markdown 报告'"
                @click="quickCreateMarkdown"
              >
                <svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                  <line x1="12" y1="5" x2="12" y2="19" />
                  <line x1="5" y1="12" x2="19" y2="12" />
                </svg>
                <span>新建 Markdown 报告</span>
              </button>
              <span v-if="!currentWorkspace" class="quick-create-hint">先新建工作区后即可创建文件</span>
            </div>
          </div>
        </div>

        <!-- 已打开文件：顶部工具条 + 专属视图 -->
        <div v-else class="active-file-workspace">
          <!-- 画布顶栏 -->
          <div class="canvas-topbar">
            <div class="topbar-left">
              <span class="file-top-icon">{{ getFileIcon(activeFile) }}</span>
              <span class="file-top-path mono">{{ activeFile.path }}</span>
              <span v-if="isVideo" class="media-badge">视频</span>
              <span v-else-if="isAudio" class="media-badge">音频</span>
              <span v-else-if="isImage" class="media-badge">图片</span>
              <span v-if="isDirty" class="dirty-badge" title="有未保存修改">● 未保存</span>
              <span class="file-size-tag">{{ formatBytes(activeFile.size) }}</span>
            </div>

            <div class="topbar-right">
              <!-- Markdown 专属模式切换 -->
              <div v-if="isMarkdown" class="md-mode-switch">
                <button
                  class="mode-btn"
                  :class="{ 'is-active': mdViewMode === 'split' }"
                  title="分屏对照模式"
                  @click="mdViewMode = 'split'"
                >
                  分屏对照
                </button>
                <button
                  class="mode-btn"
                  :class="{ 'is-active': mdViewMode === 'preview' }"
                  title="纯预览模式"
                  @click="mdViewMode = 'preview'"
                >
                  仅预览
                </button>
                <button
                  class="mode-btn"
                  :class="{ 'is-active': mdViewMode === 'edit' }"
                  title="纯源码编辑"
                  @click="mdViewMode = 'edit'"
                >
                  仅源码
                </button>
              </div>

              <!-- 保存按钮（带 Ctrl+S 提示） -->
              <button
                v-if="!activeFile.is_binary && !isImage && !isVideo && !isAudio"
                class="btn btn-sm"
                :class="isDirty ? 'btn-primary' : ''"
                :disabled="saving || !isDirty || currentWorkspace?.deleted"
                @click="saveCurrentFile"
              >
                <svg v-if="!saving" viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                  <path d="M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11l5 5v11a2 2 0 0 1-2 2z" />
                  <polyline points="17 21 17 13 7 13 7 21" />
                  <polyline points="7 3 7 8 15 8" />
                </svg>
                <span>{{ saving ? '保存中…' : '保存 (' + modifierKey + '+S)' }}</span>
              </button>

              <!-- 下载文件按钮 -->
              <button class="btn btn-sm" title="下载原文件" @click="downloadActiveFile">
                下载
              </button>

              <!-- 关闭按钮 -->
              <button class="close-file-btn" title="关闭" @click="() => closeActiveFile(false)">
                <GlyphIcon name="x" :size="16" />
              </button>
            </div>
          </div>

          <!-- 画布内容区 -->
          <div class="canvas-content-area">
            <div v-if="contentLoading" class="content-loading-mask">加载文件内容…</div>

            <!-- 1. Markdown 视图（支持分屏对照 / 纯预览 / 纯编辑） -->
            <template v-else-if="isMarkdown">
              <div class="markdown-split-layout" :class="`layout-${mdViewMode}`">
                <!-- 左列：源码编辑器 -->
                <div v-show="mdViewMode !== 'preview'" class="md-editor-col">
                  <WorkspaceCodeEditor
                    v-model="editorContent"
                    language="Markdown"
                    :readonly="currentWorkspace?.deleted"
                    @save="saveCurrentFile"
                  />
                </div>
                <!-- 右列：富文本渲染器 -->
                <div v-show="mdViewMode !== 'edit'" class="md-preview-col">
                  <div class="preview-scroll-wrapper">
                    <MarkdownView :content="editorContent || '*(暂无内容)*'" />
                  </div>
                </div>
              </div>
            </template>

            <!-- 2. 视频播放器视图 -->
            <template v-else-if="isVideo">
              <WorkspaceVideoViewer
                v-if="videoStreamUrl"
                :src="videoStreamUrl"
                :file-name="activeFile.name"
                :file-size="activeFile.size"
                :fallback-blob-url="videoBlobUrl"
                @download="downloadActiveFile"
              />
            </template>

            <!-- 3. 图片画廊视图 -->
            <template v-else-if="isImage">
              <WorkspaceImageViewer
                v-if="imageBlobUrl"
                :src="imageBlobUrl"
                :alt="activeFile.name"
                :file-size="activeFile.size"
              />
            </template>

            <!-- 4. 代码/普通文本编辑器 -->
            <template v-else-if="!activeFile.is_binary && !activeFile.is_large">
              <WorkspaceCodeEditor
                v-model="editorContent"
                :language="detectLanguage(activeFile.name)"
                :readonly="currentWorkspace?.deleted"
                @save="saveCurrentFile"
              />
            </template>

            <!-- 4. 二进制或超大文件 -->
            <template v-else>
              <div class="binary-file-card">
                <div class="binary-icon"><GlyphIcon name="package" :size="34" /></div>
                <h3>{{ activeFile.name }}</h3>
                <p class="binary-tip">
                  {{ activeFile.is_large ? '该文件大小超出 5MB 在线编辑上限' : '该文件为二进制格式，不支持在线文本编辑' }}
                </p>
                <div class="binary-meta">
                  <span>文件大小: {{ formatBytes(activeFile.size) }}</span>
                  <span v-if="activeFile.updated_at">修改时间: {{ formatDateTime(activeFile.updated_at, '—') }}</span>
                </div>
                <button class="btn btn-primary" @click="downloadActiveFile">下载到本地查看</button>
              </div>
            </template>
          </div>
        </div>
      </div>
    </div>

    <!-- 弹窗 1：新建工作区 -->
    <div v-if="showCreateWsModal" class="modal-backdrop" @click.self="showCreateWsModal = false">
      <div class="modal-card">
        <h3 class="modal-title">新建工作区</h3>
        <p class="modal-subtitle">创建新的自管沙箱数据目录，支持会话独立绑定与读写。</p>
        <div class="form-group">
          <label>工作区名称</label>
          <input
            v-model="newWsName"
            class="input modal-input"
            placeholder="例如：大模型评测主库"
            :maxlength="WORKSPACE_NAME_MAX"
            autofocus
            @keyup.enter="submitCreateWorkspace"
          />
          <span class="form-hint">{{ newWsName.length }} / {{ WORKSPACE_NAME_MAX }} 字</span>
        </div>
        <div class="form-group">
          <label>工作区类型</label>
          <select v-model="newWsKind" class="input modal-input">
            <option value="local">本地目录（平台沙箱）</option>
            <option value="ssh">远程 SSH 目录</option>
          </select>
        </div>
        <template v-if="newWsKind === 'ssh'">
          <div class="form-group">
            <label>认证方式</label>
            <select v-model="newWsAuth" class="input modal-input">
              <option value="key_file">私钥文件（服务端预置）</option>
              <option value="password">密码（每次连接临时输入，不落库）</option>
            </select>
          </div>
          <div v-if="newWsAuth === 'password'" class="form-group">
            <label>连接密码（仅用于浏览目录，不保存）</label>
            <input
              v-model="browsePassword"
              type="password"
              class="input modal-input"
              placeholder="输入该账号密码后可浏览远程目录"
            />
          </div>
          <p class="modal-subtitle" style="margin: 4px 0 10px">
            远程工作区通过 SFTP 读写、可执行单条命令；私钥放在服务器 workdir，
            平台只按文件名引用。能否连上由目标机是否接受该公钥决定；服务端若配置了
            WORKSPACE_SSH_ALLOWED_HOSTS，则只允许其中的主机。
          </p>
          <div class="form-group">
            <label>主机</label>
            <input v-model="newWsHost" class="input modal-input" placeholder="例如：build-01 或 10.0.0.8" />
          </div>
          <div class="form-group">
            <label>端口</label>
            <input v-model.number="newWsPort" type="number" class="input modal-input" placeholder="22" />
          </div>
          <div class="form-group">
            <label>登录用户</label>
            <input v-model="newWsUser" class="input modal-input" placeholder="例如：deploy" />
          </div>
          <div v-if="newWsAuth === 'key_file'" class="form-group">
            <label>私钥文件名</label>
            <input v-model="newWsKeyName" class="input modal-input" placeholder="例如：id_ed25519_build" />
          </div>
          <p v-else class="exec-hint">
            选择密码后，创建时不做连通性探测；首次打开工作区时在页面填入 SSH 密码即可，
            密码只保存在当前标签页，关闭即失效。
          </p>
          <div class="form-group">
            <label>远程根目录</label>
            <div class="row" style="gap: 8px; align-items: center">
              <input
                v-model="newWsRoot"
                class="input modal-input"
                placeholder="/srv/workspace（可填 / 但权限更大）"
              />
              <button
                type="button"
                class="btn btn-secondary"
                :disabled="browseLoading"
                @click="browseTo(newWsRoot || '/')"
              >
                {{ browseLoading ? '连接中…' : '浏览' }}
              </button>
            </div>
            <p class="exec-hint" style="margin: 6px 0 0">
              点「浏览」连接服务器后逐层选择目录，选中的路径会回填到这里。
            </p>
          </div>
        </template>
        <div class="modal-actions">
          <button class="btn" :disabled="busy" @click="showCreateWsModal = false">取消</button>
          <button class="btn btn-primary" :disabled="busy || !newWsName.trim()" @click="submitCreateWorkspace">
            立即创建
          </button>
        </div>
      </div>
    </div>

    <!-- 弹窗 5：选择远程目录 -->
    <div v-if="showBrowseModal" class="modal-backdrop" @click.self="showBrowseModal = false">
      <div class="modal-card">
        <h3 class="modal-title">选择远程目录</h3>
        <p class="exec-hint">
          {{ newWsHost }} · 当前路径：<span class="mono">{{ browsePath }}</span>
        </p>
        <p v-if="browseError" class="exec-hint" style="color: #b4544e">{{ browseError }}</p>
        <div class="browse-list">
          <button
            v-if="browseParent"
            type="button"
            class="browse-row"
            @click="browseTo(browseParent)"
          >
            ⬆ 上级目录
          </button>
          <button
            v-for="dir in browseEntries"
            :key="dir.path"
            type="button"
            class="browse-row"
            @click="browseTo(dir.path)"
          >
            <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" style="vertical-align: -2px; margin-right: 6px" aria-hidden="true">
              <path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z" />
            </svg>
            {{ dir.name }}
          </button>
          <p v-if="!browseEntries.length && !browseError" class="exec-hint" style="padding: 10px">
            该目录下没有子目录
          </p>
        </div>
        <div class="modal-actions">
          <button class="btn" @click="showBrowseModal = false">取消</button>
          <button class="btn btn-primary" @click="chooseBrowseDir">选择当前目录</button>
        </div>
      </div>
    </div>

    <!-- 弹窗 4：SSH 密码（只存页面内存，不落浏览器存储，服务端不落库） -->
    <div v-if="showSshPwdModal" class="modal-backdrop" @click.self="showSshPwdModal = false">
      <div class="modal-card">
        <h3 class="modal-title">SSH 密码</h3>
        <p class="exec-hint">
          {{ currentWorkspace?.ssh_user }}@{{ currentWorkspace?.ssh_host }} ·
          密码只保存在当前页面内存中，不写入浏览器存储，刷新或关闭页面即失效；服务端不存储、不写日志。
        </p>
        <div class="form-group">
          <label>密码</label>
          <input
            v-model="sshPwdInput"
            type="password"
            class="input modal-input"
            placeholder="输入目标机该账号的密码"
            @keyup.enter="saveSshPwd"
          />
        </div>
        <div class="modal-actions">
          <button class="btn" @click="showSshPwdModal = false">取消</button>
          <button v-if="sshPwdSet" class="btn" @click="clearSshPwd">清除已保存密码</button>
          <button class="btn btn-primary" :disabled="!sshPwdInput" @click="saveSshPwd">
            保存到本次会话
          </button>
        </div>
      </div>
    </div>

    <!-- 弹窗 3：远程命令（两阶段：请求 → 确认） -->
    <div v-if="showExecModal" class="modal-backdrop" @click.self="closeExecModal">
      <div class="modal-card">
        <h3 class="modal-title">远程命令</h3>
        <p v-if="!execPending && !execResult" class="exec-hint">
          命令将在 {{ currentWorkspace?.ssh_user }}@{{ currentWorkspace?.ssh_host }}:{{ currentWorkspace?.remote_root }}
          下执行；提交后需要再确认一次，确认前不会下发。
        </p>
        <template v-if="!execPending && !execResult">
          <div class="form-group">
            <label>命令</label>
            <textarea
              v-model="execCommand"
              class="input modal-input"
              rows="4"
              placeholder="例如：git status && ls -la"
            ></textarea>
          </div>
        </template>
        <template v-else-if="execPending">
          <div class="exec-preview">
            <p><b>目标</b>：{{ execPending.preview.host }} · {{ execPending.preview.root }}</p>
            <p><b>命令</b>：</p>
            <pre class="exec-code">{{ execPending.preview.command }}</pre>
            <p class="small tertiary">
              确认后立即执行，{{ execPending.expires_in_s }} 秒内有效，且只能执行一次。
            </p>
          </div>
        </template>
        <template v-else-if="execResult">
          <p class="small">
            退出码：{{ execResult.exit_code }}
            <span v-if="execResult.timeout">（超时中断）</span>
            <span v-else-if="execResult.truncated">（输出已截断）</span>
          </p>
          <pre class="exec-code">{{ execResult.stdout || execResult.stderr || '（无输出）' }}</pre>
        </template>
        <div class="modal-actions">
          <button class="btn" @click="closeExecModal">关闭</button>
          <template v-if="!execPending && !execResult">
            <button
              class="btn btn-primary"
              :disabled="execBusy || !execCommand.trim()"
              @click="requestExec"
            >
              请求执行
            </button>
          </template>
          <template v-else-if="execPending">
            <button class="btn" :disabled="execBusy" @click="rejectExec">取消</button>
            <button class="btn btn-primary" :disabled="execBusy" @click="confirmExec">确认执行</button>
          </template>
        </div>
      </div>
    </div>

    <!-- 弹窗 2：重命名工作区 -->
    <div v-if="showRenameWsModal" class="modal-backdrop" @click.self="showRenameWsModal = false">
      <div class="modal-card">
        <h3 class="modal-title">重命名工作区</h3>
        <div class="form-group">
          <label>新名称</label>
          <input
            ref="renameWsInputRef"
            v-model="renameWsValue"
            class="input modal-input"
            :maxlength="WORKSPACE_NAME_MAX"
            autofocus
            @focus="selectAllText"
            @keyup.enter="submitRenameWorkspace"
          />
        </div>
        <div class="modal-actions">
          <button class="btn" :disabled="busy" @click="showRenameWsModal = false">取消</button>
          <button class="btn btn-primary" :disabled="busy || !renameWsValue.trim()" @click="submitRenameWorkspace">
            保存
          </button>
        </div>
      </div>
    </div>

    <!-- 弹窗 3：新建文件 / 文件夹 -->
    <div v-if="showCreateItemModal" class="modal-backdrop" @click.self="showCreateItemModal = false">
      <div class="modal-card">
        <h3 class="modal-title">{{ createItemType === 'file' ? '新建文件' : '新建文件夹' }}</h3>
        <p class="modal-subtitle">所在父目录: /{{ createItemParentPath || '(根目录)' }}</p>
        <div class="form-group">
          <label>{{ createItemType === 'file' ? '文件名 (可包含后缀，如 report.md)' : '文件夹名' }}</label>
          <input
            ref="createItemInputRef"
            v-model="createItemName"
            class="input modal-input"
            :placeholder="createItemType === 'file' ? 'main.py / README.md' : 'assets / docs'"
            autofocus
            @focus="selectAllText"
            @keyup.enter="submitCreateItem"
          />
        </div>
        <div class="modal-actions">
          <button class="btn" :disabled="busy" @click="showCreateItemModal = false">取消</button>
          <button class="btn btn-primary" :disabled="busy || !createItemName.trim()" @click="submitCreateItem">
            确定创建
          </button>
        </div>
      </div>
    </div>

    <!-- 弹窗 4：重命名路径（文件/文件夹） -->
    <div v-if="showRenamePathModal" class="modal-backdrop" @click.self="showRenamePathModal = false">
      <div class="modal-card">
        <h3 class="modal-title">重命名 {{ renamingTargetNode?.kind === 'dir' ? '文件夹' : '文件' }}</h3>
        <div class="form-group">
          <label>新名称</label>
          <input
            ref="renamePathInputRef"
            v-model="renamePathValue"
            class="input modal-input"
            autofocus
            @focus="selectAllText"
            @keyup.enter="submitRenamePath"
          />
        </div>
        <div class="modal-actions">
          <button class="btn" :disabled="busy" @click="showRenamePathModal = false">取消</button>
          <button class="btn btn-primary" :disabled="busy || !renamePathValue.trim()" @click="submitRenamePath">
            确认修改
          </button>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { modifierKey } from '../utils/keyboard'
import { computed, nextTick, onMounted, onBeforeUnmount, ref, watch } from 'vue'
import { onBeforeRouteLeave } from 'vue-router'
import { useDialog, useMessage } from 'naive-ui'
import { api } from '../api/http'
import type {
  UserWorkspace,
  UserWorkspaceTreeNode,
  UserWorkspaceFileContent,
} from '../api/types'
import MarkdownView from '../components/agent/MarkdownView.vue'
import GlyphIcon from '../components/common/GlyphIcon.vue'
import WorkspaceCodeEditor from '../components/workspace/WorkspaceCodeEditor.vue'
import WorkspaceImageViewer from '../components/workspace/WorkspaceImageViewer.vue'
import WorkspaceVideoViewer from '../components/workspace/WorkspaceVideoViewer.vue'
import { formatBytes, formatDateTime } from '../utils/format'
import { clearSshPassword, hasSshPassword, setSshPassword } from '../utils/sshPasswordVault'
import { getErrorMessage } from '../utils/error'
import { WORKSPACE_NAME_MAX } from '../utils/workspaceName'
import { isLoggingOut } from '../utils/logoutState'

interface FlattenedNode extends UserWorkspaceTreeNode {
  _depth: number
}

const message = useMessage()
const dialog = useDialog()

// 状态：工作区
const items = ref<UserWorkspace[]>([])
const selectedWorkspaceId = ref<string>('')
const loading = ref(false)
const busy = ref(false)
const showDeleted = ref(false)

// 文件上传相关状态
const fileUploadInputRef = ref<HTMLInputElement | null>(null)
const uploading = ref(false)
const isDraggingOver = ref(false)

// 工作区弹窗
const showCreateWsModal = ref(false)
const newWsName = ref('')
// 远程 SSH 工作区：私钥只按文件名引用，真实私钥在服务器 WORKSPACE_SSH_KEY_DIR。
const newWsKind = ref<'local' | 'ssh'>('local')
const newWsHost = ref('')
const newWsPort = ref(22)
const newWsUser = ref('')
const newWsKeyName = ref('')
const newWsRoot = ref('/srv/workspace')
// password 认证：密码只在当前页面内存存活（utils/sshPasswordVault），服务端不落库。
const newWsAuth = ref<'key_file' | 'password'>('key_file')
const showSshPwdModal = ref(false)
const sshPwdInput = ref('')
const sshPwdSet = ref(false)
// 目录浏览：创建远程工作区时挑选 remote_root；browsePassword 仅用于本次连接。
const showBrowseModal = ref(false)
const browseLoading = ref(false)
const browseError = ref('')
const browsePath = ref('/')
const browseParent = ref<string | null>(null)
const browseEntries = ref<Array<{ name: string; path: string }>>([])
const browsePassword = ref('')
const showRenameWsModal = ref(false)
const renameWsValue = ref('')
const wsToRename = ref<UserWorkspace | null>(null)

// 状态：文件树
const rawTree = ref<UserWorkspaceTreeNode[]>([])
const treeLoading = ref(false)
const expandedKeys = ref<Set<string>>(new Set())
const searchKeyword = ref('')
const allExpanded = ref(false)

// 新建/重命名文件弹窗
const showCreateItemModal = ref(false)
const createItemType = ref<'file' | 'dir'>('file')
const createItemParentPath = ref('')
const createItemName = ref('')

const showRenamePathModal = ref(false)
const renamingTargetNode = ref<UserWorkspaceTreeNode | null>(null)
const renamePathValue = ref('')

// 状态：右侧活动文件
const activeFile = ref<UserWorkspaceFileContent | null>(null)
const editorContent = ref('')
const initialContent = ref('')
const contentLoading = ref(false)
const saving = ref(false)
const imageBlobUrl = ref<string | null>(null)
const videoStreamUrl = ref<string | null>(null)
const videoBlobUrl = ref<string | null>(null)
const mdViewMode = ref<'split' | 'preview' | 'edit'>('split')
// 请求序号在切换、关闭和卸载时失效，迟到响应不得恢复旧文件或 Blob。
let fileRequestId = 0
let treeRequestId = 0
// 当前文件树所属工作区：切换后即使加载失败也不能继续展示上一个工作区的目录。
let loadedTreeWorkspaceId = ''

const currentWorkspace = computed(() => {
  return items.value.find((w) => w.id === selectedWorkspaceId.value) || items.value[0] || null
})

/** 远程工作区：命令走 SFTP/SSH，本地专属操作（上传/新建）不展示。 */
const isRemoteWorkspace = computed(() => currentWorkspace.value?.kind === 'ssh')
// 远程（SSH）工作区本轮只做浏览：新建/重命名/上传/下载原文件在后端都被 _require_local 拦截，
// 这里统一收口，避免按钮可点但必然失败。
const canWriteFiles = computed(() => !!currentWorkspace.value && !currentWorkspace.value.deleted && !isRemoteWorkspace.value)
const writeGuardTitle = computed(() =>
  !currentWorkspace.value ? '请先新建或选择工作区'
    : currentWorkspace.value.deleted ? '工作区已注销，无法写入'
    : isRemoteWorkspace.value ? '远程工作区仅支持浏览，不能写入' : '',
)

/** 当前工作区是否走"临时密码"认证（密码只在页面内存，不落库、不落浏览器存储）。 */
const needsSshPassword = computed(
  () => isRemoteWorkspace.value && currentWorkspace.value?.auth_type === 'password',
)

function refreshSshPwdState(): void {
  const ws = currentWorkspace.value
  sshPwdSet.value = Boolean(ws && hasSshPassword(ws.id))
}

watch(needsSshPassword, refreshSshPwdState, { immediate: true })
watch(currentWorkspace, refreshSshPwdState)

function openSshPwdModal(): void {
  sshPwdInput.value = ''
  showSshPwdModal.value = true
}

function saveSshPwd(): void {
  const ws = currentWorkspace.value
  const password = sshPwdInput.value
  if (!ws || !password) return
  // 只存页面内存；发送时由 HTTP 拦截器编码为 base64 请求头（请求头只允许可见 ASCII）。
  setSshPassword(ws.id, password)
  sshPwdSet.value = true
  sshPwdInput.value = ''
  showSshPwdModal.value = false
  message.success('SSH 密码已保存到当前页面（刷新或关闭页面即失效）')
  // 立刻用新密码拉一次目录树：密码错了能当场发现，而不是等用户点文件才报错。
  void loadTree()
}

function clearSshPwd(): void {
  const ws = currentWorkspace.value
  if (!ws) return
  clearSshPassword(ws.id)
  sshPwdSet.value = false
  showSshPwdModal.value = false
  message.success('已清除当前页面保存的 SSH 密码')
}

// ─── 远程命令：先登记审批单，用户确认后才真正执行 ───
const showExecModal = ref(false)
const execCommand = ref('')
const execBusy = ref(false)
const execPending = ref<{
  approval_id: string
  expires_in_s: number
  preview: { host: string; root: string; command: string; timeout_s: number }
} | null>(null)
const execResult = ref<{
  exit_code: number
  stdout: string
  stderr: string
  truncated: boolean
  timeout?: boolean
} | null>(null)

function openExecModal(): void {
  showExecModal.value = true
  execCommand.value = ''
  execPending.value = null
  execResult.value = null
}

function closeExecModal(): void {
  showExecModal.value = false
  execPending.value = null
  execResult.value = null
}

async function requestExec(): Promise<void> {
  const ws = currentWorkspace.value
  const command = execCommand.value.trim()
  if (!ws || !command) return
  execBusy.value = true
  try {
    execPending.value = await api.workspaces.requestRemoteExec(ws.id, command)
  } catch (err) {
    message.error(err instanceof Error ? err.message : '提交失败')
  } finally {
    execBusy.value = false
  }
}

async function confirmExec(): Promise<void> {
  const ws = currentWorkspace.value
  const pending = execPending.value
  if (!ws || !pending) return
  execBusy.value = true
  try {
    execResult.value = await api.workspaces.confirmRemoteExec(ws.id, pending.approval_id)
    execPending.value = null
  } catch (err) {
    message.error(err instanceof Error ? err.message : '执行失败')
  } finally {
    execBusy.value = false
  }
}

async function rejectExec(): Promise<void> {
  const ws = currentWorkspace.value
  const pending = execPending.value
  if (ws && pending) {
    await api.workspaces.rejectRemoteExec(ws.id, pending.approval_id).catch(() => {})
  }
  execPending.value = null
}

const storagePercent = computed(() => {
  const bytes = currentWorkspace.value?.folder?.total_bytes ?? 0
  const maxBytes = currentWorkspace.value?.quota_bytes ?? 0
  return maxBytes > 0 ? Math.min(100, Math.round((bytes / maxBytes) * 100)) : 0
})

const isDirty = computed(() => {
  if (!activeFile.value || activeFile.value.is_binary || isImage.value || isVideo.value || isAudio.value) return false
  return editorContent.value !== initialContent.value
})

const isMarkdown = computed(() => {
  if (!activeFile.value) return false
  return activeFile.value.name.toLowerCase().endsWith('.md')
})

const isImage = computed(() => {
  if (!activeFile.value) return false
  const ext = activeFile.value.name.toLowerCase().split('.').pop() || ''
  return ['png', 'jpg', 'jpeg', 'svg', 'gif', 'webp', 'ico'].includes(ext)
})

const isVideo = computed(() => {
  if (!activeFile.value) return false
  const ext = activeFile.value.name.toLowerCase().split('.').pop() || ''
  return ['mp4', 'webm', 'ogg', 'mov', 'm4v', 'mkv', 'avi', 'flv', 'wmv'].includes(ext)
})

const isAudio = computed(() => {
  if (!activeFile.value) return false
  const ext = activeFile.value.name.toLowerCase().split('.').pop() || ''
  return ['mp3', 'wav', 'aac', 'flac', 'm4a', 'weba'].includes(ext)
})

// 平铺展开后的树节点，支持折叠控制与关键字检索
const fileTree = computed(() => rawTree.value)

const filteredTree = computed<FlattenedNode[]>(() => {
  const result: FlattenedNode[] = []
  const kw = searchKeyword.value.trim().toLowerCase()

  function traverse(nodes: UserWorkspaceTreeNode[], depth = 0): void {
    for (const node of nodes) {
      const matchName = !kw || node.name.toLowerCase().includes(kw)
      if (matchName || node.kind === 'dir') {
        result.push({ ...node, _depth: depth })
      }
      if (node.kind === 'dir' && node.children && (expandedKeys.value.has(node.path) || kw)) {
        traverse(node.children, depth + 1)
      }
    }
  }

  traverse(rawTree.value, 0)
  return result
})

function getFileIcon(node: { name: string; kind?: 'dir' | 'file' | 'link' }): string {
  if (node.kind === 'dir') return 'DIR'
  if (node.kind === 'link') return 'LNK'
  const name = node.name.toLowerCase()
  if (name.endsWith('.md')) return 'MD'
  if (name.endsWith('.py')) return 'PY'
  if (name.endsWith('.ts') || name.endsWith('.js')) return 'JS'
  if (name.endsWith('.vue')) return 'VUE'
  if (name.endsWith('.json')) return 'JSON'
  if (name.endsWith('.html')) return 'HTML'
  if (name.endsWith('.css') || name.endsWith('.scss')) return 'CSS'
  if (name.endsWith('.sh') || name.endsWith('.bash')) return 'SH'
  if (name.endsWith('.yaml') || name.endsWith('.yml') || name.endsWith('.toml')) return 'CFG'
  if (['png', 'jpg', 'jpeg', 'gif', 'svg', 'webp', 'ico'].some((ext) => name.endsWith('.' + ext))) return 'IMG'
  if (['mp4', 'webm', 'ogg', 'mov', 'm4v', 'mkv', 'avi', 'flv', 'wmv'].some((ext) => name.endsWith('.' + ext))) return 'VID'
  if (['mp3', 'wav', 'aac', 'flac', 'm4a', 'weba'].some((ext) => name.endsWith('.' + ext))) return 'AUD'
  if (['zip', 'tar', 'gz', '7z', 'rar'].some((ext) => name.endsWith('.' + ext))) return 'ZIP'
  if (['csv', 'tsv', 'xlsx', 'xls'].some((ext) => name.endsWith('.' + ext))) return 'DATA'
  if (name.endsWith('.pdf')) return 'PDF'
  return 'TXT'
}

function detectLanguage(name: string): string {
  const ext = name.toLowerCase().split('.').pop() || ''
  const map: Record<string, string> = {
    py: 'Python',
    ts: 'TypeScript',
    js: 'JavaScript',
    vue: 'Vue',
    json: 'JSON',
    html: 'HTML',
    css: 'CSS',
    md: 'Markdown',
    sh: 'Shell',
    bash: 'Shell',
    yml: 'YAML',
    yaml: 'YAML',
    sql: 'SQL',
    txt: 'Plain Text',
  }
  return map[ext] || 'Text'
}

// 加载工作区列表。多个入口（新建、重命名、删除、切换已删除、刷新）会并发触发；
// 只采纳最后一次请求的响应，避免旧响应覆盖新列表或误关当前文件。
let workspacesRequestId = 0
async function loadWorkspaces(preferredId?: string): Promise<void> {
  const requestId = ++workspacesRequestId
  loading.value = true
  try {
    const data = await api.workspaces.list({ include_deleted: showDeleted.value })
    if (requestId !== workspacesRequestId) return
    items.value = data.items
    if (items.value.length > 0) {
      // 自动刷新或新建工作区不能绕过未保存保护，保留草稿所在工作区。
      if (preferredId && items.value.some((w) => w.id === preferredId) && !isDirty.value) {
        if (preferredId !== selectedWorkspaceId.value) closeActiveFile(true)
        selectedWorkspaceId.value = preferredId
      } else if (!items.value.some((w) => w.id === selectedWorkspaceId.value)) {
        closeActiveFile(true)
        selectedWorkspaceId.value = items.value[0].id
      }
      await loadTree()
    } else {
      selectedWorkspaceId.value = ''
      loadedTreeWorkspaceId = ''
      rawTree.value = []
      closeActiveFile(true)
    }
  } catch (e) {
    if (requestId !== workspacesRequestId) return
    message.error(e instanceof Error ? e.message : '工作区加载失败')
  } finally {
    if (requestId === workspacesRequestId) loading.value = false
  }
}

async function handleWorkspaceChange(event: Event): Promise<void> {
  // 原生 select 先改变 DOM 值；确认前立即还原，模型和文件归属保持一致。
  const select = event.target as HTMLSelectElement
  const nextId = select.value
  select.value = selectedWorkspaceId.value
  if (nextId === selectedWorkspaceId.value) return
  const applyChange = async () => {
    closeActiveFile(true)
    selectedWorkspaceId.value = nextId
    rawTree.value = []
    expandedKeys.value.clear()
    await loadTree()
  }
  if (isDirty.value) {
    dialog.warning({
      title: '未保存修改',
      content: '当前文件尚未保存，切换工作区将放弃修改，是否继续？',
      positiveText: '放弃修改并切换',
      negativeText: '留在当前',
      onPositiveClick: applyChange,
    })
    return
  }
  await applyChange()
}

// 加载文件树
async function loadTree(): Promise<void> {
  if (!selectedWorkspaceId.value) return
  const workspaceId = selectedWorkspaceId.value
  if (loadedTreeWorkspaceId !== workspaceId) {
    rawTree.value = []
    expandedKeys.value.clear()
    loadedTreeWorkspaceId = workspaceId
  }
  const requestId = ++treeRequestId
  treeLoading.value = true
  try {
    const res = await api.workspaces.getTree(workspaceId)
    if (requestId !== treeRequestId || workspaceId !== selectedWorkspaceId.value) return
    rawTree.value = res.tree || []
    // 默认展开一级目录
    for (const node of rawTree.value) {
      if (node.kind === 'dir') {
        expandedKeys.value.add(node.path)
      }
    }
  } catch (e) {
    if (requestId === treeRequestId && workspaceId === selectedWorkspaceId.value) {
      message.error(e instanceof Error ? e.message : '获取文件目录树失败')
    }
  } finally {
    if (requestId === treeRequestId) treeLoading.value = false
  }
}

function toggleExpand(path: string): void {
  if (expandedKeys.value.has(path)) {
    expandedKeys.value.delete(path)
  } else {
    expandedKeys.value.add(path)
  }
}

function toggleExpandAll(): void {
  if (allExpanded.value) {
    expandedKeys.value.clear()
    allExpanded.value = false
  } else {
    function addAll(nodes: UserWorkspaceTreeNode[]): void {
      for (const n of nodes) {
        if (n.kind === 'dir') {
          expandedKeys.value.add(n.path)
          if (n.children) addAll(n.children)
        }
      }
    }
    addAll(rawTree.value)
    allExpanded.value = true
  }
}

// 点击文件/目录
async function handleNodeClick(node: UserWorkspaceTreeNode): Promise<void> {
  if (node.kind === 'dir') {
    toggleExpand(node.path)
    return
  }

  if (activeFile.value?.path === node.path) return

  if (isDirty.value) {
    dialog.warning({
      title: '未保存修改',
      content: '当前文件尚未保存，切换文件将放弃修改，是否继续？',
      positiveText: '放弃并打开新文件',
      negativeText: '取消',
      onPositiveClick: async () => {
        await openFile(node.path)
      },
    })
    return
  }

  await openFile(node.path)
}

// 打开文件
async function openFile(relPath: string): Promise<void> {
  if (!selectedWorkspaceId.value) return
  const workspaceId = selectedWorkspaceId.value
  const requestId = ++fileRequestId
  const isCurrent = () => requestId === fileRequestId && workspaceId === selectedWorkspaceId.value
  contentLoading.value = true
  // 清理之前的图片与视频 blob 资源
  if (imageBlobUrl.value) {
    URL.revokeObjectURL(imageBlobUrl.value)
    imageBlobUrl.value = null
  }
  if (videoBlobUrl.value) {
    URL.revokeObjectURL(videoBlobUrl.value)
    videoBlobUrl.value = null
  }
  videoStreamUrl.value = null

  try {
    const data = await api.workspaces.getFileContent(workspaceId, relPath)
    if (!isCurrent()) return
    activeFile.value = data
    editorContent.value = data.content || ''
    initialContent.value = data.content || ''

    const ext = data.name.toLowerCase().split('.').pop() || ''
    // 如果是图片，加载二进制 blob
    if (['png', 'jpg', 'jpeg', 'svg', 'gif', 'webp', 'ico'].includes(ext)) {
      try {
        const blob = await api.workspaces.getRawBlob(workspaceId, relPath)
        if (!isCurrent()) return
        imageBlobUrl.value = URL.createObjectURL(blob)
      } catch {
        if (isCurrent()) message.warning('图片流加载失败')
      }
    } else if (['mp4', 'webm', 'ogg', 'mov', 'm4v', 'mkv', 'avi', 'flv', 'wmv'].includes(ext)) {
      // 视频文件：直接使用后端流 URL，利用 HTTP 206 Range 支持分段秒开
      videoStreamUrl.value = api.workspaces.getRawFileUrl(workspaceId, relPath, false)
      // 如果视频小于 50MB，后台预取 Blob 作为兼容容错备用
      if (data.size && data.size <= 50 * 1024 * 1024) {
        api.workspaces.getRawBlob(workspaceId, relPath).then((blob) => {
          if (!isCurrent()) return
          videoBlobUrl.value = URL.createObjectURL(blob)
        }).catch(() => {
          // 忽略预取失败
        })
      }
    }
  } catch (e) {
    if (isCurrent()) message.error(e instanceof Error ? e.message : '打开文件失败')
  } finally {
    if (isCurrent()) contentLoading.value = false
  }
}

// 保存当前文件
async function saveCurrentFile(): Promise<void> {
  if (!selectedWorkspaceId.value || !activeFile.value) return
  if (!isDirty.value || saving.value) return
  const workspaceId = selectedWorkspaceId.value
  const file = activeFile.value
  const content = editorContent.value
  saving.value = true
  try {
    await api.workspaces.saveFileContent(workspaceId, file.path, content)
    // 只确认实际提交的快照，保存期间继续输入的内容仍保持未保存状态。
    if (workspaceId === selectedWorkspaceId.value && activeFile.value === file) {
      initialContent.value = content
      file.size = new Blob([content]).size
    }
    message.success('已保存')
  } catch (e) {
    message.error(e instanceof Error ? e.message : '保存失败')
  } finally {
    saving.value = false
  }
}

// 关闭当前文件
function closeActiveFile(force = false): void {
  if (!force && isDirty.value) {
    dialog.warning({
      title: '未保存修改',
      content: '当前文件存在未保存的修改，关闭将丢失内容，是否继续？',
      positiveText: '放弃修改并关闭',
      negativeText: '取消',
      onPositiveClick: () => {
        closeActiveFile(true)
      },
    })
    return
  }
  ++fileRequestId
  contentLoading.value = false
  if (imageBlobUrl.value) {
    URL.revokeObjectURL(imageBlobUrl.value)
    imageBlobUrl.value = null
  }
  if (videoBlobUrl.value) {
    URL.revokeObjectURL(videoBlobUrl.value)
    videoBlobUrl.value = null
  }
  videoStreamUrl.value = null
  activeFile.value = null
  editorContent.value = ''
  initialContent.value = ''
}

// 下载当前文件
async function downloadActiveFile(): Promise<void> {
  if (!selectedWorkspaceId.value || !activeFile.value) return
  if (isRemoteWorkspace.value) {
    message.warning('远程工作区仅支持浏览，暂不支持下载原文件')
    return
  }
  // 交给浏览器流式下载，避免大视频在前端重复占用整个文件大小的内存。
  const link = document.createElement('a')
  link.href = api.workspaces.getRawFileUrl(selectedWorkspaceId.value, activeFile.value.path, true)
  link.download = activeFile.value.name
  link.click()
}

// 快捷键监听
function handleGlobalKeydown(e: KeyboardEvent): void {
  if ((e.ctrlKey || e.metaKey) && (e.key === 's' || e.key === 'S')) {
    e.preventDefault()
    if (activeFile.value && !activeFile.value.is_binary && !isImage.value && !isVideo.value) {
      void saveCurrentFile()
    }
  }
}

/** 聚焦即全选：预填名（如 report.md）时直接键入是替换而不是拼接。 */
function selectAllText(e: FocusEvent): void {
  const el = e.target as HTMLInputElement | null
  el?.select()
}

// 弹窗内的输入框引用：动态插入的 autofocus 属性在 Chrome 不会生效，需显式聚焦。
const createItemInputRef = ref<HTMLInputElement | null>(null)
const renamePathInputRef = ref<HTMLInputElement | null>(null)
const renameWsInputRef = ref<HTMLInputElement | null>(null)

/** 打开弹窗后把焦点放到输入框并全选预填名。 */
function focusAndSelect(target: 'createItem' | 'renamePath' | 'renameWs'): void {
  void nextTick(() => {
    const el = target === 'createItem'
      ? createItemInputRef.value
      : target === 'renamePath'
        ? renamePathInputRef.value
        : renameWsInputRef.value
    el?.focus()
    el?.select()
  })
}

/**
 * 当前打开的自研弹窗关闭函数（后开的优先）。
 * 自研 modal-backdrop 不走 Naive UI，需要显式支持 Esc 关闭。
 */
const openModalCloser = computed<(() => void) | null>(() => {
  if (showExecModal.value) return closeExecModal
  if (showBrowseModal.value) return () => { showBrowseModal.value = false }
  if (showSshPwdModal.value) return () => { showSshPwdModal.value = false }
  if (showRenamePathModal.value) return () => { showRenamePathModal.value = false }
  if (showCreateItemModal.value) return () => { showCreateItemModal.value = false }
  if (showRenameWsModal.value) return () => { showRenameWsModal.value = false }
  if (showCreateWsModal.value) return () => { showCreateWsModal.value = false }
  return null
})

/** Esc 关闭当前弹窗：与平台其它弹窗保持一致的退出方式。 */
function handleModalEscape(e: KeyboardEvent): void {
  if (e.key !== 'Escape') return
  const closer = openModalCloser.value
  if (!closer) return
  e.preventDefault()
  e.stopPropagation()
  closer()
}

// 文件上传
function triggerUpload(): void {
  if (fileUploadInputRef.value) {
    fileUploadInputRef.value.value = ''
    fileUploadInputRef.value.click()
  }
}

async function handleFileInputChange(e: Event): Promise<void> {
  const input = e.target as HTMLInputElement
  if (!input.files || input.files.length === 0 || !selectedWorkspaceId.value) return
  await uploadFilesList(Array.from(input.files))
}

async function handleDropUpload(e: DragEvent): Promise<void> {
  isDraggingOver.value = false
  if (!selectedWorkspaceId.value || !e.dataTransfer?.files?.length) return
  if (isRemoteWorkspace.value) {
    message.warning('远程工作区仅支持浏览，不能上传文件')
    return
  }
  await uploadFilesList(Array.from(e.dataTransfer.files))
}

async function uploadFilesList(files: File[]): Promise<void> {
  if (!selectedWorkspaceId.value || files.length === 0 || uploading.value || currentWorkspace.value?.deleted) return
  const workspaceId = selectedWorkspaceId.value
  uploading.value = true
  let successCount = 0
  try {
    for (const file of files) {
      try {
        await api.workspaces.uploadFile(workspaceId, '', file)
        successCount++
      } catch (err: unknown) {
        message.error(`文件 ${file.name} 上传失败: ${getErrorMessage(err, '未知错误')}`)
      }
    }
    if (successCount > 0) {
      message.success(`成功上传 ${successCount} 个文件`)
      if (selectedWorkspaceId.value !== workspaceId) return
      await loadWorkspaces(workspaceId)
      if (selectedWorkspaceId.value === workspaceId && files.length === 1 && successCount === 1 && !isDirty.value) {
        await openFile(files[0].name)
      }
    }
  } finally {
    uploading.value = false
  }
}

// 新建文件/文件夹
function promptCreate(type: 'file' | 'dir'): void {
  createItemType.value = type
  createItemParentPath.value = ''
  createItemName.value = ''
  showCreateItemModal.value = true
  focusAndSelect('createItem')
}

async function submitCreateItem(): Promise<void> {
  const name = createItemName.value.trim()
  if (!name || !selectedWorkspaceId.value) return
  busy.value = true
  try {
    if (createItemType.value === 'file') {
      const res = await api.workspaces.createFile(selectedWorkspaceId.value, createItemParentPath.value, name, '')
      message.success(`文件 ${res.name} 已创建`)
      showCreateItemModal.value = false
      await loadTree()
      // 新文件已在树中可见，存在草稿时留在原文件，交由显式切换确认。
      if (!isDirty.value) await openFile(res.path)
    } else {
      await api.workspaces.createFolder(selectedWorkspaceId.value, createItemParentPath.value, name)
      message.success('文件夹已创建')
      showCreateItemModal.value = false
      await loadTree()
    }
  } catch (e) {
    message.error(e instanceof Error ? e.message : '创建失败')
  } finally {
    busy.value = false
  }
}

function quickCreateCode(): void {
  createItemType.value = 'file'
  createItemParentPath.value = ''
  createItemName.value = 'script.py'
  showCreateItemModal.value = true
  focusAndSelect('createItem')
}

function quickCreateMarkdown(): void {
  createItemType.value = 'file'
  createItemParentPath.value = ''
  createItemName.value = 'report.md'
  showCreateItemModal.value = true
  focusAndSelect('createItem')
}

// 重命名文件/目录
function openRenamePathModal(node: UserWorkspaceTreeNode): void {
  renamingTargetNode.value = node
  renamePathValue.value = node.name
  showRenamePathModal.value = true
  focusAndSelect('renamePath')
}

async function submitRenamePath(): Promise<void> {
  const newName = renamePathValue.value.trim()
  if (!newName || !renamingTargetNode.value || !selectedWorkspaceId.value) return
  busy.value = true
  try {
    const res = await api.workspaces.renamePath(selectedWorkspaceId.value, renamingTargetNode.value.path, newName)
    message.success('已重命名')
    showRenamePathModal.value = false
    // 若当前正在查看该文件，更新路径
    if (activeFile.value?.path === renamingTargetNode.value.path) {
      activeFile.value.path = res.new_path
      activeFile.value.name = res.name
    }
    await loadTree()
  } catch (e) {
    message.error(e instanceof Error ? e.message : '重命名失败')
  } finally {
    busy.value = false
  }
}

// 删除文件/目录
function confirmDeletePath(node: UserWorkspaceTreeNode): void {
  const isDir = node.kind === 'dir'
  dialog.warning({
    title: `确认删除「${node.name}」？`,
    content: isDir
      ? '此操作将递归删除该文件夹下所有文件，数据不可恢复！'
      : '删除后文件将无法恢复，是否确定删除？',
    positiveText: '确定删除',
    negativeText: '取消',
    onPositiveClick: async () => {
      try {
        await api.workspaces.deletePath(selectedWorkspaceId.value, node.path)
        message.success('已删除')
        if (activeFile.value?.path === node.path) {
          closeActiveFile(true)
        }
        await loadTree()
      } catch (e) {
        message.error(e instanceof Error ? e.message : '删除失败')
      }
    },
  })
}

// 工作区管理
function openCreateModal(): void {
  newWsName.value = ''
  newWsKind.value = 'local'
  newWsAuth.value = 'key_file'
  newWsHost.value = ''
  newWsPort.value = 22
  newWsUser.value = ''
  newWsKeyName.value = ''
  newWsRoot.value = '/srv/workspace'
  browsePassword.value = ''
  showCreateWsModal.value = true
}

async function browseTo(path: string): Promise<void> {
  const host = newWsHost.value.trim()
  const sshUser = newWsUser.value.trim()
  if (!host || !sshUser) {
    message.warning('请先填写主机与登录用户')
    return
  }
  if (newWsAuth.value === 'key_file' && !newWsKeyName.value.trim()) {
    message.warning('私钥认证需要填写私钥文件名')
    return
  }
  if (newWsAuth.value === 'password' && !browsePassword.value) {
    message.warning('请先填写 SSH 密码（仅用于浏览目录，不会保存）')
    return
  }
  browseLoading.value = true
  browseError.value = ''
  try {
    const data = await api.workspaces.browseSshDirs({
      host,
      user: sshUser,
      port: newWsPort.value || 22,
      auth_type: newWsAuth.value,
      key_name: newWsAuth.value === 'key_file' ? newWsKeyName.value.trim() : undefined,
      path,
      password: newWsAuth.value === 'password' ? browsePassword.value : undefined,
    })
    browsePath.value = data.path
    browseParent.value = data.parent
    browseEntries.value = data.entries
    showBrowseModal.value = true
  } catch (err) {
    browseError.value = err instanceof Error ? err.message : '无法浏览该主机目录'
    browseEntries.value = []
    showBrowseModal.value = true
  } finally {
    browseLoading.value = false
  }
}

function chooseBrowseDir(): void {
  newWsRoot.value = browsePath.value
  showBrowseModal.value = false
  message.success(`已选择远程目录：${browsePath.value}`)
}

async function submitCreateWorkspace(): Promise<void> {
  const name = newWsName.value.trim()
  if (!name) return
  // maxlength 只管键盘输入，粘贴/脚本赋值仍可能超长，提交前再兜一次。
  if (name.length > WORKSPACE_NAME_MAX) {
    message.warning(`工作区名称最多 ${WORKSPACE_NAME_MAX} 个字符`)
    return
  }
  const options =
    newWsKind.value === 'ssh'
      ? {
          kind: 'ssh' as const,
          auth_type: newWsAuth.value,
          ssh_host: newWsHost.value.trim(),
          ssh_port: newWsPort.value || 22,
          ssh_user: newWsUser.value.trim(),
          ssh_key_name: newWsAuth.value === 'key_file' ? newWsKeyName.value.trim() : '',
          remote_root: newWsRoot.value.trim() || '/',
        }
      : { kind: 'local' as const }
  if (options.kind === 'ssh' && (!options.ssh_host || !options.ssh_user)) {
    message.warning('远程工作区需要填写主机与登录用户')
    return
  }
  if (options.kind === 'ssh' && options.auth_type === 'key_file' && !options.ssh_key_name) {
    message.warning('私钥认证需要填写私钥文件名')
    return
  }
  busy.value = true
  try {
    const created = await api.workspaces.create(name, options)
    message.success('工作区已创建')
    showCreateWsModal.value = false
    newWsKind.value = 'local'
    newWsHost.value = ''
    newWsPort.value = 22
    newWsUser.value = ''
    newWsKeyName.value = ''
    newWsRoot.value = '/srv/workspace'
    browsePassword.value = ''
    await loadWorkspaces(created.id)
  } catch (e) {
    message.error(e instanceof Error ? e.message : '创建工作区失败')
  } finally {
    busy.value = false
  }
}

function openRenameModal(ws: UserWorkspace): void {
  wsToRename.value = ws
  renameWsValue.value = ws.name
  showRenameWsModal.value = true
  focusAndSelect('renameWs')
}

async function submitRenameWorkspace(): Promise<void> {
  const name = renameWsValue.value.trim()
  if (!name || !wsToRename.value) return
  if (name.length > WORKSPACE_NAME_MAX) {
    message.warning(`工作区名称最多 ${WORKSPACE_NAME_MAX} 个字符`)
    return
  }
  busy.value = true
  try {
    await api.workspaces.rename(wsToRename.value.id, name)
    message.success('工作区名称已修改')
    showRenameWsModal.value = false
    await loadWorkspaces(wsToRename.value.id)
  } catch (e) {
    message.error(e instanceof Error ? e.message : '修改失败')
  } finally {
    busy.value = false
  }
}

function confirmDelete(ws: UserWorkspace): void {
  dialog.warning({
    title: `注销工作区「${ws.name}」？`,
    content: '注销后工作区文件安全保留在存储卷中，绑定会话将停止访问该数据域。',
    positiveText: '注销',
    negativeText: '取消',
    onPositiveClick: async () => {
      try {
        await api.workspaces.remove(ws.id, false)
        message.success('工作区已注销')
        await loadWorkspaces()
      } catch (e) {
        message.error(e instanceof Error ? e.message : '注销失败')
      }
    },
  })
}

function confirmPurge(ws: UserWorkspace): void {
  dialog.warning({
    title: `清空并删除「${ws.name}」？`,
    content: '将解除全部会话绑定并永久物理删除文件目录，数据不可恢复！',
    positiveText: '永久删除',
    negativeText: '取消',
    onPositiveClick: async () => {
      try {
        await api.workspaces.remove(ws.id, true)
        message.success('已清空并物理删除')
        await loadWorkspaces()
      } catch (e) {
        message.error(e instanceof Error ? e.message : '删除失败')
      }
    },
  })
}

function toggleDeleted(): void {
  showDeleted.value = !showDeleted.value
  void loadWorkspaces()
}

async function refreshAll(): Promise<void> {
  await loadWorkspaces(selectedWorkspaceId.value)
  // 刷新目录和容量不应重新读取并覆盖编辑器的未保存快照。
  if (activeFile.value && !isDirty.value) {
    await openFile(activeFile.value.path)
  }
}

/** 浏览器刷新/关闭时提示未保存修改，避免整页刷新静默丢失文件编辑。 */
function onBeforeUnload(event: BeforeUnloadEvent) {
  if (isLoggingOut()) return
  if (!isDirty.value) return
  event.preventDefault()
  event.returnValue = ''
}

/** 路由离开前确认；可保存时提供保存并离开，只读/已删除文件提供明确放弃。 */
onBeforeRouteLeave(async () => {
  // 退出登录流程直接放行，避免已注销用户被未保存确认留在工作区页面。
  if (isLoggingOut()) return true
  if (!isDirty.value) return true
  if (saving.value) {
    message.warning('正在保存，请稍候再离开')
    return false
  }
  const canSave = !!activeFile.value && canWriteFiles.value
  return await new Promise<boolean>((resolve) => {
    dialog.warning({
      title: '存在未保存的文件修改',
      content: canSave
        ? '离开本页会丢失尚未保存的编辑；可先保存，或留在本页继续处理。'
        : '当前文件无法保存，离开本页会丢失尚未保存的编辑。',
      positiveText: canSave ? '保存并离开' : '放弃修改并离开',
      negativeText: '留在本页',
      onPositiveClick: async () => {
        if (canSave) {
          await saveCurrentFile()
          if (isDirty.value) return false
        }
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
  void loadWorkspaces()
  // 捕获阶段监听，避免弹窗内输入框先消费 Esc。
  window.addEventListener('keydown', handleModalEscape, true)
  window.addEventListener('beforeunload', onBeforeUnload)
})

onBeforeUnmount(() => {
  ++treeRequestId
  window.removeEventListener('keydown', handleModalEscape, true)
  window.removeEventListener('beforeunload', onBeforeUnload)
  closeActiveFile(true)
})
</script>

<style scoped>
/* 文件目录与编辑区共用工作台可用高度。 */
.user-workspaces-page {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-height: 0;
  gap: 0;
  background: var(--bg-canvas);
  box-sizing: border-box;
}

/* 工作区操作按钮 */
.btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  border-radius: var(--radius-md);
  font-size: var(--font-size-md);
  font-weight: 500;
  cursor: pointer;
  transition: background-color var(--t-fast) var(--ease-out), border-color var(--t-fast) var(--ease-out), color var(--t-fast) var(--ease-out);
  border: 1px solid var(--border-subtle);
  background: var(--glass-bg);
  color: var(--text-primary);
  padding: 5px 14px;
  white-space: nowrap;
}
.btn:hover:not(:disabled) {
  background: var(--bg-hover);
  border-color: var(--border-strong);
  color: var(--text-primary);
}
.btn:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}
.btn-primary {
  background: var(--btn-primary-bg);
  color: var(--btn-primary-fg);
  border-color: var(--btn-primary-bg);
}
.btn-primary:hover:not(:disabled) {
  background: var(--btn-primary-hover);
  border-color: var(--btn-primary-hover);
  color: var(--btn-primary-fg);
}
.btn-danger-soft {
  background: var(--t-danger);
  color: var(--c-danger);
  border-color: color-mix(in srgb, var(--c-danger) 28%, transparent);
}
.btn-danger-soft:hover:not(:disabled) {
  background: color-mix(in srgb, var(--c-danger) 16%, transparent);
  border-color: var(--c-danger);
}
.btn-icon {
  font-weight: 700;
  margin-right: 2px;
}

/* 顶部状态与控制栏（无缝液态顶栏） */
.workspace-header-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 10px 18px;
  background: var(--bg-main);
  border: 0;
  border-bottom: 1px solid var(--border-subtle);
  border-radius: 0;
  gap: 14px;
  flex-wrap: wrap;
}
.header-left {
  display: flex;
  min-width: 0;
  max-width: 100%;
  align-items: center;
  gap: 18px;
  flex-wrap: wrap;
}
.workspace-selector-group {
  min-width: 0;
  max-width: 100%;
  display: flex;
  align-items: center;
  gap: 8px;
}
.selector-label, .status-pill { white-space: nowrap; }
.selector-label {
  font-size: var(--font-size-md);
  font-weight: 500;
  color: var(--text-secondary);
}
.workspace-select {
  min-width: 0;
  max-width: min(44vw, 320px);
  text-overflow: ellipsis;
  padding: 5px 12px;
  border-radius: 10px;
  background: var(--bg-surface);
  border: 1px solid var(--border-subtle);
  color: var(--text-primary);
  font-size: var(--font-size-base);
  font-weight: 500;
  outline: none;
  cursor: pointer;
  transition: border-color var(--t-fast) var(--ease-out), box-shadow var(--t-fast) var(--ease-out);
}
.workspace-select:focus {
  border-color: var(--accent-ai);
  box-shadow: var(--focus-ring);
}
.status-pill {
  padding: 2px 9px;
  border-radius: var(--radius-pill);
  font-size: var(--font-size-xs);
  font-weight: 600;
}
.pill-active {
  background: var(--t-cases);
  color: var(--c-cases);
  border: 1px solid var(--primary-border);
}
.pill-deleted {
  background: var(--t-profiles);
  color: var(--c-profiles);
  border: 1px solid color-mix(in srgb, var(--c-profiles) 28%, transparent);
}
.storage-meter {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 200px;
  max-width: 100%;
}
.meter-info {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: var(--font-size-sm);
}
.meter-title {
  color: var(--text-tertiary);
}
.meter-value {
  overflow-wrap: anywhere;
  color: var(--text-primary);
  font-weight: 600;
}
.meter-count {
  color: var(--text-tertiary);
  font-size: var(--font-size-xs);
}
.meter-track {
  width: 100%;
  height: 5px;
  background: var(--border-subtle);
  border-radius: var(--radius-pill);
  overflow: hidden;
}
.meter-fill {
  height: 100%;
  background: var(--accent-ai);
  border-radius: var(--radius-pill);
  transition: width 0.3s ease;
}
.meter-warning {
  background: var(--c-warning);
}
.meter-danger {
  background: var(--c-danger);
}
.header-right {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

/* IDE 主工作台（边缘贴合无多余套壳） */
.workspace-studio-container {
  display: flex;
  flex: 1;
  gap: 0;
  min-height: 0;
  overflow: hidden;
}

/* 左侧文件管理器 */
.explorer-panel {
  width: 300px;
  min-width: 280px;
  flex: 0 0 auto;
  display: flex;
  flex-direction: column;
  background: var(--bg-canvas);
  border: 0;
  border-right: 1px solid var(--border-subtle);
  border-radius: 0;
  overflow: hidden;
}
.explorer-header {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 10px 12px;
  background: transparent;
  border-bottom: 1px solid var(--border-subtle);
  user-select: none;
}
.explorer-title {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
  font-size: var(--font-size-md);
  font-weight: 600;
  color: var(--text-primary);
  white-space: nowrap;
}
.explorer-title span {
  overflow: hidden;
  text-overflow: ellipsis;
}
.explorer-title svg {
  color: var(--accent-ai);
}
.form-hint {
  font-size: var(--font-size-xs);
  color: var(--text-tertiary);
}
.readonly-pill {
  margin-left: 6px;
  font-size: var(--font-size-xs);
  padding: 1px 7px;
  border-radius: var(--radius-pill);
  border: 1px solid var(--border-subtle);
  color: var(--text-tertiary);
}
.explorer-actions {
  display: flex;
  align-items: center;
  gap: 4px;
  flex: 0 0 auto;
  flex-wrap: nowrap;
}
.icon-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  border-radius: var(--radius-pill);
  border: none;
  background: transparent;
  color: var(--text-secondary);
  cursor: pointer;
  transition: background-color var(--t-fast) var(--ease-out), color var(--t-fast) var(--ease-out);
}
.icon-btn:hover:not(:disabled) {
  background: var(--bg-hover);
  color: var(--accent-ai);
}
.icon-btn:disabled {
  opacity: 0.35;
  cursor: not-allowed;
}
.explorer-filter {
  position: relative;
  padding: 8px 12px;
  background: transparent;
  border-bottom: 1px solid var(--border-subtle);
}
.filter-input {
  width: 100%;
  padding: 6px 12px;
  border-radius: var(--radius-pill);
  background: var(--bg-surface);
  border: 1px solid var(--border-subtle);
  color: var(--text-primary);
  font-size: var(--font-size-base);
  outline: none;
  box-sizing: border-box;
  transition: border-color var(--t-fast) var(--ease-out), box-shadow var(--t-fast) var(--ease-out);
}
.filter-input:focus {
  border-color: var(--accent-ai);
  box-shadow: var(--focus-ring);
}
.filter-input::placeholder {
  color: var(--text-tertiary);
}
.clear-search {
  position: absolute;
  right: 22px;
  top: 14px;
  display: inline-flex;
  cursor: pointer;
  font-size: var(--font-size-sm);
  color: var(--text-tertiary);
}
.clear-search:hover {
  color: var(--text-primary);
}
.tree-container {
  flex: 1;
  overflow-y: auto;
  padding: 6px;
  transition: background 0.15s ease, box-shadow 0.15s ease;
}
.tree-container.is-dragging-over {
  background: var(--primary-weak);
  box-shadow: inset 0 0 0 2px var(--accent-ai);
}
.tree-loading,
.tree-empty {
  padding: 32px 16px;
  text-align: center;
  color: var(--text-tertiary);
  font-size: var(--font-size-md);
}
.tree-node-row {
  display: flex;
  align-items: center;
  height: 32px;
  border-radius: 9px;
  cursor: pointer;
  font-size: var(--font-size-md);
  color: var(--text-secondary);
  user-select: none;
  position: relative;
  transition: background var(--t-fast) var(--ease-out), color var(--t-fast) var(--ease-out);
}
.tree-node-row:hover {
  background: var(--bg-hover);
  color: var(--text-primary);
}
.tree-node-row.is-active {
  background: var(--primary-weak);
  color: var(--accent-ai);
  font-weight: 600;
}
.expand-arrow {
  width: 16px;
  height: 16px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: var(--font-size-xs);
  color: var(--text-tertiary);
  transition: transform 0.15s ease;
}
.arrow-open {
  transform: rotate(90deg);
}
.arrow-placeholder {
  width: 16px;
}
.file-icon,
.file-top-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 30px;
  padding: 1px 5px;
  margin: 0 6px 0 2px;
  border-radius: 5px;
  background: var(--bg-elevated);
  border: 1px solid var(--border-subtle);
  color: var(--text-secondary);
  font-family: var(--font-mono);
  font-size: 10px;
  font-weight: 650;
  letter-spacing: 0.03em;
  line-height: 1.4;
}
.tree-node-row.is-dir .file-icon {
  background: var(--primary-weak);
  border-color: var(--primary-border);
  color: var(--accent-ai);
}
.node-name {
  flex: 1;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  font-family: var(--font-mono);
  font-size: var(--font-size-sm);
}
.node-hover-actions {
  display: none;
  align-items: center;
  gap: 2px;
  padding-right: 8px;
}
.tree-node-row:hover .node-hover-actions {
  display: flex;
}
.node-act-btn {
  background: transparent;
  border: none;
  cursor: pointer;
  color: var(--text-secondary);
  font-size: var(--font-size-sm);
  padding: 3px 5px;
  border-radius: 6px;
  opacity: 0.8;
  transition: opacity var(--t-fast) var(--ease-out), background-color var(--t-fast) var(--ease-out), color var(--t-fast) var(--ease-out);
}
.node-act-btn:hover {
  opacity: 1;
  background: var(--bg-hover);
  color: var(--text-primary);
}
.btn-del:hover {
  background: var(--t-danger);
  color: var(--c-danger);
}

/* 右侧画布 */
.canvas-panel {
  flex: 1;
  display: flex;
  flex-direction: column;
  background: var(--bg-canvas);
  border: 0;
  border-radius: 0;
  overflow: hidden;
  min-width: 0;
}

/* 欢迎空态 */
.canvas-empty-state {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  display: flex;
  align-items: safe center;
  justify-content: center;
  padding: 24px 20px;
  background: var(--bg-main);
}
.empty-hero {
  max-width: min(100%, 560px);
  overflow-wrap: anywhere;
  text-align: center;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 16px;
}
.hero-logo {
  color: var(--accent-ai);
  background: var(--primary-weak);
  border: 1px solid var(--primary-border);
  padding: 18px;
  border-radius: 20px;
  display: inline-flex;
}
.hero-title {
  margin: 0;
  font-size: 22px;
  color: var(--text-primary);
  font-weight: 650;
}
.hero-desc {
  margin: 0;
  color: var(--text-secondary);
  font-size: var(--font-size-base);
  line-height: 1.6;
}
.hero-shortcuts {
  display: flex;
  justify-content: center;
  flex-wrap: wrap;
  gap: 12px 24px;
}
.shortcut-card { display: grid; gap: 4px; }
.shortcut-key { font-size: var(--font-size-sm); font-weight: 600; color: var(--text-primary); }
.shortcut-desc { font-size: var(--font-size-sm); color: var(--text-tertiary); }
.quick-create-strip {
  display: flex;
  justify-content: center;
  gap: 12px;
  margin-top: 8px;
  align-items: center;
  flex-wrap: wrap;
}
.quick-create-hint {
  font-size: var(--font-size-sm);
  color: var(--text-tertiary);
}

/* 激活文件视图 */
.active-file-workspace {
  flex: 1;
  display: flex;
  flex-direction: column;
  height: 100%;
  overflow: hidden;
}
.canvas-topbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 8px 16px;
  background: var(--glass-bg-strong);
  border-bottom: 1px solid var(--border-subtle);
  user-select: none;
  gap: 10px;
  flex-wrap: wrap;
}
.topbar-left {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}
.file-top-path {
  font-size: var(--font-size-md);
  color: var(--text-primary);
  font-weight: 600;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.dirty-badge {
  color: var(--c-warning);
  font-size: var(--font-size-xs);
  font-weight: 600;
  margin-left: 4px;
  white-space: nowrap;
}
.media-badge {
  font-size: var(--font-size-xs);
  font-weight: 600;
  color: var(--accent-ai);
  background: var(--primary-weak);
  border: 1px solid var(--primary-border);
  padding: 1px 8px;
  border-radius: var(--radius-pill);
  white-space: nowrap;
}
.file-size-tag {
  font-size: var(--font-size-xs);
  color: var(--text-secondary);
  padding: 1px 8px;
  background: var(--bg-elevated);
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-pill);
  white-space: nowrap;
}
.topbar-right {
  display: flex;
  align-items: center;
  gap: 10px;
}
.md-mode-switch {
  display: flex;
  background: var(--bg-elevated);
  border-radius: var(--radius-pill);
  padding: 2px;
  border: 1px solid var(--border-subtle);
}
.mode-btn {
  padding: 3px 11px;
  border: none;
  background: transparent;
  color: var(--text-secondary);
  font-size: var(--font-size-sm);
  border-radius: var(--radius-pill);
  cursor: pointer;
  transition: background-color var(--t-fast) var(--ease-out), color var(--t-fast) var(--ease-out);
}
.mode-btn:hover:not(.is-active) {
  color: var(--text-primary);
}
.mode-btn.is-active {
  background: var(--btn-primary-bg);
  color: var(--btn-primary-fg);
  font-weight: 550;
}
.close-file-btn {
  width: 28px;
  height: 28px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border: none;
  background: transparent;
  color: var(--text-tertiary);
  border-radius: var(--radius-pill);
  cursor: pointer;
  font-size: var(--font-size-md);
  transition: background-color var(--t-fast) var(--ease-out), color var(--t-fast) var(--ease-out);
}
.close-file-btn:hover {
  background: var(--t-danger);
  color: var(--c-danger);
}
.canvas-content-area {
  flex: 1;
  position: relative;
  overflow: hidden;
  display: flex;
  flex-direction: column;
  background: var(--bg-surface);
}
.content-loading-mask {
  position: absolute;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  background: color-mix(in srgb, var(--bg-canvas) 75%, transparent);
  -webkit-backdrop-filter: blur(4px);
  backdrop-filter: blur(4px);
  color: var(--text-secondary);
  font-size: var(--font-size-md);
  z-index: 10;
}

/* Markdown 分屏布局 */
.markdown-split-layout {
  display: flex;
  flex: 1;
  height: 100%;
  overflow: hidden;
}
.layout-split .md-editor-col {
  flex: 1;
  border-right: 1px solid var(--border-subtle);
  min-width: 0;
}
.layout-split .md-preview-col,
.layout-preview .md-preview-col,
.layout-edit .md-editor-col {
  flex: 1;
  min-width: 0;
}
.md-editor-col,
.md-preview-col {
  height: 100%;
  overflow: hidden;
  display: flex;
  flex-direction: column;
}
.preview-scroll-wrapper {
  flex: 1;
  overflow-y: auto;
  padding: 20px 24px;
  box-sizing: border-box;
  background: var(--bg-surface);
}

/* 二进制文件提示 */
.binary-file-card {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 14px;
  padding: 40px;
  color: var(--text-secondary);
  text-align: center;
}
.binary-file-card h3 {
  color: var(--text-primary);
  margin: 0;
}
.binary-icon {
  display: grid;
  place-items: center;
  width: 64px;
  height: 64px;
  border-radius: 18px;
  background: var(--t-workspaces);
  color: var(--c-workspaces);
}
.binary-tip {
  color: var(--text-secondary);
  font-size: var(--font-size-base);
  max-width: 400px;
  margin: 0;
}
.binary-meta {
  display: flex;
  gap: 16px;
  font-size: var(--font-size-sm);
  color: var(--text-tertiary);
}

/* 模态弹窗（G1 液态毛玻璃卡片） */
.modal-backdrop {
  position: fixed;
  inset: 0;
  background: rgba(19, 18, 16, 0.45);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 999;
  -webkit-backdrop-filter: blur(6px);
  backdrop-filter: blur(6px);
  padding: 24px 16px;
  overflow-y: auto;
}
.modal-card {
  width: min(440px, 100%);
  max-height: calc(100dvh - 48px);
  overflow-y: auto;
  overscroll-behavior: contain;
  background: var(--glass-bg-strong);
  -webkit-backdrop-filter: blur(22px) saturate(165%);
  backdrop-filter: blur(22px) saturate(165%);
  border: 1px solid var(--border-subtle);
  border-radius: 16px;
  padding: 24px;
  box-shadow: var(--shadow-lg);
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.modal-card > * {
  flex-shrink: 0;
}
.modal-title {
  margin: 0;
  font-size: var(--font-size-lg);
  color: var(--text-primary);
  font-weight: 650;
}
.modal-subtitle {
  margin: 0;
  font-size: var(--font-size-md);
  color: var(--text-secondary);
  line-height: 1.5;
}
.form-group {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.form-group label {
  font-size: var(--font-size-sm);
  font-weight: 500;
  color: var(--text-secondary);
}
.browse-list {
  max-height: 320px;
  overflow: auto;
  border: 1px solid var(--border-subtle);
  border-radius: 12px;
  margin: 6px 0 10px;
}
.browse-row {
  display: block;
  width: 100%;
  text-align: left;
  padding: 9px 12px;
  background: none;
  border: 0;
  border-bottom: 1px solid var(--border-subtle);
  cursor: pointer;
  font-size: var(--font-size-md);
  color: var(--text-primary);
}
.browse-row:hover {
  background: var(--bg-hover);
}
.exec-hint {
  font-size: var(--font-size-sm);
  color: var(--text-tertiary);
  line-height: 1.6;
  margin: 6px 0 10px;
}
.exec-preview p {
  margin: 4px 0;
  font-size: var(--font-size-md);
}
.exec-code {
  max-height: 260px;
  overflow: auto;
  background: var(--bg-elevated);
  border: 1px solid var(--border-subtle);
  border-radius: 10px;
  padding: 10px;
  font-size: var(--font-size-sm);
  line-height: 1.6;
  white-space: pre-wrap;
  word-break: break-all;
}
.modal-input {
  width: 100%;
  padding: 8px 12px;
  border-radius: 12px;
  background: var(--bg-surface);
  border: 1px solid var(--border-subtle);
  color: var(--text-primary);
  font-size: var(--font-size-base);
  outline: none;
  box-sizing: border-box;
  transition: border-color var(--t-fast) var(--ease-out), box-shadow var(--t-fast) var(--ease-out);
}
.modal-input:focus {
  border-color: var(--accent-ai);
  box-shadow: var(--focus-ring);
}

/* 响应式窄屏适配（补齐缺失的断点，防止文件树挤垮编辑器） */
@media (max-width: 960px) {
  .workspace-studio-container {
    flex-direction: column;
    overflow: auto;
  }
  .explorer-panel {
    width: 100%;
    min-width: 0;
    max-height: 260px;
    border-right: 0;
    border-bottom: 1px solid var(--border-subtle);
  }
  .canvas-panel {
    min-height: 460px;
  }
  .hero-shortcuts { gap: 6px; flex-direction: column; }
  .shortcut-card { display: flex; align-items: baseline; gap: 10px; }
}
@media (max-width: 768px) {
  .workspace-header-bar {
    gap: 8px;
    max-height: 45dvh;
    overflow-y: auto;
    flex: none;
    padding: 10px 12px;
  }
  .header-left { gap: 6px; }
  .meter-info { flex-wrap: wrap; }
  .storage-meter {
    min-width: 0;
    width: 100%;
  }
  .markdown-split-layout.layout-split {
    flex-direction: column;
  }
  .layout-split .md-editor-col {
    border-right: 0;
    border-bottom: 1px solid var(--border-subtle);
  }
}

.modal-actions {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
  margin-top: 8px;
}
</style>
