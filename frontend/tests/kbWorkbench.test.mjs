import assert from 'node:assert/strict'
import test from 'node:test'
import { KB_DOC_PAGE_SIZE, KB_UPLOAD_LIMIT, KB_QUERY_MODES, kbRatio, kbCatalog, kbDocuments,
  kbChunks, kbGoldQas, kbGraph, kbQueryResult, kbDocStatus, kbSourceLabel, filterKbDocs, kbFileError, kbTime } from '../src/utils/kbWorkbench.ts'

/** 纯内存样例，不读取真实知识库或调用模型。 */
const catalog = { id: 'kb-unit-a', name: '资料库', kind: 'lightrag', is_core: false, doc_count: 0 }
const doc = { doc_id: 'doc-a', filename: '退款规则.md', status: 'failed', size: '1 KB', failure_reason: null }
const query = overrides => ({ query: '退款到账', mode: 'hybrid', engine: 'lightrag', degraded: false,
  items: [{ chunk_id: 'engine-hash', doc_id: 'doc-a', doc_name: '退款规则.md', text: '3 天到账', hit: true, similarity: 0 }],
  metrics: { hit_rate: 0, mrr: 0, recall: 0, contain: 0 },
  evaluation: { match: 'exact', gold_qa_id: 'gold-a', gold_qa_name: '已审核问答', gold_qa_version: 2,
    question: '退款到账', reference: '3 天到账', expected_doc_ids: ['doc-a'] }, ...overrides })

test('知识库比例：真实 0/1 保留，缺失/数字字符串/无穷/布尔不变成分数', () => {
  for (const value of [0, .9, 1]) assert.equal(kbRatio(value), value)
  for (const value of [null, undefined, '0', true, false, NaN, Infinity, -.1, 1.1]) assert.equal(kbRatio(value), null)
})

test('知识库目录：完整验证，异常与重复不伪装空列表，未知数量保持 null', () => {
  assert.deepEqual(kbCatalog({ items: [catalog] }), [catalog])
  assert.deepEqual(kbCatalog([]), [])
  assert.equal(kbCatalog([{ ...catalog, kind: 'external_chat', doc_count: null }])[0].doc_count, null)
  for (const value of [{}, { items: null }, [{ ...catalog, doc_count: '0' }], [{ ...catalog, is_core: undefined }], [catalog, catalog]]) {
    assert.throws(() => kbCatalog(value), /响应格式异常|重复标识/)
  }
})

test('知识库文档：失败/未知状态保留，重复与坏条目不变成暂无文档', () => {
  assert.equal(kbDocuments([doc])[0].status, 'failed')
  assert.equal(kbDocuments([{ ...doc, status: 'future_status' }])[0].status, 'future_status')
  for (const value of [[null], [{ ...doc, doc_id: '' }], [doc, doc], [{ ...doc, failure_reason: {} }]]) {
    assert.throws(() => kbDocuments(value), /格式异常|重复标识/)
  }
  assert.equal(doc.failure_reason, null)
})

test('知识库预览与问答：校验真实 ID、整数计数与当前库归属', () => {
  const chunk = { chunk_id: 'd#c01', doc_id: 'd', text: '', tokens: 0 }
  assert.deepEqual(kbChunks([chunk]), [chunk])
  assert.throws(() => kbChunks([{ ...chunk, tokens: -1 }]), /格式异常/)
  const qa = { id: 'g', kb_id: 'kb-unit-a', name: '金标', version: 1, row_count: 0 }
  assert.deepEqual(kbGoldQas([qa], 'kb-unit-a'), [qa])
  assert.throws(() => kbGoldQas([qa], 'kb-other'), /格式异常/)
  assert.throws(() => kbGoldQas([{ ...qa, version: '1' }], 'kb-unit-a'), /格式异常/)
})

test('知识库查询：真实零分与引擎来源、独立参考副本保留，不按 hash 猜文档', () => {
  const raw = query()
  const result = kbQueryResult(raw)
  assert.equal(result.engine, 'lightrag')
  assert.equal(result.items[0].similarity, 0)
  assert.equal(result.items[0].doc_id, 'doc-a')
  assert.deepEqual(result.metrics, raw.metrics)
  result.evaluation.expected_doc_ids.push('local-edit')
  assert.deepEqual(raw.evaluation.expected_doc_ids, ['doc-a'])
  assert.equal(kbQueryResult(query({ items: [{ ...raw.items[0], doc_id: undefined }] })).items[0].doc_id, null)
})

test('知识库查询：缺参考/歧义/无匹配时不使用服务器旧版零分作结论', () => {
  for (const evaluation of [undefined, null, { match: 'none', expected_doc_ids: [] }, { match: 'ambiguous', expected_doc_ids: [] }]) {
    const result = kbQueryResult(query({ evaluation }))
    assert.ok(Object.values(result.metrics).every(value => value === null))
    assert.equal(result.items[0].hit, false)
  }
  const old = kbQueryResult(query({ engine: undefined, degraded: undefined, evaluation: undefined }))
  assert.equal(old.engine, null)
  assert.equal(old.degraded, null)
})

test('知识库查询：无期望文档和无参考答案分开处理，不掩盖另一组真实分数', () => {
  const basis = query().evaluation
  const noDocs = kbQueryResult(query({ evaluation: { ...basis, expected_doc_ids: [] } }))
  assert.deepEqual(noDocs.metrics, { hit_rate: null, mrr: null, recall: null, contain: 0 })
  const noReference = kbQueryResult(query({ evaluation: { ...basis, reference: ' \n ' } }))
  assert.deepEqual(noReference.metrics, { hit_rate: 0, mrr: 0, recall: 0, contain: null })
})

test('知识库查询：畸形条目、参考依据与矛盾来源明确失败，不用示例补齐', () => {
  for (const raw of [query({ query: undefined }), query({ items: {} }), query({ items: [null] }),
    query({ engine: 'local', degraded: false }), query({ engine: 'lightrag', degraded: true }),
    query({ evaluation: { match: 'exact', expected_doc_ids: [] } }),
    query({ evaluation: { ...query().evaluation, gold_qa_version: '1' } }),
    query({ evaluation: { ...query().evaluation, expected_doc_ids: [null] } })]) {
    assert.throws(() => kbQueryResult(raw), /格式异常|不完整|不一致/)
  }
})

test('知识库图谱：真实空图可显示，跨库/坏实体/坏关系/重复实体不伪装空图', () => {
  const graph = { kb_id: 'kb-unit-a', engine: 'lightrag', truncated: false,
    nodes: [{ id: '退款', entity_type: 'event', description: '退款业务', degree: 0, doc_ids: ['doc-a'] }], edges: [] }
  const copy = kbGraph(graph, 'kb-unit-a')
  copy.nodes[0].doc_ids.push('changed')
  assert.deepEqual(graph.nodes[0].doc_ids, ['doc-a'])
  assert.deepEqual(kbGraph({ ...graph, nodes: [] }, 'kb-unit-a').nodes, [])
  for (const raw of [{}, { ...graph, kb_id: 'other' }, { ...graph, nodes: [null] },
    { ...graph, nodes: [graph.nodes[0], graph.nodes[0]] },
    { ...graph, edges: [{ source: '退款', target: 'missing', description: '', weight: 1 }] },
    { ...graph, edges: [{ source: '退款', target: '退款', description: '', weight: NaN }] }]) {
    assert.throws(() => kbGraph(raw, 'kb-unit-a'), /格式异常|重复实体/)
  }
})

test('知识库筛选：只作用于读取目录，保留原顺序/选择并支持完整 ID', () => {
  const docs = [doc, { ...doc, doc_id: 'doc-b', filename: '支付.md', status: 'indexed' }]
  assert.deepEqual(filterKbDocs(docs, ' DOC-A ', ''), [doc])
  assert.deepEqual(filterKbDocs(docs, '', 'indexed'), [docs[1]])
  assert.deepEqual(filterKbDocs(docs, '支付', 'failed'), [])
  assert.equal(docs.length, 2)
  assert.equal(KB_DOC_PAGE_SIZE, 20)
})

test('知识库上传：大小边界和真实支持格式一致，不接受旧 Office/图片', () => {
  for (const name of ['A.DOCX', '规则.pdf', '规则.xlsx', '规则.xlsm', '规则.yaml']) assert.equal(kbFileError({ name, size: KB_UPLOAD_LIMIT }), '')
  assert.match(kbFileError({ name: '规则.md', size: 0 }), /不能为空/)
  assert.match(kbFileError({ name: '规则.md', size: KB_UPLOAD_LIMIT + 1 }), /20MiB/)
  for (const name of ['规则.doc', '规则.xls', '图片.png', '无后缀']) assert.match(kbFileError({ name, size: 1 }), /格式/)
  assert.equal(kbFileError({ name: '金标.json', size: 1 }, true), '')
  assert.match(kbFileError({ name: '金标.docx', size: 1 }, true), /格式/)
  assert.deepEqual(KB_QUERY_MODES.map(mode => mode.value), ['hybrid', 'local', 'global', 'naive'])
})

test('知识库状态/来源/日期：失败不显示在建，未知原值不冒充平台事实', () => {
  assert.deepEqual(kbDocStatus('failed'), { label: '索引失败', tone: 'error' })
  assert.equal(kbDocStatus('future').label, 'future')
  assert.equal(kbSourceLabel('local'), '本地关键词兜底')
  assert.match(kbSourceLabel(null), /未提供/)
  assert.equal(kbTime('bad-date'), 'bad-date')
  assert.equal(kbTime(null), '未记录')
})
