/**
 * 生产构建泄露检查：确保演示口令、mock 账号与调度仿真标识不进入前端产物。
 *
 * 仅扫描 dist/assets 下 JS；`smoke-20` 等合法输入占位符不列入黑名单，避免误报。
 */
import { readdirSync, readFileSync, statSync } from 'node:fs'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'

const forbidden = [
  'admin123',
  'Alice123',
  'Bob12345',
  'Boss1234',
  'q-101',
  'worker-01',
  'GPU-Node-A1',
  'r-bm-1',
  'mock-ticket',
]
const root = fileURLToPath(new URL('../dist/assets/', import.meta.url))
const hits = []

function scan(directory) {
  for (const entry of readdirSync(directory)) {
    const path = join(directory, entry)
    if (statSync(path).isDirectory()) {
      scan(path)
      continue
    }
    if (!entry.endsWith('.js')) continue
    const text = readFileSync(path, 'utf8')
    for (const marker of forbidden) {
      if (text.includes(marker)) hits.push(`${entry}: ${marker}`)
    }
  }
}

scan(root)
if (hits.length) {
  console.error('生产产物包含禁止的演示凭据或 mock 标识：\n' + hits.join('\n'))
  process.exit(1)
}
console.log('生产产物未包含演示凭据或 mock 标识 ✓')
