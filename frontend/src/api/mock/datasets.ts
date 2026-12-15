/**
 * 数据集（api.datasets）的 mock 实现。
 *
 * 背景：`api/http.ts` 的 datasets 命名空间有 15 处 `if (getDataMode() === 'mock')` 分支，
 * 与真实请求路径交错。改接口时需要同时推理两条路径。这里把 mock 实现单独成文件，
 * 让 live 路径只剩真实请求。
 *
 * 依赖通过工厂参数传入而不直接 import：http.ts 需要本模块提供 mock 实现，本模块又
 * 需要 http.ts 的 ApiError 与 mockStore，直接 import 会形成循环依赖。
 *
 * 契约由 tests/datasetsMock.test.mjs 的 26 项测试锁定：错误码与状态码、版本号递增、
 * 以及几处「找不到也不抛错」的既有行为（update、upload、saveRows）。
 */

import type { Dataset, DatasetFolder, DatasetRow } from '../types.ts'
import { ErrorCode } from '../types.ts'

/** mock 分支用到的共享状态；由 http.ts 传入，本模块不持有。 */
export interface DatasetsMockStore {
  datasets: Dataset[]
  pendingRows: DatasetRow[]
}

/** 与 http.ts 的 ApiError 同构；通过参数传入以避免循环依赖。 */
export interface ApiErrorLike {
  new (message: string, code?: ErrorCode, status?: number): Error
}

export interface DatasetsMockDeps {
  store: DatasetsMockStore
  ApiError: ApiErrorLike
  /** 读取本地登录用户；create 用它作为 owner。 */
  readUser: () => string | null
}

export function createDatasetsMock({ store, ApiError, readUser }: DatasetsMockDeps) {
  return {
    list(): Dataset[] {
      return store.datasets
    },

    get(id: string): Dataset {
      const ds = store.datasets.find((x) => x.id === id)
      if (!ds) throw new ApiError('数据集不存在', ErrorCode.NOT_FOUND, 404)
      return ds
    },

    versions(_id: string): { items: Array<{ id: string; version_no: number; published_at: string; current: boolean }>; total: number } {
      return { items: [], total: 0 }
    },

    create(payload: { name: string; metric?: string }): Dataset {
      const ds: Dataset = {
        id: 'ds-' + Date.now(),
        name: payload.name,
        version: 1,
        row_count: 0,
        pending_complete_count: 0,
        metric: (payload.metric as any) || 'contain',
        owner: readUser() || 'admin',
        created_at: new Date().toISOString(),
      }
      store.datasets.unshift(ds)
      return ds
    },

    /**
     * 合并字段到现有数据集。
     *
     * 找不到时返回 undefined 而不抛错——这是原实现的既有行为，调用方依赖它
     * 做存在性判断，改成抛错会改变语义。
     */
    update(id: string, payload: Partial<Dataset>): Dataset {
      const idx = store.datasets.findIndex((x) => x.id === id)
      if (idx >= 0) store.datasets[idx] = { ...store.datasets[idx], ...payload }
      return store.datasets[idx]
    },

    delete(id: string): void {
      store.datasets = store.datasets.filter((x) => x.id !== id)
    },

    /** 找不到数据集时返回兜底版本 2，不抛错。 */
    upload(id: string): { version: number; row_count: number } {
      const ds = store.datasets.find((x) => x.id === id)
      if (ds) {
        ds.version += 1
        ds.row_count = 25
      }
      return { version: ds ? ds.version : 2, row_count: 25 }
    },

    getRows(id: string, params: { pending_complete?: boolean } = {}): { items: DatasetRow[]; version: number } {
      const version = store.datasets.find((dataset) => dataset.id === id)?.version ?? 1
      if (params.pending_complete) return { items: store.pendingRows, version }
      return { items: [
        { row_no: 1, question: '如何修改密码？', reference: '在右上角点击个人头像并选择修改密码', context: null },
        { row_no: 2, question: '平台支持哪些协议？', reference: '支持 OpenAI Chat 和 Anthropic Messages', context: null },
        ...store.pendingRows,
      ], version }
    },

    saveRows(id: string, rows: Array<DatasetRow & Record<string, unknown>>, expectedVersion: number): { items: DatasetRow[]; version: number } {
      const dataset = store.datasets.find((item) => item.id === id)
      if (dataset) dataset.version = expectedVersion + 1
      return { items: rows, version: expectedVersion + 1 }
    },

    generateRows(payload: Record<string, unknown>): Array<DatasetRow & Record<string, unknown>> {
      return [{
        row_no: Number(payload.row_no) || Date.now(),
        question: 'AI 候选：如何查看任务执行进度？',
        reference: '在用例页生成记录中选择对应任务，即可查看实时进度与事件。',
        context: '平台操作',
        tags: '生成记录,AI候选',
        difficulty: '简单',
      }]
    },

    listFolders(): DatasetFolder[] {
      return []
    },

    createFolder(payload: { name: string; parent_id?: string | null }): DatasetFolder {
      return { id: 'f-' + Date.now(), name: payload.name, parent_id: payload.parent_id || null, sort_order: 0, created_at: new Date().toISOString() }
    },

    updateFolder(id: string, payload: { name?: string }): DatasetFolder {
      return { id, name: payload.name || '目录', sort_order: 0, created_at: new Date().toISOString() }
    },

    deleteFolder(_id: string): void {
      // mock 下目录操作静默返回。
    },
  }
}
