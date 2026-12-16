import type { ColumnSchemaItem } from '../api/types'

/**
 * 数据集页的纯数据转换：服务端扩展列契约 → 页面列模型。
 *
 * 背景：行转换已收敛在 utils/datasetRows.ts，扩展列映射此前仍内联在
 * views/Datasets.vue 中且没有测试覆盖。
 */

/** 页面扩展列只承载三种展示类型。 */
export interface CustomColumn {
  key: string
  name: string
  type: 'text' | 'json' | 'number'
}

/**
 * 服务端扩展列转页面列模型。
 *
 * 丢弃没有 key 的脏条目；name 缺失时回落到 key，避免表头空白。
 *
 * 注意：服务端 `type?: string` 是任意字符串，这里按原实现保留为页面类型——
 * 未知类型不会被静默改写，避免把服务端真实声明偷偷降级成 text。
 */
export function fromColumnSchema(schema: ColumnSchemaItem[] | undefined): CustomColumn[] {
  return (schema || [])
    .filter(item => item && item.key)
    .map(item => ({ key: item.key, name: item.name || item.key, type: (item.type as CustomColumn['type']) || 'text' }))
}
