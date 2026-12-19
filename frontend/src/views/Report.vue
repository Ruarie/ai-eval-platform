<template>
  <div ref="pageRef" class="report-page">
    <template v-if="!reportId">
      <header class="report-head">
        <div>
          <h1 v-if="!inAppShell">历史报告</h1>
          <p>查看已有评测与压测结果，保留报告详情和 Markdown 导出。</p>
        </div>
        <button class="btn btn-secondary" :disabled="loading" @click="loadReport">{{ loading ? '加载中…' : '刷新' }}</button>
      </header>
      <aside class="report-scope">
        <span>历史记录</span>
        <p>基准评测、RAG 评测和压测已停用；已有报告仍可阅读，不会在此发起新评测。</p>
      </aside>
      <section class="report-filter-panel panel" aria-label="报告筛选">
        <form class="report-filter" @submit.prevent="applyReportFilters">
          <label><span>报告类型</span><select v-model="reportDraft.kind"><option value="">全部类型</option><option value="benchmark">基准评测</option><option value="rag">RAG 评测</option><option value="stress">压测</option><option value="testcase">用例生成</option></select></label>
          <label><span>任务 ID</span><input v-model="reportDraft.taskId" placeholder="输入完整任务 ID" /></label>
          <div class="report-filter-actions"><button class="btn btn-primary" type="submit">查询</button><button class="btn btn-secondary" type="button" @click="resetReportFilters">重置</button></div>
        </form>
        <p>筛选和分页由服务端执行；任务 ID 按完整值匹配。</p>
      </section>
      <div class="report-results-title">
        <div><h2>报告列表</h2><p>{{ reportListSummary }}</p></div>
        <span v-if="reportApplied.kind || reportApplied.taskId" class="report-filter-badge">已应用筛选</span>
      </div>
      <!-- 骨架屏替代纯文字加载态：与列表同构，避免布局跳动 -->
      <div v-if="loading" class="panel report-list" aria-busy="true" aria-label="报告列表加载中">
        <div v-for="n in 6" :key="n" class="report-list-item">
          <n-skeleton height="22px" width="56px" />
          <n-skeleton height="14px" style="flex: 1 1 220px" />
          <n-skeleton height="12px" width="132px" />
          <n-skeleton height="12px" width="104px" />
        </div>
      </div>
      <EmptyState v-else-if="loadError || !reportItems.length"
        :title="loadError ? '报告列表未加载' : (reportApplied.kind || reportApplied.taskId ? '没有匹配的报告' : '暂无历史报告')"
        :description="loadError ? '请稍后重试。' : (reportApplied.kind || reportApplied.taskId ? '可调整筛选条件后重新查询。' : '已有历史报告会显示在这里。')">
        <template v-if="loadError" #action>
          <button class="btn btn-secondary btn-sm" @click="loadReport">重新加载</button>
        </template>
      </EmptyState>
      <template v-else>
        <div class="panel report-list">
          <router-link v-for="item in reportItems" :key="item.id" class="report-list-item" :to="reportLocation(item.id)">
            <div class="report-list-main"><div class="report-type"><KindTag :kind="item.kind" /><span v-if="isRetiredKind(item.kind)">历史只读</span></div>
              <strong class="report-list-title">{{ item.title || '历史报告' }}</strong>
              <div class="report-list-meta"><span>生成时间：{{ formatDateTime(item.created_at || undefined) }}</span><span>任务 ID：{{ item.task_id || '—' }}</span></div>
            </div>
            <span class="report-open">查看详情 →</span>
          </router-link>
        </div>
        <div class="row-between report-pager" v-if="reportTotal > reportPageSize">
          <span>第 {{ reportPage }} / {{ Math.ceil(reportTotal / reportPageSize) }} 页 · 共 {{ reportTotal }} 份</span>
          <div class="row" style="gap: 8px">
            <button class="btn btn-secondary" :disabled="reportPage === 1 || loading" @click="changeReportPage(-1)">上一页</button>
            <button class="btn btn-secondary" :disabled="reportPage * reportPageSize >= reportTotal || loading" @click="changeReportPage(1)">下一页</button>
          </div>
        </div>
      </template>
    </template>
    <template v-else-if="report">
      <!-- 头部操作条 -->
      <div class="report-detail-head">
        <div>
          <router-link v-if="!route.query.share" :to="reportListLocation" class="report-back">← 返回报告列表</router-link>
          <div class="row report-type">
            <KindTag :kind="report.kind" />
            <span v-if="isRetiredKind(report.kind)">历史只读</span>
          </div>
          <h1 v-if="!inAppShell">{{ report.title || '历史报告' }}</h1>
          <div class="report-detail-meta">
            报告 ID: {{ report.id }} · 关联任务: {{ report.task_id || '—' }} · 生成时间: {{ formatDateTime(report.created_at) }}
          </div>
        </div>

        <div class="row report-detail-actions">
          <button class="btn btn-secondary btn-sm" @click="handleInterpret">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"></path>
            </svg>
            <span>在对话中解读</span>
          </button>

          <button class="btn btn-secondary btn-sm" @click="handleExportMd">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"></path>
              <polyline points="7 10 12 15 17 10"></polyline>
              <line x1="12" y1="15" x2="12" y2="3"></line>
            </svg>
            <span>导出 Markdown</span>
          </button>

        </div>
      </div>

      <!-- 先评后压派生横幅（质量报告 → 压测报告） -->
      <div v-if="report.child_stress_report_id" class="cascade-banner">
        <div class="row">
          <span class="kind-tag kind-stress">先评后压</span>
          <span style="font-size: var(--font-size-md); font-weight: 500">
            该质量评测成功后已自动派生发压任务（任务 ID: {{ report.child_stress_task_id }}）
          </span>
        </div>
        <router-link :to="`/reports/${report.child_stress_report_id}`" class="btn btn-sign btn-sm">
          查看关联压测报告 →
        </router-link>
      </div>

      <!-- 压测报告回溯横幅（压测报告 → 父质量报告） -->
      <div v-if="report.kind === 'stress' && report.parent_report_id" class="cascade-banner">
        <div class="row">
          <span class="badge badge-succeeded">继承自质量评测</span>
          <span style="font-size: var(--font-size-md); font-weight: 500">
            本压测报告继承自质量评测（父报告 ID: {{ report.parent_report_id }}<template v-if="report.parent_task_id"> · 任务 ID: {{ report.parent_task_id }}</template>）
          </span>
        </div>
        <router-link :to="`/reports/${report.parent_report_id}`" class="btn btn-sign btn-sm">
          查看父质量报告 →
        </router-link>
      </div>

      <!-- 1. Benchmark 报告视图 -->
      <template v-if="report.kind === 'benchmark'">
        <!-- 多模型核心指标并排对比 -->
        <div class="panel glow mb16 table-responsive" style="--glow-c: var(--c-reports); overflow-x: auto">
          <div class="panel-title">模型得分并排对比 (≤5 列)</div>
          <table class="ds-table">
            <thead>
              <tr>
                <th style="width: 160px">评估维度 / 指标</th>
                <th v-for="s in normalizedScores" :key="s.profile" class="mono" style="font-size: var(--font-size-md); font-weight: 600">
                  {{ s.profile_name || s.profile }}
                </th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td style="font-weight: 600">主指标 ({{ reportMetric }})</td>
                <td v-for="s in normalizedScores" :key="s.profile" class="mono kpi-num" style="font-size: 22px; color: var(--c-datasets)">
                  {{ formatScore(s.contain) }}
                </td>
              </tr>
              <tr>
                <td style="font-weight: 500">全等率 (Exact Match)</td>
                <td v-for="s in normalizedScores" :key="s.profile" class="mono" style="font-size: var(--font-size-base)">
                  {{ formatScore(s.exact) }}
                </td>
              </tr>
              <tr>
                <td style="font-weight: 500">ROUGE-L 相似度</td>
                <td v-for="s in normalizedScores" :key="s.profile" class="mono" style="font-size: var(--font-size-base)">
                  {{ formatScore(s.rouge_l) }}
                </td>
              </tr>
              <tr>
                <td style="font-weight: 500">请求失败率</td>
                <td v-for="s in normalizedScores" :key="s.profile" class="mono" style="font-size: var(--font-size-base)" :style="(s.fail_rate ?? 0) > 0.05 ? 'color: var(--accent-error)' : ''">
                  {{ isFiniteNumber(s.fail_rate) ? (s.fail_rate * 100).toFixed(1) + '%' : '—' }}
                </td>
              </tr>
              <tr>
                <td style="font-weight: 500">平均端到端延迟</td>
                <td v-for="s in normalizedScores" :key="s.profile" class="mono" style="font-size: var(--font-size-base)">
                  {{ s.latency ?? '—' }}
                </td>
              </tr>
              <tr v-if="hasJudgeScores">
                <td style="font-weight: 600">大模型裁判打分 (Judge)</td>
                <td v-for="s in normalizedScores" :key="s.profile" class="mono" style="font-size: var(--font-size-base); font-weight: 700; color: var(--c-agent)">
                  {{ isFiniteNumber(s.judge) ? s.judge + ' 分' : '—' }}
                </td>
              </tr>
            </tbody>
          </table>

          <!-- 基线对比横幅 -->
          <div v-if="report.baseline" class="baseline-banner mt16">
            <div class="row">
              <span style="font-size: var(--font-size-md); font-weight: 500">基线对比：{{ report.baseline.name || `任务 #${report.baseline.task_id}` }}</span>
              <span v-if="isFiniteNumber(report.baseline.delta)" class="delta-badge" :class="report.baseline.delta >= 0 ? 'pos' : 'neg'">
                Δ {{ report.baseline.delta > 0 ? '+' : '' }}{{ (report.baseline.delta * 100).toFixed(1) }}%
              </span>
              <span v-else>差值未知</span>
            </div>
            <span v-if="isFiniteNumber(report.baseline.delta)" style="font-size: var(--font-size-sm); color: var(--text-secondary)">
              {{ report.baseline.delta >= 0
                ? `主指标 ${reportMetric} 相对基线提升 ${(report.baseline.delta * 100).toFixed(1)}pp。`
                : `主指标 ${reportMetric} 相对基线退化 ${Math.abs(report.baseline.delta * 100).toFixed(1)}pp，建议排查分歧样本。` }}
            </span>
          </div>
        </div>

        <!-- 大模型裁判细分维度 -->
        <!-- 多维度对比雷达图（有得分数据时展示，对齐原型 bm-radar） -->
        <div v-if="radarScores.length" class="panel glow mb16" style="--glow-c: var(--c-reports)">
          <div class="panel-title">多维度对比雷达图（归一化 0~1）</div>
          <RadarMetricsChart :scores="radarScores" />
        </div>
        <p v-else-if="report.scores?.length" class="report-note">部分指标缺失，不绘制会将缺失值当作零的雷达图；请以指标表为准。</p>

        <div v-if="report.judge_info" class="panel glow mb16" style="--glow-c: var(--c-reports)">
          <div class="row-between" style="margin-bottom: 8px">
            <div class="panel-title" style="margin-bottom: 0">
              <span>大模型裁判归因诊断 · {{ report.judge_info.profile_name }}</span>
            </div>
            <span v-if="hasJudgeScores" class="badge badge-succeeded">Judge 开启</span>
          </div>
          <div style="font-size: var(--font-size-md); color: var(--text-secondary); margin-bottom: 12px">
            打分准则：{{ report.judge_info.criteria }}
          </div>
          <div class="info-strip" style="line-height: 1.6; font-size: var(--font-size-md); margin-bottom: 14px">
            <b>综合诊断结论：</b> {{ report.judge_info.reasoning_summary }}
          </div>

          <div class="judge-breakdown-grid">
            <div v-for="s in report.scores" :key="s.profile" class="judge-col">
              <div style="font-weight: 600; font-size: var(--font-size-md); margin-bottom: 8px">{{ s.profile_name || s.profile }}</div>
              <div class="judge-dim-row">
                <div class="judge-dim-card">
                  <div class="judge-dim-val">{{ s.judge_breakdown?.accuracy ?? '—' }}</div>
                  <div class="judge-dim-label">准确度</div>
                </div>
                <div class="judge-dim-card">
                  <div class="judge-dim-val">{{ s.judge_breakdown?.completeness ?? '—' }}</div>
                  <div class="judge-dim-label">完整性</div>
                </div>
                <div class="judge-dim-card">
                  <div class="judge-dim-val">{{ s.judge_breakdown?.logic ?? '—' }}</div>
                  <div class="judge-dim-label">逻辑条理性</div>
                </div>
              </div>
            </div>
          </div>
        </div>

        <!-- 样本级对比与诊断 (支持全部 / 仅看差异 / 仅看失败) -->
        <div class="panel mb16">
          <div class="row-between mb16">
            <div class="panel-title" style="margin-bottom: 0">样本级输出并排对比</div>
            <div class="sample-filter-tab">
              <button :class="{ active: sampleTab === 'all' }" @click="sampleTab = 'all'">全部样本 ({{ samplesList.length }})</button>
              <button :class="{ active: sampleTab === 'diff' }" @click="sampleTab = 'diff'">仅看差异/错误 ({{ diffSamplesCount }})</button>
              <button :class="{ active: sampleTab === 'failed' }" @click="sampleTab = 'failed'">仅看失败 ({{ failedSamplesCount }})</button>
            </div>
          </div>

          <div class="sample-cards">
            <div v-for="item in filteredSamples" :key="item.row" class="sample-item">
              <div class="sample-head">
                <span class="mono sample-no">#{{ item.row }}</span>
                <span class="sample-q">{{ item.question }}</span>
                <span v-if="item.status === 'both_correct'" class="badge badge-succeeded">一致正确</span>
                <span v-else-if="item.status === 'diff_score'" class="badge badge-awaiting_case_confirm">得分分歧</span>
                <span v-else-if="item.status === 'failed'" class="badge badge-failed">请求失败</span>
              </div>

              <div class="sample-ref">
                <span class="ref-label">标准参考 (Reference):</span>
                <span>{{ item.reference }}</span>
              </div>

              <div class="sample-models-grid">
                <div class="model-pred-box" :class="{ err: item.p1?.err_code }">
                  <div class="row-between mb8">
                    <span class="mono" style="font-weight: 600; font-size: var(--font-size-sm)">{{ report.scores?.[0]?.profile_name || 'Model 1' }}</span>
                    <div class="row" style="gap: 6px">
                      <span class="mono" style="font-size: var(--font-size-xs); color: var(--text-tertiary)">{{ item.p1?.lat }}</span>
                      <span v-if="item.p1?.err_code" class="status-tag-err">{{ item.p1.err_code }}</span>
                      <span v-if="isFiniteNumber(item.p1?.score)" class="badge">得分 {{ formatScore(item.p1.score) }}</span><span v-else>得分未知</span>
                    </div>
                  </div>
                  <div class="pred-text">{{ item.p1?.pred }}</div>
                </div>

                <div v-if="item.p2" class="model-pred-box" :class="{ err: item.p2?.err_code }">
                  <div class="row-between mb8">
                    <span class="mono" style="font-weight: 600; font-size: var(--font-size-sm)">{{ report.scores?.[1]?.profile_name || 'Model 2' }}</span>
                    <div class="row" style="gap: 6px">
                      <span class="mono" style="font-size: var(--font-size-xs); color: var(--text-tertiary)">{{ item.p2?.lat }}</span>
                      <span v-if="item.p2?.err_code" class="status-tag-err">{{ item.p2.err_code }}</span>
                      <span v-if="isFiniteNumber(item.p2?.score)" class="badge">得分 {{ formatScore(item.p2.score) }}</span><span v-else>得分未知</span>
                    </div>
                  </div>
                  <div class="pred-text">{{ item.p2?.pred }}</div>
                </div>
              </div>

              <!-- 样本级 raw 展开：Judge 推理归因 + HTTP 原始请求/响应 -->
              <div v-if="hasRawPayload(item)" style="margin-top: 10px">
                <button class="link-btn" @click="toggleRaw(item.row)">{{ isRawExpanded(item.row) ? '收起 raw' : '展开 raw' }}</button>
                <div v-if="isRawExpanded(item.row)">
                  <div class="mono mt8" style="font-size: var(--font-size-xs); color: var(--text-tertiary)">Judge 裁判推理归因：</div>
                  <div style="font-size: var(--font-size-sm); color: var(--text-secondary); margin: 4px 0 8px">{{ item.judge_reason || '—' }}</div>
                  <div class="mono" style="font-size: var(--font-size-xs); color: var(--text-tertiary)">HTTP Raw Request / Response Inspector:</div>
                  <pre class="raw-box">{{ sampleRawJson(item) }}</pre>
                </div>
              </div>
            </div>
          </div>
        </div>
      </template>

      <!-- 2. RAG 报告视图 -->
      <template v-else-if="report.kind === 'rag'">
        <!-- 4 种检索模式横向对比柱状条 -->
        <div v-if="ragModes.length" class="panel glow mb16" style="--glow-c: var(--c-kb)">
          <div class="panel-title">检索模式横向对比柱状条 (K={{ reportK }})</div>
          <template v-for="grp in ragMetricGroups" :key="grp.key">
            <div class="eyebrow" style="margin: 14px 0 8px">{{ grp.label }}</div>
            <div class="rc-bars" style="margin-bottom: 0">
              <div v-for="m in ragModes" :key="m" class="rc-bar-row">
                <span class="rc-bar-label" style="width: 110px; flex-basis: 110px">{{ m }}</span>
                <span class="rc-bar-track">
                  <i :style="{ width: ragBarPct(m, grp.key), background: ragBarBg(m, grp.key) }"></i>
                </span>
                <span class="rc-bar-val" :style="isDegradedHit(m, grp.key) ? 'color: var(--accent-error); font-weight: 700' : ''">
                  {{ ragBarText(m, grp.key) }}
                </span>
              </div>
            </div>
          </template>
        </div>

        <div v-if="ragModes.length" class="panel glow mb16" style="--glow-c: var(--c-kb)">
          <div class="panel-title">RAG 多模式检索与召回指标对比 (K={{ reportK }})</div>
          <table class="ds-table">
            <thead>
              <tr>
                <th style="width: 180px">检索与回答指标</th>
                <th v-for="m in ragModes" :key="m" class="mono" :style="m === 'hybrid' ? 'color: var(--c-kb)' : ''">
                  {{ RAG_MODE_LABELS[m] || m }}
                </th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td style="font-weight: 600">Hit Rate@{{ reportK === '未知' ? 'K' : reportK }} (命中率)</td>
                <td
                  v-for="m in ragModes"
                  :key="m"
                  class="mono"
                  :class="{ 'kpi-num': m === 'hybrid' }"
                  :style="m === 'hybrid' ? 'font-size: 22px; color: var(--c-kb)' : ''"
                >
                  {{ formatScore(report.rag_scores?.[m]?.hit) }}
                </td>
              </tr>
              <tr>
                <td style="font-weight: 500">MRR (平均倒数排名)</td>
                <td v-for="m in ragModes" :key="m" class="mono" :style="m === 'hybrid' ? 'font-weight: 700' : ''">
                  {{ formatScore(report.rag_scores?.[m]?.mrr) }}
                </td>
              </tr>
              <tr>
                <td style="font-weight: 500">Recall@{{ reportK === '未知' ? 'K' : reportK }} (召回覆盖率)</td>
                <td v-for="m in ragModes" :key="m" class="mono" :style="m === 'hybrid' ? 'font-weight: 700' : ''">
                  {{ formatScore(report.rag_scores?.[m]?.recall) }}
                </td>
              </tr>
              <tr>
                <td style="font-weight: 500">答案 Contain (正确性)</td>
                <td v-for="m in ragModes" :key="m" class="mono" :style="m === 'hybrid' ? 'font-weight: 700' : ''">
                  {{ formatScore(report.rag_scores?.[m]?.contain) }}
                </td>
              </tr>
            </tbody>
          </table>

          <!-- 退化警示 -->
          <div v-if="report.degraded" class="error-strip mt16" style="border-radius: 8px">
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" style="flex-shrink: 0">
              <circle cx="12" cy="12" r="10"></circle>
              <line x1="12" y1="8" x2="12" y2="12"></line>
              <line x1="12" y1="16" x2="12.01" y2="16"></line>
            </svg>
            <div>
              <template v-if="ragDegradedDetail"><b>退化预警：</b> 相对基线版本，{{ ragDegradedDetail.mode }} 检索模式命中率指标退化了
                <b style="color: var(--accent-error)">{{ Math.abs(ragDegradedDetail.pp) }} pp</b>。
              </template>
              <template v-else><b>退化预警：</b> 报告标记存在退化，但未记录具体模式和幅度。</template>
            </div>
          </div>

          <div v-if="report.hit_note" class="mt8" style="font-size: var(--font-size-sm); color: var(--text-tertiary)">
            {{ report.hit_note }}
          </div>
        </div>
        <div v-else class="panel report-note">
          报告未保存可展示的检索模式指标。
          <p v-if="report.degraded">报告标记存在退化<template v-if="ragDegradedDetail">：{{ ragDegradedDetail.mode }}，{{ Math.abs(ragDegradedDetail.pp) }} pp</template><template v-else>，但未记录具体模式和幅度</template>。</p>
        </div>
      </template>

      <!-- 3. 压测报告视图 (M4) -->
      <template v-else-if="report.kind === 'stress'">
        <div class="panel glow mb16" style="--glow-c: var(--c-stress)">
          <div class="panel-title">压测执行汇总与 SLA 达标情况</div>
          <div class="kpi-grid mb16">
            <div class="kpi">
              <div class="kpi-num mono" style="color: var(--accent-info)">{{ report.qps_peak ?? '—' }}</div>
              <div class="kpi-label">峰值 QPS</div>
            </div>
            <div class="kpi">
              <div class="kpi-num mono">{{ report.p99 ?? '—' }}</div>
              <div class="kpi-label">P99 延迟</div>
            </div>
            <div class="kpi">
              <div class="kpi-num mono" style="color: var(--accent-success)">{{ report.error_rate ?? '—' }}</div>
              <div class="kpi-label">请求错误率</div>
            </div>
            <div class="kpi">
              <div class="kpi-num mono">{{ report.ttft ?? '—' }}</div>
              <div class="kpi-label">TTFT 首字延迟</div>
            </div>
            <div class="kpi">
              <div class="kpi-num mono">{{ report.est_cost ?? '—' }}</div>
              <div class="kpi-label">估算费用</div>
            </div>
          </div>

          <div v-if="report.sla_p99_ms != null" class="panel" style="background: var(--bg-elevated); font-size: var(--font-size-md)">
            <div class="row-between mb8">
              <span>SLA 阈值判定 (P99 ≤ {{ report.sla_p99_ms }}ms):</span>
              <span class="badge" :class="report.sla_met === true ? 'badge-succeeded' : report.sla_met === false ? 'badge-failed' : ''">
                {{ report.sla_met === true ? '✓ SLA 达标' : report.sla_met === false ? '✕ 未达标' : '判定未知' }}
              </span>
            </div>
            <div v-if="report.knee" style="font-size: var(--font-size-sm); color: var(--text-secondary)">
              拐点分析: {{ report.knee }}
            </div>
          </div>
        </div>

        <!-- 压测时序性能曲线（QPS / P99 RT / 错误率，对齐原型 stress-chart） -->
        <div v-if="stressSeries.length" class="panel glow mb16" style="--glow-c: var(--c-stress)">
          <div class="panel-title">时序性能曲线</div>
          <StressSeriesChart :series="stressSeries" />
        </div>
      </template>

      <div v-else class="panel report-note">此类型的历史报告没有专用指标视图；可导出 Markdown 查看服务端保存的指标。</div>

      <!-- 配置快照页脚 -->
      <details class="panel report-snapshot">
        <summary>运行参数快照</summary>
        <pre>{{ report.snapshot == null ? '—' : JSON.stringify(report.snapshot, null, 2) }}</pre>
      </details>
    </template>

    <!-- 加载中与加载失败空态（不保留任何默认报告对象） -->
    <div v-else-if="loading" class="empty" style="min-height: 320px">
      <div style="font-size: var(--font-size-md); color: var(--text-tertiary)">报告加载中…</div>
    </div>
    <EmptyState
      v-else
      title="报告未加载"
      description="未能从服务端获取报告数据，请检查登录态、接口地址与报告 ID 后重试。"
    >
      <template #action>
        <button class="btn btn-secondary btn-sm" @click="loadReport">重新加载</button>
      </template>
    </EmptyState>

  </div>
</template>

<script setup lang="ts">
import { ref, computed, onBeforeUnmount, onMounted, reactive, watch } from 'vue'
import { useRoute, useRouter, type LocationQuery, type LocationQueryRaw } from 'vue-router'
import { NSkeleton, useMessage } from 'naive-ui'
import { api } from '../api/http'
import type { Report, ReportListItem, RagScores, StressSeriesPoint } from '../api/types'
import KindTag from '../components/common/KindTag.vue'
import EmptyState from '../components/common/EmptyState.vue'
import RadarMetricsChart from '../components/charts/RadarMetricsChart.vue'
import StressSeriesChart from '../components/charts/StressSeriesChart.vue'
import { formatDateTime } from '../utils/format'
import { getErrorMessage } from '../utils/error'
import { useTopbar } from '../composables/useTopbar'
import { useScrollReveal } from '../composables/useScrollTimeline'

const pageRef = ref<HTMLElement | null>(null)
useScrollReveal(pageRef, '.panel')

const route = useRoute()
const router = useRouter()
const message = useMessage()

// /reports 列表路由与 /reports/:id 详情路由复用本组件。
const reportId = computed(() => (route.params.id as string) || '')
// 报告数据仅来自服务端 / Mock 夹具，加载失败时保持 null 并展示空态
const report = ref<Report | null>(null)
const { inAppShell } = useTopbar(() => (reportId.value ? (report.value?.title || '历史报告') : '历史报告'))
const loading = ref(true)
const loadError = ref(false)
const reportItems = ref<ReportListItem[]>([])
const reportTotal = ref(0)
const reportPageSize = 20
type ReportFilters = { kind: string; taskId: string }

/** 路由重建页面时恢复已提交条件，不把未提交输入当成查询条件。 */
function reportStateFromQuery(query: LocationQuery): { filters: ReportFilters; page: number } {
  const kind = typeof query.kind === 'string' && ['benchmark', 'rag', 'stress', 'testcase'].includes(query.kind) ? query.kind : ''
  const taskId = typeof query.task_id === 'string' ? query.task_id.trim() : ''
  const value = typeof query.page === 'string' && /^[1-9]\d*$/.test(query.page) ? Number(query.page) : 1
  const page = Number.isSafeInteger(value) && Number.isSafeInteger((value - 1) * reportPageSize) ? value : 1
  return { filters: { kind, taskId }, page }
}

/** 仅传递列表上下文及开发数据模式，不把分享令牌带到其他页面。 */
function reportListQuery(filters: ReportFilters, page: number): LocationQueryRaw {
  const query: LocationQueryRaw = {}
  if (route.query.data === 'mock' || route.query.data === 'live') query.data = route.query.data
  if (filters.kind) query.kind = filters.kind
  if (filters.taskId) query.task_id = filters.taskId
  if (page > 1) query.page = String(page)
  return query
}

const initialReportState = reportStateFromQuery(route.query)
const reportPage = ref(initialReportState.page)
const reportDraft = reactive<ReportFilters>({ ...initialReportState.filters })
const reportApplied = ref<ReportFilters>({ ...initialReportState.filters })
const reportListSummary = computed(() => loadError.value ? '列表暂不可用' : loading.value ? '正在读取当前条件' : `共 ${reportTotal.value} 份报告 · 每页 ${reportPageSize} 份`)
const isRetiredKind = (kind: string) => ['benchmark', 'rag', 'stress'].includes(kind)
const reportLocation = (id: string) => ({ path: `/reports/${encodeURIComponent(id)}`, query: reportListQuery(reportApplied.value, reportPage.value) })
const reportListLocation = computed(() => {
  const state = reportStateFromQuery(route.query)
  return { path: '/reports', query: reportListQuery(state.filters, state.page) }
})
const isFiniteNumber = (value: unknown): value is number => typeof value === 'number' && Number.isFinite(value)
const reportMetric = computed(() => {
  const metric = report.value?.metric ?? report.value?.snapshot?.metric
  return typeof metric === 'string' && metric.trim() ? metric : '未知'
})
let reportRequestId = 0
let reportAlive = true

// 兼容 Worker 实际输出（score/latency_ms_avg）与旧 seed 字段（contain/latency）：
// Worker 写主指标均值到 score，前端指标表按 contain 展示，此处归一化
const normalizedScores = computed(() =>
  (report.value?.scores || []).map((s) => ({
    ...s,
    contain: s.score ?? s.contain,
    latency: s.latency_ms_avg ?? s.latency,
  })),
)
// 雷达组件将缺失值默认为 0；仅当所有模型四维数据均真实存在时展示。
const radarScores = computed(() => {
  const rows = normalizedScores.value
  const validLatency = (value: unknown) => typeof value === 'number' ? Number.isFinite(value) && value >= 0
    : typeof value === 'string' && /^\d+(?:\.\d+)?(?:ms|s)$/.test(value)
  return rows.length && rows.every(row => isFiniteNumber(row.contain) && row.contain >= 0 && row.contain <= 1
    && isFiniteNumber(row.fail_rate) && row.fail_rate >= 0 && row.fail_rate <= 1
    && isFiniteNumber(row.judge) && row.judge >= 0 && row.judge <= 5 && validLatency(row.latency)) ? rows : []
})

const sampleTab = ref<'all' | 'diff' | 'failed'>('all')
// 压测时序数据：优先取报告内嵌 series，缺失时回退调 stress-series 接口补齐
const stressSeries = ref<StressSeriesPoint[]>([])

// 样本明细完全取自报告数据，缺失时为空列表（不再内置演示样本）
const samplesList = computed(() => report.value?.sample_items || [])

const diffSamplesCount = computed(() => samplesList.value.filter((x: any) => x.status === 'diff_score' || x.status === 'failed').length)
const failedSamplesCount = computed(() => samplesList.value.filter((x: any) => x.status === 'failed').length)

const filteredSamples = computed(() => {
  if (sampleTab.value === 'diff') return samplesList.value.filter((x: any) => x.status === 'diff_score' || x.status === 'failed')
  if (sampleTab.value === 'failed') return samplesList.value.filter((x: any) => x.status === 'failed')
  return samplesList.value
})

// 任一协议档存在 Judge 打分时，裁判专区标题右侧展示「Judge 开启」徽章
const hasJudgeScores = computed(() => !!report.value?.scores?.some((s) => isFiniteNumber(s.judge)))

// RAG 检索模式中文标签（表头展示用）
const RAG_MODE_LABELS: Record<string, string> = {
  naive: 'Naive (传统分块)',
  local: 'Local (局部关系)',
  global: 'Global (全局摘要)',
  hybrid: 'Hybrid (混合图谱)',
}

// RAG 模式专属配色（对齐原型 report.html：naive 灰 / local 靛 / global 青 / hybrid 蓝）
const RAG_MODE_COLORS: Record<string, string> = {
  naive: '#9CA3AF',
  local: '#4F46E5',
  global: '#0E7490',
  hybrid: '#1D4ED8',
}

type RagMetricKey = 'hit' | 'mrr' | 'recall' | 'contain'

// 只展示历史报告实际记录的模式与 K，不把默认配置冒充历史事实。
const ragModes = computed<Array<'naive' | 'local' | 'global' | 'hybrid'>>(() =>
  report.value?.modes?.length ? report.value.modes : (['naive', 'local', 'global', 'hybrid'] as const)
    .filter(mode => report.value?.rag_scores?.[mode] != null),
)
const reportK = computed(() => Number.isInteger(report.value?.k) && (report.value?.k ?? 0) > 0 ? String(report.value?.k) : '未知')
const ragDegradedDetail = computed(() => {
  const value = report.value?.degraded
  return value && typeof value === 'object' && typeof value.mode === 'string' && isFiniteNumber(value.pp) ? value : null
})

// 柱状条按 4 个指标分组渲染
const ragMetricGroups = computed<Array<{ key: RagMetricKey; label: string }>>(() => {
  const suffix = reportK.value === '未知' ? '@K' : `@${reportK.value}`
  return [
    { key: 'hit', label: `Hit Rate${suffix}` },
    { key: 'mrr', label: 'MRR (平均倒数排名)' },
    { key: 'recall', label: `Recall${suffix}` },
    { key: 'contain', label: '答案规则分 contain' },
  ]
})

// 读取某模式某指标得分，缺失返回 undefined 由调用方降级为「—」
function ragModeScore(mode: string, metric: RagMetricKey): number | undefined {
  return report.value?.rag_scores?.[mode as keyof RagScores]?.[metric]
}

// 退化标红仅作用于 Hit Rate 组内 degraded.mode 指定的模式（对齐原型口径）
function isDegradedHit(mode: string, metric: RagMetricKey): boolean {
  return metric === 'hit' && ragDegradedDetail.value?.mode === mode
}

function ragBarPct(mode: string, metric: RagMetricKey): string {
  const v = ragModeScore(mode, metric)
  return `${Math.round((v ?? 0) * 100)}%`
}

function ragBarBg(mode: string, metric: RagMetricKey): string {
  return isDegradedHit(mode, metric) ? 'var(--accent-error)' : RAG_MODE_COLORS[mode] || 'var(--c-datasets)'
}

function ragBarText(mode: string, metric: RagMetricKey): string {
  const v = ragModeScore(mode, metric)
  return formatScore(v)
}

// 已展开 raw 的样本行号集合（用新 Set 赋值保证响应式触发）
const expandedRawRows = ref<Set<number>>(new Set())

function toggleRaw(row: number) {
  const next = new Set(expandedRawRows.value)
  if (next.has(row)) next.delete(row)
  else next.add(row)
  expandedRawRows.value = next
}

function isRawExpanded(row: number): boolean {
  return expandedRawRows.value.has(row)
}

// 样本存在裁判归因或任一模型输出时才展示「展开 raw」入口
function hasRawPayload(item: any): boolean {
  return !!(item.judge_reason || item.p1 || item.p2)
}

// 拼装样本级 raw request/response JSON（字段对齐原型 Inspector）
function sampleRawJson(item: any): string {
  const scores = report.value?.scores || []
  return JSON.stringify(
    {
      sample_row: item.row,
      p1_model: scores[0]?.profile_name || scores[0]?.profile,
      p1_latency_ms: item.p1?.lat,
      p1_raw_response: item.p1?.pred,
      p2_model: scores[1]?.profile_name || scores[1]?.profile,
      p2_latency_ms: item.p2?.lat,
      p2_raw_response: item.p2?.pred,
    },
    null,
    2,
  )
}

function formatScore(val?: number | null) {
  if (typeof val !== 'number' || !Number.isFinite(val)) return '—'
  return val.toFixed(2)
}

async function loadReport() {
  const requestId = ++reportRequestId
  const id = reportId.value
  loading.value = true
  loadError.value = false
  report.value = null
  stressSeries.value = []
  try {
    if (!id) {
      const result = await api.reports.list({ offset: (reportPage.value - 1) * reportPageSize, limit: reportPageSize,
        kind: reportApplied.value.kind || undefined, task_id: reportApplied.value.taskId || undefined })
      if (!reportAlive || requestId !== reportRequestId) return
      if (!Array.isArray(result.items) || !Number.isInteger(result.total) || result.total < 0) throw new Error('报告列表返回格式异常')
      const lastPage = Math.max(1, Math.ceil(result.total / reportPageSize))
      if (reportPage.value > lastPage) {
        reportPage.value = lastPage
        syncReportListUrl()
        void loadReport()
        return
      }
      reportItems.value = result.items
      reportTotal.value = result.total
      return
    }
    const loaded = await api.reports.get(id)
    if (!reportAlive || requestId !== reportRequestId) return
    report.value = loaded
    // 压测报告：报告内嵌 series 缺失时，额外拉取 stress-series 时序接口（对齐原型 live 行为）
    if (loaded.kind === 'stress') {
      if (loaded.series?.length) {
        stressSeries.value = loaded.series
      } else if (loaded.task_id) {
        try {
          const res = await api.tasks.getStressSeries(loaded.task_id)
          if (!reportAlive || requestId !== reportRequestId) return
          // 契约字段为 points；mock 与早期实现使用 series，两者兼容读取
          stressSeries.value = res?.points || res?.series || []
        } catch {
          if (!reportAlive || requestId !== reportRequestId) return
          // 时序接口失败不阻断报告主体展示
          stressSeries.value = []
        }
      }
    }
  } catch (err: unknown) {
    if (!reportAlive || requestId !== reportRequestId) return
    report.value = null
    reportItems.value = []
    reportTotal.value = 0
    loadError.value = true
    message.error(getErrorMessage(err, '加载报告失败'))
  } finally {
    if (reportAlive && requestId === reportRequestId) loading.value = false
  }
}

function syncReportListUrl() {
  if (!reportId.value) void router.replace({ path: '/reports', query: reportListQuery(reportApplied.value, reportPage.value) })
}

function restoreReportListState() {
  const state = reportStateFromQuery(route.query)
  reportPage.value = state.page
  Object.assign(reportDraft, state.filters)
  reportApplied.value = { ...state.filters }
}

/** 历史报告按服务端分页读取，避免只显示默认的前 20 条。 */
function changeReportPage(delta: number) {
  reportPage.value = Math.max(1, Math.min(reportPage.value + delta, Math.max(1, Math.ceil(reportTotal.value / reportPageSize))))
  syncReportListUrl()
  void loadReport()
}

/** 筛选先提交快照；未提交的输入不会影响翻页或刷新。 */
function applyReportFilters() {
  reportApplied.value = { kind: reportDraft.kind, taskId: reportDraft.taskId.trim() }
  reportPage.value = 1
  syncReportListUrl()
  void loadReport()
}

function resetReportFilters() {
  reportDraft.kind = ''
  reportDraft.taskId = ''
  applyReportFilters()
}

// 导出 Markdown：内容由服务端（GET /api/reports/{id}?fmt=md）或 Mock 夹具生成，前端仅触发 Blob 下载
async function handleExportMd() {
  const id = reportId.value
  const requestId = reportRequestId
  try {
    const md = await api.reports.get(id, 'md')
    // 切换报告后，旧请求的内容和提示都不再属于当前页面。
    if (!reportAlive || id !== reportId.value || requestId !== reportRequestId) return
    const blob = new Blob([md], { type: 'text/markdown' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `Report-${id}.md`
    a.click()
    URL.revokeObjectURL(url)
    message.success('Markdown 报告已导出')
  } catch (err: unknown) {
    if (!reportAlive || id !== reportId.value || requestId !== reportRequestId) return
    message.error(getErrorMessage(err, '导出失败'))
  }
}

function handleInterpret() {
  router.push({
    path: '/agent',
    query: { report_id: reportId.value },
  })
}

onMounted(loadReport)
// 同组件内切换报告（如先评后压横幅互跳）时按新 id 重新加载
watch(reportId, (id, previousId) => {
  if (!id && previousId) restoreReportListState()
  void loadReport()
})
watch(() => [route.query.kind, route.query.task_id, route.query.page], () => {
  if (reportId.value) return
  const state = reportStateFromQuery(route.query)
  if (state.page === reportPage.value && state.filters.kind === reportApplied.value.kind && state.filters.taskId === reportApplied.value.taskId) return
  restoreReportListState()
  void loadReport()
})
watch(() => route.query.share, () => { if (reportId.value) void loadReport() })
onBeforeUnmount(() => { reportAlive = false; reportRequestId++ })
</script>

<style scoped>
.report-page {
  --font-size-xs: 1rem;
  --font-size-sm: 1rem;
  --font-size-md: 1rem;
  display: flex;
  flex-direction: column;
  gap: 16px;
  min-width: 0;
  font-size: 16px;
}

.report-head, .report-detail-head, .report-results-title {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 16px;
  flex-wrap: wrap;
}
.report-head h1, .report-detail-head h1 { margin: 0; font-size: 24px; overflow-wrap: anywhere; }
.report-head p, .report-results-title p, .report-filter-panel > p { margin: 6px 0 0; color: var(--text-secondary); line-height: 1.5; }
.report-scope { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; padding: 12px 16px; border: 1px solid var(--border); border-radius: 12px; background: var(--bg-elevated); }
.report-scope span, .report-filter-badge, .report-type > span:not(.kind-tag) { border: 1px solid var(--border); border-radius: 6px; padding: 3px 8px; font-size: 16px; }
.report-scope p { margin: 0; color: var(--text-secondary); line-height: 1.5; }
.report-filter-panel { padding: 16px; }.report-filter { display: flex; align-items: flex-end; gap: 12px; flex-wrap: wrap; }
.report-filter label { display: grid; gap: 6px; min-width: 200px; flex: 1; color: var(--text-secondary); }
.report-filter input, .report-filter select { height: 42px; border: 1px solid var(--border); border-radius: 8px; padding: 8px 10px; color: var(--text-primary); background: var(--bg-main); font: inherit; }
.report-filter input:focus-visible, .report-filter select:focus-visible, .report-list-item:focus-visible, .report-back:focus-visible { outline: 2px solid var(--accent-ai); outline-offset: 2px; }
.report-filter-actions { display: flex; gap: 8px; }.report-results-title h2 { margin: 0; font-size: 19px; }
.report-list {
  padding: 0;
}
.report-list-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 16px 18px;
  color: var(--text-primary);
  text-decoration: none;
  border-bottom: 1px solid var(--border-subtle);
}
.report-list-item:last-child {
  border-bottom: 0;
}
.report-list-item:hover {
  background: var(--bg-elevated);
}
.report-list-main { min-width: 0; display: grid; gap: 8px; }.report-list-title { font-size: 17px; overflow-wrap: anywhere; }
.report-type { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }.report-type :deep(.kind-tag) { font-size: 16px; }
.report-list-meta { display: flex; gap: 8px 24px; flex-wrap: wrap; color: var(--text-secondary); overflow-wrap: anywhere; }
.report-open { flex-shrink: 0; }.report-pager { gap: 12px; flex-wrap: wrap; }
.report-detail-head { padding-bottom: 16px; border-bottom: 1px solid var(--border-subtle); }.report-detail-head > div:first-child { min-width: 0; display: grid; gap: 10px; }.report-back { color: var(--text-secondary); }.report-detail-meta { color: var(--text-secondary); line-height: 1.5; overflow-wrap: anywhere; }.report-detail-actions { flex-wrap: wrap; }
.report-snapshot summary { cursor: pointer; font-weight: 600; }.report-snapshot pre { white-space: pre-wrap; overflow-wrap: anywhere; font: inherit; line-height: 1.6; color: var(--text-secondary); }.report-note { padding: 14px 16px; color: var(--text-secondary); line-height: 1.6; }
.report-page :deep(.small), .report-page :deep(.ds-table th), .report-page :deep(.ds-table td) { font-size: 16px; }

.cascade-banner {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 12px 16px;
  border-radius: 12px;
  background: rgba(14, 116, 144, 0.08);
  border: 1px solid rgba(14, 116, 144, 0.25);
  margin-bottom: 8px;
}

.baseline-banner {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 10px 14px;
  border-radius: 10px;
  background: rgba(99, 102, 241, 0.08);
  border: 1px solid rgba(99, 102, 241, 0.22);
}
.delta-badge {
  font-family: var(--font-mono);
  font-weight: 700;
  font-size: var(--font-size-sm);
  padding: 2px 8px;
  border-radius: 6px;
}
.delta-badge.pos {
  background: rgba(16, 185, 129, 0.15);
  color: var(--accent-success);
}
.delta-badge.neg {
  background: rgba(239, 68, 68, 0.15);
  color: var(--accent-error);
}

.judge-breakdown-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 16px;
}
.judge-col {
  padding: 12px;
  background: var(--bg-elevated);
  border-radius: 10px;
  border: 1px solid var(--border-subtle);
}
.judge-dim-row {
  display: grid;
  /* 维度数量随报告变化：按最小宽度自适应，不锁死等宽三列。 */
  grid-template-columns: repeat(auto-fit, minmax(112px, 1fr));
  gap: 8px;
}
.judge-dim-card {
  padding: 8px 10px;
  border-radius: 8px;
  background: var(--bg-main);
  border: 1px solid var(--border-subtle);
  text-align: center;
}
.judge-dim-val {
  font-family: var(--font-mono);
  font-size: var(--font-size-base);
  font-weight: 700;
  color: var(--c-agent);
}
.judge-dim-label {
  font-size: var(--font-size-xs);
  color: var(--text-secondary);
  margin-top: 2px;
}

.sample-filter-tab {
  display: inline-flex;
  border: 1px solid var(--border-subtle);
  border-radius: 8px;
  padding: 2px;
  background: var(--bg-elevated);
}
.sample-filter-tab button {
  border: 0;
  background: transparent;
  padding: 4px 12px;
  font-size: var(--font-size-sm);
  border-radius: 6px;
  cursor: pointer;
  color: var(--text-secondary);
}
.sample-filter-tab button.active {
  background: var(--text-primary);
  color: var(--bg-main);
  font-weight: 600;
}

.sample-cards {
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.sample-item {
  border: 1px solid var(--border-subtle);
  border-radius: 12px;
  padding: 14px 16px;
  background: var(--bg-main);
}
.sample-head {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 8px;
}
.sample-no {
  font-size: var(--font-size-sm);
  font-weight: 700;
  color: var(--c-datasets);
}
.sample-q {
  font-size: var(--font-size-base);
  font-weight: 600;
  flex: 1;
}

.sample-ref {
  font-size: var(--font-size-sm);
  color: var(--text-secondary);
  margin-bottom: 12px;
  background: var(--bg-elevated);
  padding: 6px 10px;
  border-radius: 6px;
}
.ref-label {
  font-weight: 600;
  margin-right: 6px;
  color: var(--text-primary);
}

.sample-models-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px;
}
.model-pred-box {
  border: 1px solid var(--border-subtle);
  border-radius: 8px;
  padding: 10px 12px;
  background: var(--bg-elevated);
}
.model-pred-box.err {
  border-color: rgba(239, 68, 68, 0.35);
  background: rgba(239, 68, 68, 0.04);
}
.pred-text {
  font-size: var(--font-size-md);
  line-height: 1.5;
  color: var(--text-primary);
}

/* 样本失败行的错误码徽标（mono 字体、红底浅字，对齐原型 .status-tag-err） */
.status-tag-err {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 2px 6px;
  border-radius: 4px;
  font-size: var(--font-size-xs);
  font-weight: 700;
  font-family: var(--font-mono);
  background: rgba(239, 68, 68, 0.12);
  color: var(--accent-error);
  border: 1px solid rgba(239, 68, 68, 0.3);
}

/* 样本 raw 展开区：深色 JSON 查看器（对齐原型 .raw-box） */
.raw-box {
  background: #0f172a;
  color: #e2e8f0;
  border-radius: 8px;
  padding: 10px 12px;
  font-family: var(--font-mono);
  font-size: var(--font-size-xs);
  line-height: 1.6;
  max-height: 180px;
  overflow-y: auto;
  margin-top: 6px;
  white-space: pre-wrap;
  word-break: break-all;
}

/* RAG 检索模式对比柱状条：原全局 base.css 规则随视觉重构迁入组件 scoped 样式。 */
.rc-bars { display: flex; flex-direction: column; gap: 8px; margin: 2px 0 14px; }
.rc-bar-row { display: flex; align-items: center; gap: 10px; }
.rc-bar-label { width: 132px; flex: 0 0 132px; font-size: var(--font-size-sm); color: var(--text-secondary); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.rc-bar-track { flex: 1; height: 8px; border-radius: 999px; background: var(--bg-elevated); overflow: hidden; }
.rc-bar-track > i { display: block; height: 100%; border-radius: 999px; background: var(--c-datasets, var(--accent-ai)); animation: bar-grow .5s cubic-bezier(.2, .9, .3, 1) both; }
@keyframes bar-grow { from { width: 0; } }
.rc-bar-val { width: 42px; flex: 0 0 42px; text-align: right; font-family: var(--font-mono); font-variant-numeric: tabular-nums; font-size: var(--font-size-sm); }

/* 移动端：并排对比栅格折为单列 */
@media (max-width: 700px) {
  .report-list-item { align-items: flex-start; flex-direction: column; }
  .report-filter label { min-width: 100%; }
  .report-detail-actions { width: 100%; }
  .cascade-banner, .baseline-banner, .row-between:has(.sample-filter-tab) { flex-wrap: wrap; }
  .sample-filter-tab { flex-wrap: wrap; max-width: 100%; }
  .sample-head { flex-wrap: wrap; }
  .sample-q, .model-pred-box { min-width: 0; overflow-wrap: anywhere; }
  .judge-breakdown-grid,
  .sample-models-grid {
    grid-template-columns: 1fr;
  }
}
</style>
