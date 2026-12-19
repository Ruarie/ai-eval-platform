<template>
  <div ref="pageRef" class="kb-workbench">
    <header class="kb-head">
      <div><div class="kb-eyebrow">团队知识资产</div><h1 v-if="!inAppShell">知识库</h1><p>整理需求与业务资料，核对文档状态、检索来源和参考依据。</p></div>
      <div class="kb-actions"><n-button :loading="catalogLoading" :disabled="catalogLoading || mutationBusy" @click="loadKnowledgeBases">刷新知识库</n-button>
        <n-button v-if="canWriteKb" type="primary" :disabled="mutationBusy || !authorized" @click="showCreateKbModal = true">+ 新建知识库</n-button></div>
    </header>
    <p v-if="!authorized" class="kb-notice tone-error" role="alert">{{ accessError || '请使用有效账号查看知识库。' }}</p>
    <template v-else>
      <!-- 目录读取失败与真实空库分开，不用示例资产或空列表掩盖故障。 -->
      <div v-if="catalogError" class="kb-notice tone-error" role="alert"><span>{{ catalogError }}{{ catalogData ? '；暂保留上次目录。' : '' }}</span><n-button :disabled="catalogLoading" @click="loadKnowledgeBases">重试知识库目录</n-button></div>
      <p v-if="catalogLoading" class="kb-notice" role="status">正在读取知识库目录…</p>
      <section v-if="kbs.length" class="kb-bar" aria-label="知识库选择">
        <div class="kb-field kb-picker"><label id="kb-picker-label">当前知识库</label>
          <n-select :value="activeKbId || null" :options="kbOptions" filterable :disabled="mutationBusy"
            :input-props="{ 'aria-label': '当前知识库' }" aria-labelledby="kb-picker-label" @update:value="requestKb" /></div>
        <div v-if="currentKb" class="kb-current-meta"><span class="kb-badge">{{ currentKb.kind === 'lightrag' ? 'LightRAG · 原生检索' : '外部 Chat 服务' }}</span>
          <span v-if="currentKb.is_core" class="kb-badge tone-success">★ 核心知识库</span>
          <n-button v-else-if="canWriteKb" :disabled="mutationBusy" :loading="markingCore" @click="markAsCore">★ 标为核心库</n-button></div>
        <div v-if="currentKb?.kind === 'lightrag'" class="kb-actions">
          <n-button :disabled="mutationBusy" @click="showGraphDrawer = true">知识图谱</n-button>
          <n-button v-if="canWriteKb" type="primary" :disabled="mutationBusy" @click="showUploadDocModal = true">↑ 上传文档</n-button>
        </div>
      </section>
      <p v-if="linkError" class="kb-notice" role="status">{{ linkError }}</p>
      <template v-if="currentKb">
        <details class="kb-info"><summary>知识库信息 · {{ currentKb.name }}</summary>
          <dl><div><dt>知识库 ID</dt><dd><code>{{ currentKb.id }}</code></dd></div><div><dt>创建人</dt><dd>{{ currentKb.owner || '未记录' }}</dd></div><div><dt>创建时间</dt><dd>{{ kbTime(currentKb.created_at) }}</dd></div>
            <div v-if="currentKb.kind === 'external_chat'"><dt>绑定模型档</dt><dd><code>{{ currentKb.profile_id || '未绑定' }}</code> · 仅调用绑定的 OpenAI Chat 服务，不借用其他个人模型。</dd></div></dl>
        </details>
        <!-- 文档目录与工作内容分开：窄屏堆叠，正文不因三栏拥挤而缩小。 -->
        <div class="kb-layout" :class="{ 'kb-external': currentKb.kind === 'external_chat' }">
          <aside v-if="currentKb.kind === 'lightrag'" class="kb-documents" aria-labelledby="kb-docs-title" :aria-busy="docsLoading">
            <div class="kb-section-head"><h2 id="kb-docs-title">知识文档</h2><n-button text :disabled="docsLoading || mutationBusy" @click="loadDocs">刷新文档</n-button></div>
            <div class="kb-doc-stats" aria-label="当前目录状态统计">
              <span>全部 <b>{{ docsData ? docs.length : '—' }}</b></span><span class="tone-success">已索引 <b>{{ docsData ? statusCount('indexed') : '—' }}</b></span>
              <span class="tone-pending">索引中 <b>{{ docsData ? statusCount('indexing') : '—' }}</b></span><span class="tone-error">失败 <b>{{ docsData ? statusCount('failed') : '—' }}</b></span>
            </div>
            <div class="kb-doc-filters"><label class="kb-field"><span>查找文档</span><n-input v-model:value="docKeyword" clearable :input-props="{ 'aria-label': '查找文档' }" placeholder="文件名或文档 ID" /></label>
              <label class="kb-field"><span>索引状态</span><select v-model="docStatus" aria-label="索引状态"><option value="">全部状态</option><option v-for="status in docStatuses" :key="status" :value="status">{{ kbDocStatus(status).label }}</option></select></label></div>
            <p v-if="docsLoading" class="kb-notice" role="status">正在读取文档状态…{{ docsData ? '下方保留上次成功目录。' : '' }}</p>
            <div v-if="docsError" class="kb-notice tone-error" role="alert"><span>{{ docsError }}{{ docsData ? '；下方是旧状态，尚未刷新。' : '' }}</span><n-button :disabled="docsLoading" @click="loadDocs">重试文档读取</n-button></div>
            <div v-if="pageDocs.length" ref="docListRef" class="kb-doc-list" tabindex="0" role="region" aria-label="知识文档列表，可上下滚动">
              <article v-for="doc in pageDocs" :key="doc.doc_id" class="doc-item" :class="{ on: activeDocId === doc.doc_id }" :data-doc="doc.doc_id">
                <button class="kb-doc-select" type="button" :aria-pressed="activeDocId === doc.doc_id" :title="doc.filename + ' · ' + doc.doc_id" @click="activeDocId = doc.doc_id">
                  <span class="d-name">{{ doc.filename }}</span><span class="doc-meta"><span>{{ doc.size }}</span><span class="kb-badge" :class="'tone-' + kbDocStatus(doc.status).tone">{{ kbDocStatus(doc.status).label }}</span></span>
                </button>
                <button v-if="canWriteKb" class="kb-doc-delete" type="button" :disabled="mutationBusy" :aria-label="'删除文档 ' + doc.filename" @click="handleDeleteDoc(doc)">删除</button>
              </article>
            </div>
            <div v-else-if="docsData && !docsLoading && !docsError" class="kb-empty"><h3>{{ docs.length ? '没有匹配的文档' : '当前库暂无文档' }}</h3>
              <p>{{ docs.length ? '调整文件名或索引状态筛选。' : '上传后由 LightRAG 处理索引；上传受理不等于索引完成。' }}</p>
              <n-button v-if="docs.length" @click="clearDocFilters">清除文档筛选</n-button><n-button v-else-if="canWriteKb" :disabled="mutationBusy" @click="showUploadDocModal = true">↑ 上传文档</n-button>
            </div>
            <footer v-if="docsData" class="kb-doc-footer"><span>已读取 {{ docs.length }} 篇 · 本地筛选 {{ filteredDocs.length }} 篇</span>
              <div v-if="filteredDocs.length > KB_DOC_PAGE_SIZE" class="kb-actions"><n-button :disabled="docPage <= 1" @click="docPage--">上一页</n-button><span>{{ docPage }} / {{ docPages }}</span><n-button :disabled="docPage >= docPages" @click="docPage++">下一页</n-button></div>
              <span v-if="docsReadAt">读取于 {{ kbTime(docsReadAt) }}</span><span v-if="statusCount('indexing')">索引期间每 5 秒读取一次；不估算完成进度。</span>
            </footer>
          </aside>
          <section class="kb-content">
            <div class="kb-tabs" role="tablist" aria-label="知识库工作区">
              <button v-if="currentKb.kind === 'lightrag'" id="kb-preview-tab" type="button" role="tab" :aria-selected="tab === 'preview'" aria-controls="kb-preview-panel" @click="tab = 'preview'">文档预览</button>
              <button id="kb-query-tab" type="button" role="tab" :aria-selected="tab === 'query'" aria-controls="kb-query-panel" @click="tab = 'query'">{{ currentKb.kind === 'lightrag' ? '检索验证' : '外部试问' }}</button>
              <button id="kb-gold-tab" type="button" role="tab" :aria-selected="tab === 'gold'" aria-controls="kb-gold-panel" @click="tab = 'gold'">参考问答</button>
            </div>
            <Transition name="tab-swap" mode="out-in">
            <div v-if="tab === 'preview'" id="kb-preview-panel" key="preview" class="kb-tab-panel" role="tabpanel" aria-labelledby="kb-preview-tab">
              <template v-if="currentDoc">
                <div class="kb-section-head"><div><h2>{{ currentDoc.filename }}</h2><p>正文只读预览，不是 LightRAG 向量索引的真实切块。</p></div><span class="kb-badge" :class="'tone-' + kbDocStatus(currentDoc.status).tone">{{ kbDocStatus(currentDoc.status).label }}</span></div>
                <dl class="kb-doc-details"><div><dt>文档 ID</dt><dd><code>{{ currentDoc.doc_id }}</code></dd></div><div><dt>原件大小</dt><dd>{{ currentDoc.size }}</dd></div><div><dt>上传时间</dt><dd>{{ kbTime(currentDoc.created_at) }}</dd></div></dl>
                <p v-if="currentDoc.status === 'failed'" class="kb-notice tone-error">{{ currentDoc.failure_reason || '该文档索引失败，可能是正文解析或引擎受理失败；没有记录具体历史原因。' }} 请核对文件和服务后重新上传。</p>
                <p v-if="currentDoc.status === 'indexing'" class="kb-notice tone-pending">引擎已受理，索引尚未完成；能预览正文不代表已经可检索。</p>
                <p v-if="!filteredDocs.some(doc => doc.doc_id === activeDocId)" class="kb-notice">当前文档不在目录筛选结果中，预览仍保持原选择。</p>
                <div class="kb-preview-controls"><label class="kb-field"><span>预览片段大小（字符）</span><select v-model.number="chunkSize" aria-label="预览片段大小"><option :value="256">256</option><option :value="512">512</option><option :value="1024">1024</option></select></label>
                  <label class="kb-field"><span>相邻重叠（字符）</span><select v-model.number="overlap" aria-label="相邻重叠"><option :value="0">0</option><option :value="64">64</option><option :value="128">128</option></select></label>
                  <n-button :disabled="chunksLoading" @click="loadChunkPreview">刷新预览</n-button></div>
                <p class="kb-secondary">参数只影响本次正文预览，不重建索引；最多展示 200 段，字符数不是真实 Token 用量。</p>
                <p v-if="chunksLoading" class="kb-notice" role="status">正在读取正文预览…</p>
                <div v-if="chunksError" class="kb-notice tone-error" role="alert"><span>{{ chunksError }}</span><n-button :disabled="chunksLoading" @click="loadChunkPreview">重试正文预览</n-button></div>
                <div v-if="chunksData?.length" class="kb-chunk-flow" tabindex="0" role="region" aria-label="正文预览，可上下滚动">
                  <article v-for="(chunk, index) in chunksData" :key="chunk.chunk_id" class="chunk"><div class="kb-chunk-meta"><strong>片段 {{ index + 1 }}</strong><span>{{ chunk.tokens }} 字符（估算）</span></div><p class="ck-text">{{ chunk.text }}</p><code class="kb-preview-id">{{ chunk.chunk_id }}</code></article>
                </div>
                <p v-else-if="!chunksLoading && !chunksError" class="kb-empty">服务端未返回可读正文预览；不会用示例填充。</p>
              </template>
              <div v-else class="kb-empty"><h3>选择一份文档查看正文</h3><p>支持文本、DOCX、文字层 PDF 和 Excel；扫描件需先转换为可读文本，不执行 OCR。</p></div>
            </div>
            <div v-else-if="tab === 'query'" id="kb-query-panel" key="query" class="kb-tab-panel" role="tabpanel" aria-labelledby="kb-query-tab">
              <div class="kb-section-head"><div><h2>{{ currentKb.kind === 'lightrag' ? '检索验证' : '外部知识库试问' }}</h2><p>{{ currentKb.kind === 'lightrag' ? '核对召回的业务资料与出处，不将相似度当作答案准确率。' : '只调用绑定的 Chat 服务；平台展示其答案和上下文，不回退本地文档。' }}</p></div></div>
              <form class="kb-query-form" aria-label="知识库检索问题" @submit.prevent="handleQuery">
                <label class="kb-field"><span>问题（Ctrl + Enter 提交）</span><n-input v-model:value="queryText" type="textarea" :autosize="{ minRows: 2, maxRows: 5 }" :maxlength="20000" :input-props="{ 'aria-label': '检索问题' }" placeholder="输入你希望从当前知识库核实的业务问题" @keydown.ctrl.enter.prevent="handleQuery" /></label>
                <div class="kb-query-options"><label v-if="currentKb.kind === 'lightrag'" class="kb-field"><span>检索模式</span><select v-model="queryMode" aria-label="检索模式"><option v-for="mode in KB_QUERY_MODES" :key="mode.value" :value="mode.value">{{ mode.label }}</option></select></label>
                  <label class="kb-field"><span>Top-K</span><n-input-number v-model:value="queryK" :min="1" :max="20" :input-props="{ 'aria-label': 'Top-K' }" /></label>
                  <n-button type="primary" attr-type="submit" :disabled="queryLoading || mutationBusy" :loading="queryLoading">{{ queryLoading ? (currentKb.kind === 'lightrag' ? '检索中…' : '询问中…') : (currentKb.kind === 'lightrag' ? '检索' : '询问') }}</n-button>
                </div>
                <p class="kb-secondary">{{ currentKb.kind === 'lightrag' ? '检索可能调用模型抽取关键词、计算向量，但不生成最终答案。不会自动发起评测任务。' : '试问会调用绑定模型，可能产生费用；只有点击询问才发送请求。' }}</p>
              </form>
              <p v-if="queryDraftChanged" class="kb-notice">问题或参数已修改，结果仍是上次成功查询；点击{{ currentKb.kind === 'lightrag' ? '检索' : '询问' }}后生效。</p>
              <p v-if="queryLoading" class="kb-notice" role="status">正在请求：{{ querySubmitted?.query }} · Top-{{ querySubmitted?.k }}。{{ queryData ? '下方保留上次成功结果。' : '' }}</p>
              <div v-if="queryError" class="kb-notice tone-error" role="alert"><span>{{ queryError }}{{ queryData ? '；下方是上次成功结果，不代表本次请求成功。' : '' }}</span><n-button :disabled="queryLoading" @click="retryQuery">重试本次查询</n-button></div>
              <template v-if="queryData">
                <div class="kb-query-snapshot"><div><strong>本次成功结果：{{ queryData.request.query }}</strong><p>{{ kbSourceLabel(queryData.result.engine) }} · {{ currentKb.kind === 'lightrag' ? queryData.request.mode + ' · ' : '' }}Top-{{ queryData.request.k }} · 返回 {{ queryData.result.items.length }} 段</p></div><span>{{ kbTime(queryReadAt) }} · {{ queryData.elapsedMs }} ms</span></div>
                <p v-if="queryData.result.degraded" class="kb-notice tone-pending">LightRAG 未配置、不可达或服务端失败，本次使用本地关键词兜底。分数为词元命中比例，不是向量相似度。</p>
                <p v-else-if="!queryData.result.engine" class="kb-notice">服务器未提供引擎来源，不能判定本次是否经过 LightRAG。</p>
                <div v-if="queryData.result.answer" class="kb-answer"><h3>外部服务答案</h3><p>{{ queryData.result.answer }}</p></div>
                <div class="kb-section-head"><h3>Top-{{ queryData.request.k }} 召回片段</h3><span class="kb-secondary">保留服务端排序，不进行浏览器重排。</span></div>
                <div v-if="queryData.result.items.length" class="kb-recalls">
                  <article v-for="(item, index) in queryData.result.items" :key="item.chunk_id + '-' + index" class="chunk recall-card">
                    <div class="kb-recall-head"><strong>#{{ index + 1 }} · {{ item.doc_name || '未提供文档名称' }}</strong><span v-if="queryHasExpected" class="kb-badge" :class="item.hit ? 'tone-success' : 'tone-neutral'">{{ item.hit ? '命中期望文档' : '未命中期望文档' }}</span></div>
                    <p class="kb-score">{{ queryData.result.engine === 'local' ? '词元命中比例' : '相似度' }} <strong>{{ item.similarity === null ? '未提供' : item.similarity.toFixed(2) }}</strong><span>仅作检索线索</span></p>
                    <p class="ck-text">{{ item.text || '服务未提供片段正文' }}</p>
                    <details class="kb-source-details"><summary>片段来源标识</summary><dl><div><dt>切块 ID</dt><dd><code>{{ item.chunk_id }}</code></dd></div><div><dt>文档 ID</dt><dd><code>{{ item.doc_id || '未提供' }}</code></dd></div></dl></details>
                    <n-button v-if="item.doc_id && docs.some(doc => doc.doc_id === item.doc_id)" @click="locateSource(item.doc_id)">查看来源文档</n-button>
                  </article>
                </div>
                <div v-else class="kb-empty"><h3>{{ queryData.result.engine === 'external_chat' ? '外部服务没有返回上下文' : '本次没有召回片段' }}</h3><p>这是当前来源返回的真实结果；可调整问题或核对文档索引状态。</p></div>
                <section class="kb-evaluation" aria-labelledby="kb-evaluation-title"><h3 id="kb-evaluation-title">单次查询的参考核对</h3>
                  <p v-if="!queryData.result.evaluation" class="kb-secondary">服务器未提供参考依据，指标不作结论。</p>
                  <p v-else-if="queryData.result.evaluation.match === 'none'" class="kb-secondary">未匹配参考问答，本次不评分；不代表知识库质量为零。</p>
                  <p v-else-if="queryData.result.evaluation.match === 'ambiguous'" class="tone-pending">匹配到多条不同参考，依据有歧义，本次不评分；请用完整问题核对问答集。</p>
                  <template v-else><p>{{ queryData.result.evaluation.match === 'exact' ? '精确匹配问题' : '包含匹配问题（需人工核实是否同义）' }} · {{ queryData.result.evaluation.gold_qa_name }} · v{{ queryData.result.evaluation.gold_qa_version }}</p>
                    <p>参考问题：{{ queryData.result.evaluation.question }}</p><p class="kb-reference">参考答案：{{ queryData.result.evaluation.reference || '未提供，contain 不计算' }}</p>
                    <p class="kb-secondary">期望文档：{{ queryData.result.evaluation.expected_doc_ids.length ? queryData.result.evaluation.expected_doc_ids.join('、') : '未提供，命中指标不计算' }}</p>
                  </template>
                  <div class="kb-metrics"><div v-for="metric in metricLabels" :key="metric.key"><span>{{ metric.label }}{{ metric.key === 'hit_rate' || metric.key === 'recall' ? '@' + queryData.request.k : '' }}</span><strong>{{ formatMetric(queryData.result.metrics[metric.key]) }}</strong></div></div>
                  <p class="kb-secondary">Hit/MRR/Recall 对照期望文档，contain 只判断参考答案是否出现于片段或外部答案；不是语义正确性、模型评级或用例入库门禁。</p>
                </section>
              </template>
              <div v-else-if="!queryLoading && !queryError" class="kb-empty"><h3>输入问题后开始核对</h3><p>检索不会随页面打开、切换模式或编辑问题自动触发。</p></div>
            </div>
            <div v-else id="kb-gold-panel" key="gold" class="kb-tab-panel" role="tabpanel" aria-labelledby="kb-gold-tab">
              <div class="kb-section-head"><div><h2>参考问答集</h2><p>用于单问题检索核对；历史黄金 QA 保留，不恢复 RAG 评测。</p></div><div class="kb-actions">
                <n-button :disabled="goldLoading || mutationBusy" @click="loadGoldQas">刷新问答目录</n-button>
                <n-button v-if="canWriteKb && currentKb.kind === 'lightrag'" :disabled="mutationBusy || !docs.length" @click="handleAiGenQa">AI 生成候选</n-button>
                <n-button v-if="canWriteKb" :disabled="mutationBusy" @click="showUploadGoldQaModal = true">上传参考问答</n-button></div></div>
              <p v-if="goldLoading" class="kb-notice" role="status">正在读取参考问答目录…</p>
              <div v-if="goldError" class="kb-notice tone-error" role="alert"><span>{{ goldError }}{{ goldData ? '；下方保留上次目录。' : '' }}</span><n-button :disabled="goldLoading" @click="loadGoldQas">重试问答目录</n-button></div>
              <div v-if="goldQas.length" class="kb-gold-list"><article v-for="gold in goldQas" :key="gold.id" class="kb-gold-card"><div class="kb-section-head"><h3>{{ gold.name }}</h3><span class="kb-badge">v{{ gold.version }}</span></div><p>{{ gold.row_count }} 条 · {{ gold.owner || '未记录创建人' }}</p><code>{{ gold.id }}</code></article></div>
              <div v-else-if="goldData && !goldLoading && !goldError" class="kb-empty"><h3>该库暂无参考问答</h3><p>可上传已审核的问答，或从本库文档摘录生成候选后人工确认保存。</p></div>
              <p v-if="goldReadAt" class="kb-secondary">目录读取于 {{ kbTime(goldReadAt) }}。当前接口只提供集合元信息，不伪造问答正文。</p>
              <div class="kb-notice"><p>支持 UTF-8 JSON/JSONL/CSV，≤20MiB、≤10,000 有效行；包含 question、reference，可选 expected_doc_ids。同名上传会覆盖当前集合并升级版本，操作前须确认。</p></div>
              <p class="kb-secondary">AI 生成会调用平台当前模型，仅使用文档摘录；有截断时明确提示，生成候选不等于自动入库或质量通过。</p>
            </div>
            </Transition>
          </section>
        </div>
      </template>
      <div v-else-if="catalogData && !catalogLoading && !catalogError" class="kb-empty"><h2>暂无知识库</h2><p>新建知识库后添加团队的需求、规则或操作说明。</p><n-button v-if="canWriteKb" type="primary" @click="showCreateKbModal = true">新建知识库</n-button></div>
    </template>

    <!-- 弹窗操作固定目标，在途操作与未保存候选保护切库和导航。 -->
    <n-modal :show="showCreateKbModal" preset="card" title="新建知识库" class="kb-modal" style="width: 520px; max-width: calc(100vw - 24px)" :mask-closable="!creatingKb" :close-on-esc="!creatingKb" @update:show="closeCreate">
      <div class="kb-modal-fields"><label class="kb-field"><span>知识库名称（最多 100 字）</span><n-input v-model:value="newKbName" :maxlength="100" :disabled="creatingKb" :input-props="{ 'aria-label': '知识库名称' }" placeholder="例如：产品需求与业务规则" /></label>
        <label class="kb-field"><span>知识库类型</span><n-select v-model:value="newKbKind" :disabled="creatingKb" :options="kbKindOptions" /></label>
        <label v-if="newKbKind === 'external_chat'" class="kb-field"><span>绑定 RAG 服务模型档</span><n-select v-model:value="newKbProfileId" :disabled="creatingKb || profilesLoading" :loading="profilesLoading" :options="ragProfileOptions" placeholder="选择可访问的 OpenAI Chat 服务档" /></label>
        <p v-if="profilesError" class="tone-error" role="alert">{{ profilesError }}</p>
      </div><template #footer><div class="kb-actions"><n-button :disabled="creatingKb" @click="closeCreate(false)">取消</n-button><n-button type="primary" :loading="creatingKb" :disabled="creatingKb" @click="handleCreateKb">创建知识库</n-button></div></template>
    </n-modal>
    <UploadKbDocModal v-model:show="showUploadDocModal" :kb="currentKb" @busy="uploadingDoc = $event" @success="uploadedDoc" @failure="readFailed" />
    <UploadGoldQaModal v-model:show="showUploadGoldQaModal" :kb="currentKb" @busy="uploadingGoldQa = $event" @success="uploadedGold" @failure="readFailed" />
    <n-modal :show="showAiGoldQaModal" preset="card" title="生成参考问答候选" class="kb-modal" style="width: 700px; max-width: calc(100vw - 24px)" :mask-closable="false" :close-on-esc="false" @update:show="closeAiGold">
      <div class="kb-modal-fields"><p>目标：{{ currentKb?.name }}。仅使用文档摘录，候选经人工核对后保存，不创建评测任务。</p>
        <label class="kb-field"><span>候选条数</span><n-input-number v-model:value="goldQaCount" :min="1" :max="20" :disabled="generatingGoldQa || savingGoldQa" /></label>
        <label class="kb-field"><span>集合名称</span><n-input v-model:value="goldQaName" :maxlength="100" :disabled="savingGoldQa" /></label>
        <p v-if="goldQaError" class="tone-error" role="alert">{{ goldQaError }}</p>
        <p v-if="generatingGoldQa" role="status">正在生成候选；下方已有内容仍是上一批。</p>
        <p v-if="goldQaTruncated" class="tone-pending">文档摘录已截断，候选仅覆盖送入模型的片段，不代表全部文档。</p>
        <div v-if="goldQaDrafts.length" class="kb-candidate-list"><article v-for="(item, index) in goldQaDrafts" :key="index" class="chunk"><h3>{{ index + 1 }}. {{ item.question }}</h3><p class="ck-text">{{ item.reference }}</p><p class="kb-secondary">期望文档：{{ item.expected_doc_ids.join('、') || '未提供' }}</p></article></div>
        <p v-if="goldQaDrafts.length" class="kb-notice">这 {{ goldQaDrafts.length }} 条候选尚未保存，请核对答案和出处。关闭或切换需确认放弃。</p>
      </div><template #footer><div class="kb-actions"><n-button :disabled="generatingGoldQa || savingGoldQa" @click="closeAiGold(false)">关闭</n-button><n-button :loading="generatingGoldQa" :disabled="generatingGoldQa || savingGoldQa" @click="generateGoldQa">生成候选</n-button><n-button type="primary" :loading="savingGoldQa" :disabled="!goldQaDrafts.length || generatingGoldQa || savingGoldQa" @click="saveGoldQaDrafts">确认保存</n-button></div></template>
    </n-modal>
    <KbGraphDrawer v-model:show="showGraphDrawer" :kb-id="activeKbId" :kb-name="currentKb?.name" :docs="docs" @upload="handleGraphUpload" @failure="readFailed" />
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { onBeforeRouteLeave, onBeforeRouteUpdate, useRoute } from 'vue-router'
import { useDialog, useMessage } from 'naive-ui'
import { api } from '../api/http'
import type { GoldQA, GoldQaDraft, KbChunk, KbDoc, KbQueryResult, KnowledgeBase, Profile } from '../api/types'
import KbGraphDrawer from '../components/drawers/KbGraphDrawer.vue'
import UploadKbDocModal from '../components/modals/UploadKbDocModal.vue'
import UploadGoldQaModal from '../components/modals/UploadGoldQaModal.vue'
import { useKbResource } from '../composables/useKbResource'
import { useAuthStore } from '../stores/auth'
import { useViewer } from '../composables/useViewer'
import { getErrorMessage, getErrorStatus } from '../utils/error'
import { KB_DOC_PAGE_SIZE, KB_QUERY_MODES, filterKbDocs, kbDocStatus, kbSourceLabel, kbTime } from '../utils/kbWorkbench'
import { useTopbar } from '../composables/useTopbar'
import { useScrollReveal } from '../composables/useScrollTimeline'

const { inAppShell } = useTopbar('知识库')
const pageRef = ref<HTMLElement | null>(null)
useScrollReveal(pageRef, '.kb-bar, .kb-documents, .kb-content')

/** 查询表单和已成功结果各自保留参数，编辑草稿不改写历史结论。 */
interface QueryRequest { query: string; mode: string; k: number }
/** 读取时间与耗时只描述本次页面请求，不猜引擎内部执行阶段。 */
interface QuerySnapshot { request: QueryRequest; result: KbQueryResult; elapsedMs: number }

const route = useRoute()
const auth = useAuthStore()
const message = useMessage()
const dialog = useDialog()
const ownedDialogs = new Set<{ destroy: () => void }>()

/** 只管理本页确认弹窗，身份变化或卸载时不保留旧资产的提示内容。 */
function ownedWarning(options: Parameters<typeof dialog.warning>[0]) {
  const handle = dialog.warning({ ...options, onAfterLeave: () => { ownedDialogs.delete(handle); options?.onAfterLeave?.() } })
  ownedDialogs.add(handle)
  return handle
}
const identity = computed(() => auth.user ? [auth.user.id, auth.user.role, auth.user.disabled].join('|') : '')
const accessError = ref('')
const authorized = computed(() => !!auth.user && !auth.user.disabled && !accessError.value)
const viewer = useViewer()
/** 灰度 enforce 下知识库写操作仅 Owner/Admin 可见；读与检索保持全员。 */
const canWriteKb = computed(() => !viewer.enforced.value || viewer.isOwnerOrAdmin())
let alive = true
let mounted = false
let contextEpoch = 0
let selectionEpoch = 0
const activeKbId = ref('')
const activeDocId = ref('')
const tab = ref<'preview' | 'query' | 'gold'>('preview')
const linkError = ref('')
const available = () => alive && authorized.value

/** 任何资源读取失去授权都清除全部旧资产，并撤销其它在途读取。 */
function readFailed(error: unknown) {
  if ([401, 403].includes(getErrorStatus(error) || 0)) {
    accessError.value = getErrorMessage(error, '知识库访问权限已失效，请重新登录')
    invalidate()
  }
}
const catalog = useKbResource<KnowledgeBase[]>(available, readFailed)
const documents = useKbResource<KbDoc[]>(available, readFailed)
const chunks = useKbResource<KbChunk[]>(available, readFailed)
const gold = useKbResource<GoldQA[]>(available, readFailed)
const query = useKbResource<QuerySnapshot>(available, readFailed)
const profiles = useKbResource<Profile[]>(available, readFailed)
const { data: catalogData, loading: catalogLoading, error: catalogError } = catalog
const { data: docsData, loading: docsLoading, error: docsError, readAt: docsReadAt } = documents
const { data: chunksData, loading: chunksLoading, error: chunksError } = chunks
const { data: goldData, loading: goldLoading, error: goldError, readAt: goldReadAt } = gold
const { data: queryData, loading: queryLoading, error: queryError, readAt: queryReadAt } = query
const { loading: profilesLoading, error: profilesError } = profiles
const kbs = computed(() => catalogData.value || [])
const currentKb = computed(() => kbs.value.find(kb => kb.id === activeKbId.value))
const docs = computed(() => docsData.value || [])
const currentDoc = computed(() => docs.value.find(doc => doc.doc_id === activeDocId.value))
const goldQas = computed(() => goldData.value || [])
const kbOptions = computed(() => kbs.value.map(kb => ({ value: kb.id, label: (kb.is_core ? '★ ' : '') + kb.name })))
const docKeyword = ref('')
const docStatus = ref('')
const docPage = ref(1)
const docListRef = ref<HTMLElement | null>(null)
const docStatuses = computed(() => [...new Set(['indexed', 'indexing', 'failed', ...docs.value.map(doc => doc.status)])])
const filteredDocs = computed(() => filterKbDocs(docs.value, docKeyword.value, docStatus.value))
const docPages = computed(() => Math.max(1, Math.ceil(filteredDocs.value.length / KB_DOC_PAGE_SIZE)))
const pageDocs = computed(() => filteredDocs.value.slice((docPage.value - 1) * KB_DOC_PAGE_SIZE, docPage.value * KB_DOC_PAGE_SIZE))
const chunkSize = ref(512)
const overlap = ref(64)
const queryMode = ref('hybrid')
const queryK = ref<number | null>(5)
const queryText = ref('')
const querySubmitted = ref<QueryRequest | null>(null)
const queryDraftChanged = computed(() => !!queryData.value && (queryText.value.trim() !== queryData.value.request.query
  || queryK.value !== queryData.value.request.k || (currentKb.value?.kind === 'lightrag' && queryMode.value !== queryData.value.request.mode)))
const queryHasExpected = computed(() => !!queryData.value?.result.evaluation?.expected_doc_ids.length)
const metricLabels: Array<{ key: keyof KbQueryResult['metrics']; label: string }> = [
  { key: 'hit_rate', label: 'Hit' }, { key: 'mrr', label: 'MRR' }, { key: 'recall', label: 'Recall' }, { key: 'contain', label: 'contain' },
]
const showCreateKbModal = ref(false)
const showUploadDocModal = ref(false)
const showUploadGoldQaModal = ref(false)
const showAiGoldQaModal = ref(false)
const showGraphDrawer = ref(false)
const creatingKb = ref(false)
const markingCore = ref(false)
const uploadingDoc = ref(false)
const uploadingGoldQa = ref(false)
const deletingDoc = ref(false)
const deleteConfirming = ref(false)
const generatingGoldQa = ref(false)
const savingGoldQa = ref(false)
const goldQaCount = ref<number | null>(8)
const goldQaName = ref('')
const goldQaDrafts = ref<GoldQaDraft[]>([])
const goldQaTruncated = ref(false)
const goldQaError = ref('')
const newKbName = ref('')
const newKbKind = ref<KnowledgeBase['kind']>('lightrag')
const newKbProfileId = ref<string | null>(null)
const kbKindOptions = [{ label: 'LightRAG 原生知识库', value: 'lightrag' }, { label: '外部 Chat 知识库', value: 'external_chat' }]
const ragProfileOptions = computed(() => (profiles.data.value || []).filter(profile => profile.protocol === 'openai_chat')
  .map(profile => ({ value: profile.id, label: profile.name + ' · ' + profile.model })))
const mutationBusy = computed(() => creatingKb.value || markingCore.value || uploadingDoc.value || uploadingGoldQa.value
  || deletingDoc.value || deleteConfirming.value || generatingGoldQa.value || savingGoldQa.value)
let statusTimer: number | undefined

/** 递增上下文代数同时防止 A→B→A 与身份变化后的旧结果回写。 */
function invalidate() {
  contextEpoch += 1
  selectionEpoch += 1
  for (const handle of ownedDialogs) handle.destroy()
  ownedDialogs.clear()
  for (const resource of [catalog, documents, chunks, gold, query, profiles]) resource.reset()
  window.clearTimeout(statusTimer)
  activeKbId.value = ''; activeDocId.value = ''
  goldQaDrafts.value = []; goldQaTruncated.value = false; goldQaError.value = ''
  querySubmitted.value = null; queryText.value = ''
  newKbName.value = ''; newKbProfileId.value = null; newKbKind.value = 'lightrag'
  goldQaName.value = ''; goldQaCount.value = 8; linkError.value = ''
  queryMode.value = 'hybrid'; queryK.value = 5; chunkSize.value = 512; overlap.value = 64
  clearDocFilters()
  showGraphDrawer.value = false; showCreateKbModal.value = false
  showUploadDocModal.value = false; showUploadGoldQaModal.value = false; showAiGoldQaModal.value = false
  creatingKb.value = false; markingCore.value = false; deletingDoc.value = false; deleteConfirming.value = false
  generatingGoldQa.value = false; savingGoldQa.value = false; uploadingDoc.value = false; uploadingGoldQa.value = false
}

/** 在途写入不允许切库；本地未保存候选需实际确认，推荐/默认不是确认。 */
async function confirmDiscard(): Promise<boolean> {
  if (!goldQaDrafts.value.length) return true
  return new Promise(resolve => {
    ownedWarning({ title: '候选尚未保存', content: '切换或关闭会放弃这批参考问答候选，是否继续？',
      positiveText: '放弃候选', negativeText: '保留候选', onPositiveClick: () => resolve(true),
      onNegativeClick: () => resolve(false), onClose: () => resolve(false), onMaskClick: () => resolve(false), onAfterLeave: () => resolve(false) })
  })
}

/** 使用受控选择器：拒绝切换时显示值仍为原库，不出现假切换。 */
async function requestKb(id: string) {
  if (id === activeKbId.value || !kbs.value.some(kb => kb.id === id)) return
  if (mutationBusy.value) { message.warning('当前操作仍在进行，请完成后再切换知识库'); return }
  const selection = ++selectionEpoch
  const context = contextEpoch
  if (!await confirmDiscard() || selection !== selectionEpoch || context !== contextEpoch || !available()) return
  applyKb(id)
}

/** 真正切库清除所有派生快照；不在新标题下显示旧库文档、问答或查询。 */
function applyKb(id: string) {
  contextEpoch += 1
  window.clearTimeout(statusTimer)
  for (const resource of [documents, chunks, gold, query]) resource.reset()
  activeDocId.value = ''
  goldQaDrafts.value = []; goldQaTruncated.value = false; goldQaError.value = ''; goldQaName.value = ''
  querySubmitted.value = null; queryText.value = ''
  clearDocFilters()
  showGraphDrawer.value = false; showUploadDocModal.value = false; showUploadGoldQaModal.value = false; showAiGoldQaModal.value = false
  activeKbId.value = id
  tab.value = currentKb.value?.kind === 'external_chat' ? 'query' : 'preview'
  if (currentKb.value?.kind === 'lightrag') void loadDocs()
}

/** 刷新目录保持当前选择；只有已消失的目标才按明确提示回落。 */
async function loadKnowledgeBases() {
  const context = contextEpoch
  await catalog.load(identity.value, signal => api.kb.list(signal), '加载知识库失败')
  if (!available() || context !== contextEpoch || !catalogData.value || catalogError.value) return
  if (currentKb.value) return
  const targetId = String(route.query.kb_id || '')
  const target = kbs.value.find(kb => kb.id === targetId) || kbs.value[0]
  linkError.value = targetId && target?.id !== targetId ? '指定知识库不存在或已移除，已打开可用目录中的首个知识库。' : ''
  if (target) applyKb(target.id)
}

/** 文档元信息单飞读取；轮询与手动刷新共用同一通道。 */
async function loadDocs() {
  if (currentKb.value?.kind !== 'lightrag') return
  const id = activeKbId.value
  await documents.load(contextEpoch + ':' + id, signal => api.kb.listDocs(id, signal), '加载知识库文档失败')
}

/** 预览切换先清旧正文，身份/目标/参数代数阻止旧片段覆盖。 */
async function loadChunkPreview() {
  if (!activeKbId.value || !activeDocId.value || tab.value !== 'preview') return
  const kbId = activeKbId.value, docId = activeDocId.value
  const params = { chunk_size: chunkSize.value, overlap: overlap.value }
  await chunks.load([contextEpoch, kbId, docId, params.chunk_size, params.overlap].join(':'),
    signal => api.kb.getDocChunks(kbId, docId, params, signal), '加载文档正文失败')
}

/** 参考问答目录按需读取，不因页面打开自动调用任何生成模型。 */
async function loadGoldQas() {
  if (!activeKbId.value) return
  const id = activeKbId.value
  await gold.load(contextEpoch + ':' + id, signal => api.kb.getGoldQA(id, signal), '加载参考问答失败')
}

/** 查询按快照发送，键盘提交与按钮都经过同一个同步单飞闸门。 */
async function runQuery(request: QueryRequest) {
  if (!currentKb.value || queryLoading.value || mutationBusy.value) return
  const id = currentKb.value.id
  const kind = currentKb.value.kind
  querySubmitted.value = { ...request }
  await query.load(contextEpoch + ':' + id, async signal => {
    const start = performance.now()
    const result = await api.kb.query(id, kind === 'lightrag' ? request : { query: request.query, k: request.k }, signal)
    if (result.query.trim() !== request.query || (kind === 'lightrag' && result.mode !== request.mode)) throw new Error('检索返回的问题或模式与请求不一致，请重试')
    return { result, request: { ...request }, elapsedMs: Math.round(performance.now() - start) }
  }, '检索请求失败')
}

/** 表单拒绝空问题和非整数 Top-K，不把界面限制当作服务端校验的替代。 */
function handleQuery() {
  if (queryLoading.value || mutationBusy.value) return
  if (!queryText.value.trim()) { message.warning('请输入检索问题'); return }
  if (!Number.isInteger(queryK.value) || queryK.value === null || queryK.value < 1 || queryK.value > 20) { message.warning('Top-K 必须是 1–20 的整数'); return }
  void runQuery({ query: queryText.value.trim(), mode: queryMode.value, k: queryK.value })
}

/** 重试使用失败请求本身，不将尚未提交的新问题偷偷发送。 */
function retryQuery() { if (querySubmitted.value) void runQuery({ ...querySubmitted.value }) }
/** 真实零分保持 0.00，缺少参考分母保持未知。 */
function formatMetric(value: number | null) { return value === null ? '—' : value.toFixed(2) }
/** 目录状态计数只作用于本次成功快照，不估计索引进度。 */
function statusCount(status: string) { return docs.value.filter(doc => doc.status === status).length }
/** 清除本地筛选不会触发重新上传或修改预览选择。 */
function clearDocFilters() { docKeyword.value = ''; docStatus.value = ''; docPage.value = 1 }

/** 召回只定位真实来源文档，不假定预览 ID 就是向量索引 ID。 */
function locateSource(docId: string) {
  if (!docs.value.some(doc => doc.doc_id === docId)) return
  clearDocFilters()
  activeDocId.value = docId
  docPage.value = Math.floor(docs.value.findIndex(doc => doc.doc_id === docId) / KB_DOC_PAGE_SIZE) + 1
  tab.value = 'preview'
}
/** 图谱的空库入口沿用当前库上传表单。 */
function handleGraphUpload() { showGraphDrawer.value = false; showUploadDocModal.value = true }
/** 上传返回 saved/failed 都刷新真实目录，先撤销写入前的旧读取。 */
function uploadedDoc(kbId: string) { if (kbId === activeKbId.value && available()) { documents.cancel(); void loadDocs() } }
/** 保存问答后撤销旧目录读取，不让旧版本覆盖新版本。 */
function uploadedGold(kbId: string) { if (kbId === activeKbId.value && available()) { gold.cancel(); void loadGoldQas() } }
/** 创建期间不能关闭表单并误以为服务端请求已取消。 */
function closeCreate(show: boolean) { if (!creatingKb.value) showCreateKbModal.value = show }

/** 模型目录只在创建外部 Chat 库时读取，并遵守当前账号的模型归属。 */
watch([showCreateKbModal, newKbKind], () => {
  if (showCreateKbModal.value && newKbKind.value === 'external_chat') void profiles.load(identity.value, () => api.profiles.list(), '加载可访问模型档失败')
})

/** 创建只携带已确认的库类型和模型档，不读取或保存模型密钥。 */
async function handleCreateKb() {
  if (mutationBusy.value || !available()) return
  const name = newKbName.value.trim()
  if (!name) { message.warning('请输入知识库名称'); return }
  if (newKbKind.value === 'external_chat' && !newKbProfileId.value) { message.warning('请选择绑定的 OpenAI Chat 服务档'); return }
  const owner = identity.value, context = contextEpoch
  catalog.cancel()
  creatingKb.value = true
  try {
    const created = await api.kb.create({ name, kind: newKbKind.value,
      profile_id: newKbKind.value === 'external_chat' ? newKbProfileId.value || undefined : undefined })
    if (!available() || owner !== identity.value || context !== contextEpoch) return
    catalogData.value = [created, ...kbs.value.filter(kb => kb.id !== created.id)]
    newKbName.value = ''; newKbProfileId.value = null; showCreateKbModal.value = false
    // applyKb 会推进上下文代数；本次写入先收尾，旧身份回执不能解除新写入保护。
    creatingKb.value = false
    applyKb(created.id)
    message.success('知识库已创建')
  } catch (error) { if (available() && owner === identity.value && context === contextEpoch) { readFailed(error); message.error(getErrorMessage(error, '创建知识库失败')) } }
  finally { if (context === contextEpoch) creatingKb.value = false }
}

/** 核心库在服务端互斥，成功后同步清除其它库的本地核心标记。 */
async function markAsCore() {
  if (!currentKb.value || mutationBusy.value || !available()) return
  const kbId = currentKb.value.id, owner = identity.value, context = contextEpoch
  catalog.cancel()
  markingCore.value = true
  try {
    const updated = await api.kb.update(kbId, { is_core: true })
    if (!available() || owner !== identity.value || context !== contextEpoch) return
    catalogData.value = kbs.value.map(kb => kb.id === updated.id ? updated : { ...kb, is_core: false })
    message.success('已标为核心知识库')
  } catch (error) { if (available() && owner === identity.value && context === contextEpoch) { readFailed(error); message.error(getErrorMessage(error, '设置核心库失败')) } }
  finally { if (context === contextEpoch) markingCore.value = false }
}

/** 删除确认固定文档与知识库目标；迟到确认不对已切换的新库发请求。 */
function handleDeleteDoc(doc: KbDoc) {
  if (!currentKb.value || mutationBusy.value || !available()) return
  const kbId = currentKb.value.id, context = contextEpoch
  deleteConfirming.value = true
  ownedWarning({ title: '删除知识库文档', content: '将删除「' + doc.filename + '」及其索引记录，此操作不可恢复。',
    positiveText: '删除', negativeText: '取消', onAfterLeave: () => { if (context === contextEpoch) deleteConfirming.value = false },
    onPositiveClick: async () => {
      if (!available() || context !== contextEpoch || deletingDoc.value) return false
      deletingDoc.value = true
      try {
        await api.kb.deleteDoc(kbId, doc.doc_id)
        if (!available() || context !== contextEpoch) return
        documents.cancel()
        chunks.reset()
        query.reset()
        await loadDocs()
        message.success('文档记录已删除；未建成索引的引擎残留按服务端清理策略处理')
      } catch (error) { if (available() && context === contextEpoch) { readFailed(error); message.error(getErrorMessage(error, '删除失败，原记录保留')); return false } }
      finally { if (context === contextEpoch) deletingDoc.value = false }
    } })
}

/** 打开已有候选不清空草稿；重新生成另行确认，不重复调用模型。 */
function handleAiGenQa() {
  if (!currentKb.value || mutationBusy.value) return
  goldQaName.value ||= currentKb.value.name + ' 问答'
  showAiGoldQaModal.value = true
}
/** 候选关闭前确认放弃，生成/保存请求在途时保留表单。 */
async function closeAiGold(show: boolean) {
  if (show) { showAiGoldQaModal.value = true; return }
  if (generatingGoldQa.value || savingGoldQa.value) return
  const context = contextEpoch
  if (await confirmDiscard() && context === contextEpoch) { goldQaDrafts.value = []; showAiGoldQaModal.value = false }
}

/** 生成只有用户显式点击才发生；旧候选在失败时保留，不当作新生成成功。 */
async function generateGoldQa() {
  if (!currentKb.value || generatingGoldQa.value || savingGoldQa.value || !available()) return
  const id = currentKb.value.id, context = contextEpoch
  generatingGoldQa.value = true
  if (!await confirmDiscard() || context !== contextEpoch || !available()) { if (context === contextEpoch) generatingGoldQa.value = false; return }
  goldQaError.value = ''
  try {
    const count = goldQaCount.value ?? 8
    if (!Number.isInteger(count) || count < 1 || count > 20) throw new Error('候选条数必须是 1–20 的整数')
    const result = await api.kb.generateGoldQA(id, count)
    if (!available() || context !== contextEpoch) return
    const known = new Set(docs.value.map(doc => doc.doc_id))
    if (!Array.isArray(result.items) || result.items.length > count || result.items.some(item => !item.question?.trim() || !item.reference?.trim()
      || !Array.isArray(item.expected_doc_ids) || item.expected_doc_ids.some(doc => !known.has(doc)))) throw new Error('候选格式或来源异常，请重试；原候选已保留')
    goldQaDrafts.value = result.items.map(item => ({ ...item, expected_doc_ids: [...item.expected_doc_ids] }))
    goldQaTruncated.value = result.source_truncated === true
    if (!goldQaDrafts.value.length) goldQaError.value = '没有生成出有效问答'
  } catch (error) { if (available() && context === contextEpoch) { readFailed(error); goldQaError.value = getErrorMessage(error, '生成失败；已有候选仍为上一批') } }
  finally { if (context === contextEpoch) generatingGoldQa.value = false }
}

/** 保存必须确认具体集合与同名覆盖风险；网络失败保留候选，不自动重试。 */
async function saveGoldQaDrafts() {
  if (!currentKb.value || generatingGoldQa.value || savingGoldQa.value || !goldQaDrafts.value.length || !available()) return
  const name = goldQaName.value.trim()
  if (!name) { message.warning('请填写集合名称'); return }
  const kbId = currentKb.value.id, context = contextEpoch
  const existing = goldQas.value.find(qa => qa.name === name)
  savingGoldQa.value = true
  const confirmed = await new Promise<boolean>(resolve => {
    ownedWarning({ title: '确认保存参考问答', content: '将 ' + goldQaDrafts.value.length + ' 条候选保存至「' + currentKb.value?.name + ' / ' + name + '」。'
      + (existing ? '会覆盖同名集合（当前 v' + existing.version + '）并升级版本。' : '如服务器存在同名集合，将覆盖并升级版本。'),
      positiveText: '确认保存', negativeText: '取消', onPositiveClick: () => resolve(true), onNegativeClick: () => resolve(false),
      onClose: () => resolve(false), onMaskClick: () => resolve(false), onAfterLeave: () => resolve(false) })
  })
  if (!confirmed || context !== contextEpoch || !available()) { if (context === contextEpoch) savingGoldQa.value = false; return }
  try {
    const file = new File([JSON.stringify(goldQaDrafts.value)], 'gold-qa.json', { type: 'application/json' })
    await api.kb.uploadGoldQA(kbId, file, name)
    if (!available() || context !== contextEpoch) return
    goldQaDrafts.value = []; showAiGoldQaModal.value = false; goldQaError.value = ''
    gold.cancel()
    await loadGoldQas()
    message.success('参考问答已保存')
  } catch (error) { if (available() && context === contextEpoch) { readFailed(error); goldQaError.value = getErrorMessage(error, '保存未确认') + '；候选保留，请先刷新问答目录确认是否已保存，再重试。' } }
  finally { if (context === contextEpoch) savingGoldQa.value = false }
}

/** 在建文档按单飞通道轮询；失败可见并保留旧状态，不估计进度。 */
function scheduleStatusPoll() {
  window.clearTimeout(statusTimer)
  if (!available() || currentKb.value?.kind !== 'lightrag' || !statusCount('indexing')) return
  statusTimer = window.setTimeout(async () => { await loadDocs(); scheduleStatusPoll() }, 5000)
}
watch(docsData, () => {
  if (docsData.value === null) { scheduleStatusPoll(); return }
  if (!docs.value.some(doc => doc.doc_id === activeDocId.value)) activeDocId.value = docs.value[0]?.doc_id || ''
  if (catalogData.value && activeKbId.value) catalogData.value = kbs.value.map(kb => kb.id === activeKbId.value ? { ...kb, doc_count: docs.value.length } : kb)
  docPage.value = Math.min(docPage.value, docPages.value)
  scheduleStatusPoll()
})
watch([docKeyword, docStatus], () => { docPage.value = 1 })
watch(docPage, async () => { await nextTick(); if (docListRef.value) docListRef.value.scrollTop = 0 })
watch([activeDocId, chunkSize, overlap], () => { chunks.reset(); void loadChunkPreview() })
watch(tab, () => { if (tab.value === 'gold' && !goldData.value) void loadGoldQas(); if (tab.value === 'preview' && !chunksData.value) void loadChunkPreview() })
watch(identity, () => { invalidate(); accessError.value = ''; if (mounted && authorized.value) void loadKnowledgeBases() }, { flush: 'sync' })
watch(() => route.query.kb_id, value => {
  const id = String(value || '')
  if (id && kbs.value.some(kb => kb.id === id)) void requestKb(id)
})

/** 导航保护不扩大权限；后台请求不会因关掉页面而假装已撤销。 */
async function mayLeave() {
  if (!available()) return true
  if (mutationBusy.value) { message.warning('当前操作仍在进行，请完成后再离开'); return false }
  const context = contextEpoch
  const confirmed = await confirmDiscard()
  if (confirmed && context === contextEpoch) { goldQaDrafts.value = []; showAiGoldQaModal.value = false; return true }
  return false
}
onBeforeRouteLeave(mayLeave)
onBeforeRouteUpdate(async to => to.query.kb_id === route.query.kb_id || await mayLeave())
onMounted(() => { mounted = true; if (authorized.value) void loadKnowledgeBases() })
onBeforeUnmount(() => { alive = false; mounted = false; invalidate() })
</script>

<style scoped src="../styles/views/kb-workbench.css"></style>
