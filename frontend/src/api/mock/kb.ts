/**
 * 知识库（api.kb）的 mock 实现。
 *
 * 背景：`api/http.ts` 的 kb 命名空间有 13 处 `if (getDataMode() === 'mock')` 分支，
 * 与真实请求路径交错。这里把 mock 实现单独成文件，让 live 路径只剩真实请求。
 *
 * 与 cases / datasets 不同，本模块直接 import `utils/kbWorkbench` 的映射函数：
 * 它们是纯函数，且 mock 与 live 共用同一套解析——两条路径必须产出同样的规范化结果。
 *
 * 契约由 tests/kbMock.test.mjs 的 21 项测试锁定：错误码与状态码、切块数量约定、
 * 以及 update「找不到也不抛错」的既有行为。
 */

import type { GoldQA, KbChunk, KbDocument, KbGraph, KbQueryResult, KnowledgeBase } from '../types.ts'
import { ErrorCode } from '../types.ts'
import { kbCatalog, kbDocuments, kbGoldQas, kbQueryResult } from '../../utils/kbWorkbench.ts'

/** mock 分支用到的共享状态；由 http.ts 传入，本模块不持有。 */
export interface KbMockStore {
  kbs: KnowledgeBase[]
  kbDocs: KbDocument[]
  goldQAs: GoldQA[]
}

/** 与 http.ts 的 ApiError 同构；通过参数传入以避免循环依赖。 */
export interface ApiErrorLike {
  new (message: string, code?: ErrorCode, status?: number): Error
}

export interface KbMockDeps {
  store: KbMockStore
  ApiError: ApiErrorLike
  /** 读取本地登录用户；create 与 uploadGoldQA 用它作为 owner。 */
  readUser: () => string | null
}

export function createKbMock({ store, ApiError, readUser }: KbMockDeps) {
  return {
    list(): KnowledgeBase[] {
      return kbCatalog(store.kbs)
    },

    get(id: string): KnowledgeBase {
      const kb = store.kbs.find((x) => x.id === id)
      if (!kb) throw new ApiError('知识库不存在', ErrorCode.NOT_FOUND, 404)
      return kb
    },

    create(payload: { name: string; kind: 'lightrag' | 'external_chat'; profile_id?: string }): KnowledgeBase {
      const kb: KnowledgeBase = {
        id: 'kb-' + Date.now(),
        name: payload.name,
        kind: payload.kind,
        doc_count: payload.kind === 'lightrag' ? 0 : null,
        is_core: false,
        owner: readUser() || 'admin',
        profile_id: payload.profile_id,
        created_at: new Date().toISOString(),
      }
      store.kbs.unshift(kb)
      return kb
    },

    /**
     * 合并字段到现有知识库。
     *
     * 找不到时返回 undefined 而不抛错——这是原实现的既有行为，调用方依赖它做
     * 存在性判断，改成抛错会改变语义。
     */
    update(id: string, payload: Partial<KnowledgeBase>): KnowledgeBase {
      const idx = store.kbs.findIndex((x) => x.id === id)
      if (idx >= 0) store.kbs[idx] = { ...store.kbs[idx], ...payload }
      return store.kbs[idx]
    },

    delete(id: string): void {
      store.kbs = store.kbs.filter((x) => x.id !== id)
    },

    listDocs(_id: string): KbDocument[] {
      return kbDocuments(store.kbDocs)
    },

    uploadDoc(_id: string, file: File): KbDocument {
      const doc: KbDocument = {
        doc_id: 'd-' + Date.now(),
        filename: file.name,
        status: 'indexed',
        size: (file.size / 1024).toFixed(1) + ' KB',
        created_at: new Date().toISOString(),
      }
      store.kbDocs.push(doc)
      return doc
    },

    deleteDoc(_id: string, docId: string): void {
      store.kbDocs = store.kbDocs.filter((x) => x.doc_id !== docId)
    },

    /** 演示切块：数量随 chunk_size 变化（256 → 14、1024 → 4、其它 → 8）。 */
    getDocChunks(_id: string, docId: string, params: { chunk_size: number; overlap: number }): KbChunk[] {
      const count = params.chunk_size === 256 ? 14 : params.chunk_size === 1024 ? 4 : 8
      // 原实现 mock 分支直接返回构造好的切块，不经 kbChunks 映射（只有 live 路径
      // 才映射服务端响应）。保持一致，避免抽离后悄悄改变两条路径的差异。
      return Array.from({ length: count }, (_, index) => ({
        chunk_id: `${docId}#c${String(index + 1).padStart(2, '0')}`,
        doc_id: docId,
        tokens: Math.round(params.chunk_size * (0.75 + ((index * 37) % 25) / 100)),
        text: `第 ${index + 1} 个服务端切块预览。`,
      }))
    },

    query(_id: string, queryPayload: { query: string; mode?: string; k?: number }): KbQueryResult {
      return kbQueryResult({
        query: queryPayload.query,
        mode: queryPayload.mode || 'hybrid',
        items: [
          { chunk_id: 'd-01#c03', doc_name: 'product-manual.pdf', text: 'AI 测试与评估平台产品手册第一章：评测引擎与两类协议调度规范...', similarity: 0.89, hit: true },
          { chunk_id: 'd-02#c11', doc_name: 'faq-2026.md', text: 'FAQ 常见问题第 12 条：关于黄金 QA 集制作及 Hit Rate 指标定义...', similarity: 0.82, hit: false },
        ],
        // 重排后最终序，供「重排对比」右列渲染排名位移。
        reranked_ids: ['d-01#c03', 'd-01#c01', 'd-02#c01', 'd-01#c05', 'd-03#c02'],
        metrics: { hit_rate: 0.8, mrr: 0.74, recall: 0.85, contain: 0.83 },
        engine: 'lightrag', degraded: false, answer: null,
        evaluation: { match: 'none', expected_doc_ids: [] },
      })
    },

    getGraph(id: string): KbGraph {
      // 与 getDocChunks 同理：mock 分支直接返回构造好的图谱，不经 kbGraph 映射。
      return {
        kb_id: id,
        nodes: [
          { id: '退款', entity_type: '业务', description: '退款业务对象，覆盖申请到入账', degree: 2, doc_ids: ['d-01'] },
          { id: '到账', entity_type: '流程', description: '退款到账时长 1-3 个工作日', degree: 2, doc_ids: ['d-01'] },
          { id: '订单页', entity_type: '界面', description: '退款进度查询入口', degree: 1, doc_ids: ['d-02'] },
        ],
        edges: [
          { source: '退款', target: '到账', description: '退款 1-3 个工作日到账', weight: 1 },
          { source: '退款', target: '订单页', description: '退款进度可在订单页查询', weight: 0.8 },
        ],
        truncated: false,
        engine: 'lightrag',
      }
    },

    getGoldQA(id: string): GoldQA[] {
      return kbGoldQas(store.goldQAs.filter((x) => x.kb_id === id), id)
    },

    uploadGoldQA(id: string, _file: File, name: string): GoldQA {
      const qa: GoldQA = {
        id: 'gq-' + Date.now(),
        kb_id: id,
        name: name || 'qa-upload',
        version: 1,
        row_count: 20,
        owner: readUser() || 'admin',
        created_at: new Date().toISOString(),
      }
      store.goldQAs.push(qa)
      return qa
    },
  }
}
