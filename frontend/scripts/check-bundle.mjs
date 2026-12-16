/**
 * 生产构建泄露检查：确保演示口令、mock 账号、调度仿真标识与源映射不进入前端产物。
 *
 * 扫描 dist 下全部文本类文件（含懒加载分包、CSS、HTML、JSON 与可能的 .map）；
 * `smoke-20` 等合法输入占位符不列入黑名单，避免误报。
 */
import { existsSync, readdirSync, readFileSync, statSync } from 'node:fs'
import { extname, join, relative } from 'node:path'
import { fileURLToPath } from 'node:url'

const forbidden = [
  // 开发演示账号与口令（生产构建不得携带明文）。
  'admin123',
  'Alice123',
  'Bob12345',
  'Boss1234',
  '演示账号',
  // 调度中心模拟节点、队列与日志标识。
  'worker-01',
  'worker-02',
  'worker-03',
  'worker-04',
  'worker-05',
  'worker-06',
  'worker-07',
  'worker-08',
  'worker-09',
  'worker-10',
  'GPU-Node-A1',
  'Vec-Node-V1',
  'Gen-Node-G1',
  'Stress-Node-S1',
  'Judge-Node-J1',
  'Chunk-Node-C1',
  'Stress-Node-S2',
  'Eval-Node-E1',
  'RAG-Node-R1',
  'Case-Node-C2',
  'q-100',
  'q-101',
  'q-102',
  'q-103',
  // 报告/WS 等 mock 夹具标识。
  'r-bm-1',
  'mock-ticket',
]
const scanExtensions = new Set(['.js', '.mjs', '.css', '.html', '.json', '.map', '.txt', '.svg'])
const root = fileURLToPath(new URL('../dist/', import.meta.url))
const hits = []
let jsFiles = 0

function scan(directory) {
  for (const entry of readdirSync(directory)) {
    const path = join(directory, entry)
    if (statSync(path).isDirectory()) {
      scan(path)
      continue
    }
    const extension = extname(entry).toLowerCase()
    if (!scanExtensions.has(extension)) continue
    const display = relative(root, path).replaceAll('\\', '/')
    if (extension === '.js' || extension === '.mjs') jsFiles += 1
    if (extension === '.map') hits.push(`${display}: source map present`)
    const text = readFileSync(path, 'utf8')
    for (const marker of forbidden) {
      if (text.includes(marker)) hits.push(`${display}: ${marker}`)
    }
  }
}

if (!existsSync(root)) {
  console.error('生产产物目录不存在：请先执行构建')
  process.exit(1)
}

scan(root)
if (jsFiles === 0) {
  console.error('生产产物中没有找到 JS 文件，无法确认打包结果')
  process.exit(1)
}
if (hits.length) {
  console.error('生产产物包含禁止的演示凭据、mock 标识或源映射：\n' + hits.join('\n'))
  process.exit(1)
}
console.log(`生产产物未包含演示凭据、mock 标识或源映射 ✓（已扫描 ${jsFiles} 个 JS 文件）`)
