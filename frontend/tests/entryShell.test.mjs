import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import test from 'node:test'
import { fileURLToPath } from 'node:url'

const indexHtml = readFileSync(join(dirname(fileURLToPath(import.meta.url)), '../index.html'), 'utf8')

test('入口页不引用外网字体，避免首屏被 Google Fonts 阻塞', () => {
  assert.equal(indexHtml.includes('fonts.googleapis.com'), false)
  assert.equal(indexHtml.includes('fonts.gstatic.com'), false)
  assert.match(indexHtml, /系统字体栈/)
})
