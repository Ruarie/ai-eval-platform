import test from 'node:test'
import assert from 'node:assert/strict'
import { fromColumnSchema } from '../src/utils/datasetModel.ts'

/**
 * 数据集扩展列映射契约。
 *
 * 该映射此前内联在 views/Datasets.vue 中且无测试覆盖：脏条目被丢弃、name 缺失
 * 时回落到 key，避免表头空白；未知 type 原样保留，不静默降级。
 */

test('缺省或空 schema 返回空数组', () => {
  assert.deepEqual(fromColumnSchema(undefined), [])
  assert.deepEqual(fromColumnSchema([]), [])
})

test('保留 key、name 与 type', () => {
  assert.deepEqual(fromColumnSchema([
    { key: 'owner', name: '负责人', type: 'text' },
    { key: 'score', name: '评分', type: 'number' },
    { key: 'meta', name: '元数据', type: 'json' },
  ]), [
    { key: 'owner', name: '负责人', type: 'text' },
    { key: 'score', name: '评分', type: 'number' },
    { key: 'meta', name: '元数据', type: 'json' },
  ])
})

test('name 缺失时回落到 key，避免表头空白', () => {
  assert.deepEqual(fromColumnSchema([{ key: 'owner' }]), [{ key: 'owner', name: 'owner', type: 'text' }])
  assert.deepEqual(fromColumnSchema([{ key: 'owner', name: '' }]), [{ key: 'owner', name: 'owner', type: 'text' }])
})

test('type 缺失时回落到 text', () => {
  assert.deepEqual(fromColumnSchema([{ key: 'owner', name: '负责人' }]), [
    { key: 'owner', name: '负责人', type: 'text' },
  ])
})

test('丢弃没有 key 的脏条目，不让空列进入表头', () => {
  const rows = [
    { key: '', name: '空键' },
    { key: 'owner', name: '负责人', type: 'text' },
  ]
  assert.deepEqual(fromColumnSchema(rows), [{ key: 'owner', name: '负责人', type: 'text' }])
})

test('未知 type 原样保留，不静默降级成 text', () => {
  // 服务端 type 是任意字符串；改写未知值会把真实声明伪装成普通文本列。
  const [column] = fromColumnSchema([{ key: 'flag', name: '标记', type: 'boolean' }])
  assert.equal(column.type, 'boolean')
})

test('服务端其它字段不进入页面列模型', () => {
  const [column] = fromColumnSchema([
    { key: 'owner', name: '负责人', type: 'text', required: true, sort_order: 3 },
  ])
  assert.deepEqual(Object.keys(column).sort(), ['key', 'name', 'type'])
})
