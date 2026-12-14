import test from 'node:test'
import assert from 'node:assert/strict'
import { readPendingAdoption, rememberAdoption, forgetAdoption } from '../src/utils/adoptionIntent.ts'

function storage() {
  const rows = new Map()
  return { getItem: key => rows.get(key) ?? null, setItem: (key, value) => rows.set(key, value),
    removeItem: key => rows.delete(key), rows }
}

test('仅保存操作标识，不能覆盖或误删未核对的意图', () => {
  const store = storage()
  rememberAdoption({ id: 'save-1', operation: 'create' }, store)
  assert.deepEqual(readPendingAdoption(store), { id: 'save-1', operation: 'create' })
  assert.throws(() => rememberAdoption({ id: 'save-2', operation: 'append' }, store), /核对/)
  forgetAdoption('save-2', store)
  assert.equal(readPendingAdoption(store).id, 'save-1')
  forgetAdoption('save-1', store)
  assert.equal(readPendingAdoption(store), null)
})

test('浏览器存储不可用或损坏时不开始新的保存', () => {
  const broken = { getItem() { throw Error('blocked') }, setItem() { throw Error('blocked') }, removeItem() {} }
  assert.throws(() => rememberAdoption({ id: 'save-1', operation: 'create' }, broken), /浏览器/)
  const store = storage()
  store.setItem('case-adoption-pending-v1', '{bad')
  assert.throws(() => readPendingAdoption(store), /核对/)
})
