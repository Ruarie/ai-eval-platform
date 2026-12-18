/**
 * 用例工作台（api.cases）的 mock 实现。
 *
 * 背景：`api/http.ts` 的 cases 命名空间有 26 处 `if (getDataMode() === 'mock')` 分支、
 * 221 行（占该命名空间 55%），与真实请求路径交错。改接口时需要同时推理两条路径。
 * 这里把 mock 实现单独成文件，让 live 路径只剩真实请求。
 *
 * 依赖通过工厂参数传入而不直接 import：http.ts 需要本模块提供 mock 实现，本模块
 * 又需要 http.ts 的 ApiError 与 mockStore，直接 import 会形成循环依赖。
 *
 * 契约由 tests/casesMock.test.mjs 的 40 项测试锁定：错误码与状态码、修订号并发校验、
 * createSetFromCandidates 与 importExcelAsNew 的内部调用顺序。
 */

import type {
  CaseCompareInput,
  CaseCompareResult,
  CaseCompareSourceResult,
  CaseCoverageResult,
  CaseFolder,
  CaseGenerateInput,
  CaseGenerateResult,
  CaseImportResult,
  CaseSet,
  ColumnSchemaItem,
  GenerationRecord,
  Task,
  TestCase,
  TestCaseInput,
} from '../types.ts'
import { ErrorCode } from '../types.ts'

/** mock 分支用到的共享状态；由 http.ts 传入，本模块不持有。 */
export interface CasesMockStore {
  caseSets: CaseSet[]
  cases: TestCase[]
  tasks: Task[]
}

/** 与 http.ts 的 ApiError 同构；通过参数传入以避免循环依赖。 */
export interface ApiErrorLike {
  new (message: string, code?: ErrorCode, status?: number): Error
}

export interface CasesMockDeps {
  store: CasesMockStore
  ApiError: ApiErrorLike
}

function parseMockRequirements(source: string): Array<{ id: string; title: string; evidence: string; start: number; end: number }> {
  const rows: Array<{ id: string; title: string; evidence: string; start: number; end: number }> = []
  for (const match of source.matchAll(/^((?:FR|NFR|BR|SR)[-_]?\d+)\s+(.+)$/gim)) {
    const evidence = match[0].trimEnd()
    const start = match.index || 0
    rows.push({
      id: match[1].toUpperCase().replace('_', '-'),
      title: match[2].trim().slice(0, 300),
      evidence,
      start,
      end: start + evidence.length,
    })
    if (rows.length >= 80) break
  }
  return rows
}

/**
 * 构造 cases 的 mock 实现。
 *
 * 返回对象保留与原实现相同的方法互调关系：createSetFromCandidates 调用
 * createSet，importExcelAsNew 依次调用 createSet 与 importExcel——这些依赖
 * `this` 绑定，调用方必须以 `mock.method()` 形式使用。
 */
export function createCasesMock({ store, ApiError }: CasesMockDeps) {
  const mock = {
    generationRecords(params: { kind?: string; status?: string; q?: string; offset?: number; limit?: number } = {}): { items: GenerationRecord[]; total: number } {
      const rows: GenerationRecord[] = store.tasks.filter(task => task.kind === 'testcase').map<GenerationRecord>(task => ({
        id: task.id, source: 'task', kind: 'generate', status: task.status,
        created_at: task.created_at, started_at: null, finished_at: null,
        creator_id: task.creator_id || task.created_by || '', creator_name: task.creator_name || task.creator || null,
        case_set_id: store.caseSets.find(set => set.task_id === task.id)?.id || null,
        case_set_name: store.caseSets.find(set => set.task_id === task.id)?.name || null,
        case_set_status: store.caseSets.find(set => set.task_id === task.id)?.status || null,
        progress: task.progress || null,
        error: task.status === 'failed' ? { code: task.result?.error_code || 'INTERNAL', message: task.result?.error_message || '示例生成失败' } : null,
        can_cancel: false, can_retry: false, has_result: store.caseSets.some(set => set.task_id === task.id),
      })).filter(row => (!params.kind || row.kind === params.kind) && (!params.status || row.status === params.status)
        && (!params.q || `${row.id} ${row.creator_name || ''} ${row.case_set_name || ''}`.toLowerCase().includes(params.q.toLowerCase())))
        .sort((a, b) => b.created_at.localeCompare(a.created_at) || a.id.localeCompare(b.id))
      return { items: rows.slice(params.offset || 0, (params.offset || 0) + (params.limit || 50)), total: rows.length }
    },

    listSets(params: { page: number; page_size: number; q?: string }): { items: CaseSet[]; total: number } {
      const q = (params.q || '').toLowerCase()
      const rows = store.caseSets.filter(set => set.name.toLowerCase().includes(q))
      const start = (params.page - 1) * params.page_size
      return { items: rows.slice(start, start + params.page_size), total: rows.length }
    },

    getSet(id: string): CaseSet {
      const cs = store.caseSets.find((x) => x.id === id)
      if (!cs) throw new ApiError('用例集不存在', ErrorCode.NOT_FOUND, 404)
      return { ...cs, cases: store.cases }
    },

    createSet(payload: { name: string; folder_id?: string | null }): CaseSet {
      const item: CaseSet = {
        id: 'cs-' + Date.now(),
        task_id: '',
        name: payload.name,
        status: 'generated',
        revision: 0,
        generated_count: 0,
        confirmed_count: 0,
        folder_id: payload.folder_id || null,
        expires_in_h: 72,
        checks: [],
        cases: [],
        created_at: new Date().toISOString(),
      }
      store.caseSets.unshift(item)
      return item
    },

    async createSetFromCandidates(payload: { name: string; folder_id?: string | null; cases: TestCaseInput[]; source_job_id?: string; save_intent_id?: string }): Promise<CaseSet & { cases: TestCase[] }> {
      const created = await this.createSet({ name: payload.name, folder_id: payload.folder_id })
      const cases = payload.cases.map((item, index) => ({ ...item, id: `c-${Date.now()}-${index}` })) as TestCase[]
      store.cases = cases
      created.revision = 1
      created.generated_count = cases.length
      created.cases = cases
      return { ...created, cases }
    },

    getAdoptionIntent(): never {
      throw new ApiError('未找到保存回执', ErrorCode.NOT_FOUND, 404)
    },

    updateSet(id: string, payload: { name?: string; folder_id?: string | null; column_schema?: Array<{ key: string; name: string; type?: string; sort_order?: number }>; expected_revision?: number }): CaseSet {
      const cs = store.caseSets.find((x) => x.id === id)
      if (!cs) throw new ApiError('用例集不存在', ErrorCode.NOT_FOUND, 404)
      if (payload.name) cs.name = payload.name
      if (payload.folder_id !== undefined) cs.folder_id = payload.folder_id
      if (payload.column_schema) (cs as CaseSet & Record<string, unknown>).column_schema = payload.column_schema
      return cs
    },

    saveCases(id: string, cases: TestCaseInput[], expectedRevision: number, columnSchema: ColumnSchemaItem[]): { items: TestCase[]; revision: number; checks?: CaseSet['checks'] } {
      const cs = store.caseSets.find((x) => x.id === id)
      if (!cs) throw new ApiError('用例集不存在', ErrorCode.NOT_FOUND, 404)
      if (cs.revision !== expectedRevision) throw new ApiError('用例已由其他操作更新，请刷新后再保存', ErrorCode.CONCURRENCY, 409)
      const saved = cases.map((item, index) => ({ ...item, id: item.id || `c-${Date.now()}-${index}` })) as TestCase[]
      store.cases = saved
      cs.column_schema = columnSchema
      cs.revision++
      return { items: saved, revision: cs.revision, checks: cs.checks }
    },

    generateCases(_payload: CaseGenerateInput & { source_doc_id?: string }): CaseGenerateResult {
      const requirements = parseMockRequirements(_payload.source_text.slice(0, 20_000))
      const items: TestCase[] = requirements.slice(0, _payload.max_count).map((requirement, index) => {
        const text = `${requirement.id} ${requirement.title}`
        const strategy: TestCase['strategy'] = /失败|拒绝|错误|异常|不得|不可|403/.test(text)
          ? '反向'
          : /最多|不超过|至少|\d+\s*(?:元|天|小时|次|条)/.test(text)
            ? '边界'
            : /状态|变为|过期|取消|撤回|恢复|重试|升级/.test(text)
              ? '状态迁移'
              : '正向'
        return {
          id: `c-ai-${Date.now()}-${index}`,
          strategy,
          priority: requirement.id.startsWith('NFR') ? 'FHX' : 'HX',
          module: requirement.id,
          feature_point: requirement.title.slice(0, 60),
          name: `${requirement.id} ${requirement.title.slice(0, 80)}`,
          precondition: '需求来源已解析，测试环境可用',
          steps: `按 ${requirement.id} 准备数据并执行对应业务操作`,
          expected: /失败|拒绝|错误|异常|不得|不可|403/.test(text)
            ? '系统拒绝该操作并返回明确错误或权限提示'
            : '系统完成操作，状态与返回结果符合需求描述',
        }
      })
      return {
        items: items.length ? items : [{
          id: 'c-ai-' + Date.now(),
          strategy: '反向',
          priority: 'FHX',
          module: '通用',
          name: 'AI 候选：异常输入校验',
          expected: '系统拒绝无效输入并返回明确错误信息',
          precondition: '服务已就绪',
        }],
        checks: [],
        sourceTruncated: false,
        dropped: { dropped_unknown_strategy: 0, dropped_over_quota: 0 },
      }
    },

    prepareCompareSource(payload: { source_text?: string; source_doc_id?: string }): CaseCompareSourceResult {
      if (!payload.source_text?.trim()) throw new ApiError('演示模式请粘贴需求文本，不读取真实附件', ErrorCode.VALIDATION)
      const source = payload.source_text.slice(0, 20000)
      return {
        source_text: source,
        source_sha256: '0'.repeat(64),
        source_truncated: payload.source_text.length > 20000,
        requirements: parseMockRequirements(source),
        requirements_truncated: false,
      }
    },

    compareCases(payload: CaseCompareInput): CaseCompareResult {
      const sample = (name: string, feature: string): TestCase => ({
        id: 'c-cmp-' + name,
        strategy: '正向',
        priority: 'HX',
        module: '通用',
        name,
        feature_point: feature,
        expected: '系统展示成功提示并跳转首页',
        precondition: '服务已就绪',
        steps: '1. 提交表单\n2. 核对结果',
      })
      const run = (id: string, name: string, feature: string) => ({
        profile_id: id,
        profile_name: name,
        model: name,
        ok: true,
        error: null,
        elapsed_ms: 20,
        items: [sample(name, feature)],
        checks: [],
        dropped: { dropped_unknown_strategy: 0, dropped_over_quota: 0 },
        usage: { prompt_tokens: 0, completion_tokens: 0, total_tokens: 0 },
      })
      return {
        sourceTruncated: false,
        snapshot: { source_text: payload.source_text, source_sha256: payload.source_sha256 || '0'.repeat(64),
          source_truncated: false, confirmed_requirements: payload.confirmed_requirements || [],
          strategy_weights: { ...payload.strategy_weights }, max_count: payload.max_count, prompt_version: 'mock-example' },
        runs: [run(payload.profile_ids[0], '模型 A', '登录成功'), run(payload.profile_ids[1], '模型 B', '登录失败提示')],
        comparison: {
          winner: 'tie',
          summary: '示例模式：两个模型本轮结构分接近。共同功能点 0 个，模型 A 独有 1 个，模型 B 独有 1 个。',
          scores: [
            { side: 'a', score: 80, grade: 'B', case_count: 1, dimensions: { complete: 0.8, actionable: 1, strategy: 0.6, review: 0 }, issues: [] },
            { side: 'b', score: 80, grade: 'B', case_count: 1, dimensions: { complete: 0.8, actionable: 1, strategy: 0.6, review: 0 }, issues: [] },
          ],
          shared_points: [],
          only_a: ['登录成功'],
          only_b: ['登录失败提示'],
        },
      }
    },

    reviewSet(): {
      verdict: 'pass' | 'needs_fix' | 'reject'
      score: number
      dimensions: Record<string, { score: number; note: string }>
      issues: Array<{ case: string; type: string; detail: string; fix: string }>
      summary: string
      case_count: number
      reviewed_at: string
      source_truncated: boolean
      revision: number
    } {
      return {
        verdict: 'needs_fix',
        score: 72,
        dimensions: {
          coverage: { score: 70, note: '示例模式：报告与运营模块覆盖偏少' },
          executability: { score: 82, note: '多数预期可判定' },
          dedup: { score: 88, note: '未发现明显重复' },
          distribution: { score: 60, note: '边界用例偏少' },
        },
        issues: [
          { case: '示例用例', type: 'distribution', detail: '示例模式：边界用例占比低于 20%', fix: '补充边界值用例' },
        ],
        summary: '示例模式返回的评审结果，不代表真实模型输出。',
        case_count: 0,
        reviewed_at: new Date().toISOString(),
        source_truncated: false,
        revision: 0,
      }
    },

    checkCoverage(payload: {
      source_text: string
      source_doc_id?: string
      cases: Array<{ name: string; strategy?: string; module?: string; feature_point?: string }>
    }): CaseCoverageResult {
      return { uncovered: [], notes: '示例模式：未执行真实覆盖检查', sourceTruncated: false, caseCount: payload.cases.length }
    },

    aiFillCases(_id: string, payload: { case_ids: string[]; instruction?: string; fields?: string[] }): Array<Partial<TestCase> & { id: string }> {
      return payload.case_ids.map(cid => ({
        id: cid,
        expected: '系统返回正确的业务结果与明确提示信息',
        precondition: '前置服务已启动，测试数据已插桩',
        test_type: '自动化回归',
      }))
    },

    confirmSet(id: string, payload: { ok: boolean; expected_revision: number; p0_waiver_reason?: string }): void {
      const cs = store.caseSets.find((x) => x.id === id)
      if (cs) {
        if (cs.revision !== payload.expected_revision) throw new ApiError('用例已由其他操作更新，请刷新后再确认', ErrorCode.CONCURRENCY, 409)
        cs.status = payload.ok ? 'confirmed' : 'cancelled'
        if (payload.ok) cs.confirmed_count = cs.generated_count
      }
    },

    removeSet(id: string): void {
      const idx = store.caseSets.findIndex((x) => x.id === id)
      if (idx < 0) throw new ApiError('用例集不存在', ErrorCode.NOT_FOUND, 404)
      store.caseSets.splice(idx, 1)
    },

    cancelSet(id: string, expectedRevision: number): void {
      const cs = store.caseSets.find((x) => x.id === id)
      if (!cs) throw new ApiError('用例集不存在', ErrorCode.NOT_FOUND, 404)
      if (cs.revision !== expectedRevision) throw new ApiError('用例已由其他操作更新，请刷新后再废弃', ErrorCode.CONCURRENCY, 409)
      cs.status = 'cancelled'
    },

    mapCases(_id: string, payload: { target: 'dataset' | 'gold_qa'; target_id: string; case_ids: string[] }): void {
      store.cases = store.cases.map(item => payload.case_ids.includes(item.id) ? { ...item, mapped: true, pending: false } : item)
    },

    exportSet(_id: string, _fmt: 'xlsx' | 'xmind'): Blob {
      return new Blob([JSON.stringify(store.cases, null, 2)], { type: 'application/json' })
    },

    downloadImportTemplate(): Blob {
      return new Blob(['mock-template'], { type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' })
    },

    importExcel(id: string, _file: File, mode: 'append' | 'replace', expectedRevision: number): CaseImportResult {
      const cs = store.caseSets.find((x) => x.id === id)
      if (!cs) throw new ApiError('用例集不存在', ErrorCode.NOT_FOUND, 404)
      if (cs.revision !== expectedRevision) throw new ApiError('用例已由其他操作更新，请刷新后再导入', ErrorCode.CONCURRENCY, 409)
      cs.revision++
      return { ok: true, format: 'platform', mode, revision: cs.revision, imported_count: 1, skipped_count: 0, generated_count: 1, checks: [] }
    },

    async importExcelAsNew(name: string, file: File, folderId?: string): Promise<CaseImportResult & { case_set_id: string }> {
      const created = await this.createSet({ name, folder_id: folderId })
      const result = await this.importExcel(created.id, file, 'replace', created.revision)
      return { case_set_id: created.id, ...result }
    },

    listFolders(): CaseFolder[] {
      return []
    },

    createFolder(payload: { name: string; parent_id?: string | null }): CaseFolder {
      return { id: 'f-' + Date.now(), name: payload.name, parent_id: payload.parent_id || null, sort_order: 0, created_at: new Date().toISOString() }
    },

    updateFolder(id: string, payload: { name?: string }): CaseFolder {
      return { id, name: payload.name || '目录', sort_order: 0, created_at: new Date().toISOString() }
    },

    deleteFolder(_id: string): void {
      // mock 下目录操作静默返回。
    },
  }
  return mock
}
