import assert from 'node:assert/strict'
import test from 'node:test'
import { CASE_CLASSIFICATIONS, caseClassificationLabel, caseClassificationOptions } from '../src/utils/caseClassification.ts'

test('用例分类：新建只提供用户指定的五类，顺序稳定且不混入测试策略', () => {
  assert.deepEqual(CASE_CLASSIFICATIONS, ['HX', 'FHX', 'BJ', 'BL', 'YC'])
  const options = caseClassificationOptions()
  assert.deepEqual(options.map(option => option.value), ['HX', 'FHX', 'BJ', 'BL', 'YC'])
  assert.ok(options.every(option => !option.disabled))
  assert.equal(caseClassificationLabel('BL'), 'BL · 遍历')
})

test('用例分类：已有五类不会增加其他选项或改变保存值', () => {
  for (const current of CASE_CLASSIFICATIONS) {
    const options = caseClassificationOptions(current)
    assert.equal(options.length, 5)
    assert.equal(options.filter(option => option.value === current).length, 1)
  }
})

test('用例分类：历史 ZD 保持原值，只在当前记录出现且不能重新选择', () => {
  const options = caseClassificationOptions('ZD')
  assert.deepEqual(options.at(-1), { value: 'ZD', label: 'ZD · 中断（历史分类）', disabled: true })
  assert.deepEqual(caseClassificationOptions().map(option => option.value), ['HX', 'FHX', 'BJ', 'BL', 'YC'])
})

test('用例分类：运行时早期 P0 值不被静默改成其他分类', () => {
  assert.deepEqual(caseClassificationOptions('P0').at(-1), { value: 'P0', label: 'P0 · 历史分类', disabled: true })
})
