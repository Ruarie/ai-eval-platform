/**
 * 真实环境测试脚本的参数守卫单测：不联网、不启动浏览器、不读取任何真实凭据。
 *
 * 覆盖三件事：
 * 1. tests/real-env/config.mjs 纯函数的合法/非法输入；
 * 2. 三个手动脚本在缺少目标地址或口令时以退出码 2 立即结束，不默认连接公网地址；
 * 3. 静态确认脚本不再内置生产 IP、不再读取 .env / docker inspect。
 */
import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import fs from 'node:fs'
import path from 'node:path'
import { test } from 'node:test'
import { fileURLToPath } from 'node:url'

import {
  realChatEnabled,
  requireRealPassword,
  resolveRealBaseUrl,
} from './real-env/config.mjs'

const here = path.dirname(fileURLToPath(import.meta.url))

/**
 * 清掉可能从父进程继承的真实目标地址与凭据变量，避免测试意外访问任何远端。
 * @param {Record<string, string>} overrides 本次显式注入的变量
 */
function cleanEnv(overrides = {}) {
  const env = Object.fromEntries(
    Object.entries(process.env).filter(
      ([key]) => !/^(UI_|AGENT_EVAL_|AGENT_QA_|BOOTSTRAP_ADMIN_PASSWORD)/.test(key),
    ),
  )
  return { ...env, ...overrides }
}

/**
 * 以子进程运行真实环境脚本（仅验证参数校验分支，不启动浏览器）。
 * @param {string} relative 相对 frontend/tests 的脚本路径
 * @param {Record<string, string>} overrides 环境变量
 */
function runScript(relative, overrides) {
  return spawnSync(process.execPath, [path.join(here, relative)], {
    env: cleanEnv(overrides),
    encoding: 'utf8',
    timeout: 15000,
  })
}

test('resolveRealBaseUrl 拒绝缺失/空白/非 http(s) 地址并归一末尾斜杠', () => {
  assert.throws(() => resolveRealBaseUrl(undefined, 'UI_BASE_URL'), /UI_BASE_URL/)
  assert.throws(() => resolveRealBaseUrl('   ', 'UI_BASE_URL'), /UI_BASE_URL/)
  assert.throws(() => resolveRealBaseUrl('ftp://example.com', 'UI_BASE_URL'), /UI_BASE_URL/)
  assert.throws(() => resolveRealBaseUrl('not-a-url', 'UI_BASE_URL'), /UI_BASE_URL/)
  assert.equal(
    resolveRealBaseUrl(' http://127.0.0.1:8000/ ', 'UI_BASE_URL'),
    'http://127.0.0.1:8000',
  )
  assert.equal(resolveRealBaseUrl('https://example.com///', 'X'), 'https://example.com')
})

test('requireRealPassword 只接受显式且非空的口令', () => {
  assert.throws(() => requireRealPassword(undefined, 'UI_PASSWORD'), /UI_PASSWORD/)
  assert.throws(() => requireRealPassword('   ', 'UI_PASSWORD'), /UI_PASSWORD/)
  assert.equal(requireRealPassword(' secret ', 'UI_PASSWORD'), 'secret')
})

test('realChatEnabled 仅显式 1 才开启真实模型对话', () => {
  assert.equal(realChatEnabled('1'), true)
  assert.equal(realChatEnabled(' 1 '), true)
  for (const value of [undefined, '', '0', 'true', 'yes', 'on']) {
    assert.equal(realChatEnabled(value), false, String(value))
  }
})

test('ui-full 缺少 UI_BASE_URL 或 UI_PASSWORD 时退出码 2 且不连默认公网', () => {
  const missingBase = runScript('ui-full/run.mjs', {})
  assert.equal(missingBase.status, 2, missingBase.stderr)
  assert.match(missingBase.stderr, /UI_BASE_URL/)

  const missingPassword = runScript('ui-full/run.mjs', {
    UI_BASE_URL: 'http://127.0.0.1:1',
  })
  assert.equal(missingPassword.status, 2, missingPassword.stderr)
  assert.match(missingPassword.stderr, /UI_PASSWORD/)
})

test('agent-conversation 缺少目标地址或口令时退出码 2', () => {
  const missingBase = runScript('agent-conversation/run.mjs', {})
  assert.equal(missingBase.status, 2, missingBase.stderr)
  assert.match(missingBase.stderr, /AGENT_EVAL_BASE_URL/)

  const missingPassword = runScript('agent-conversation/run.mjs', {
    AGENT_EVAL_BASE_URL: 'http://127.0.0.1:1',
  })
  assert.equal(missingPassword.status, 2, missingPassword.stderr)
  assert.match(missingPassword.stderr, /AGENT_EVAL_PASSWORD/)
})

test('agent-quality 缺少 AGENT_QA_PASSWORD 时退出码 2（不再 docker inspect）', () => {
  const result = runScript('agent-quality/run.mjs', {
    AGENT_QA_BASE_URL: 'http://127.0.0.1:1',
  })
  assert.equal(result.status, 2, result.stderr)
  assert.match(result.stderr, /AGENT_QA_PASSWORD/)
})

test('三个脚本不再内置生产地址或读取生产凭据来源', () => {
  for (const relative of [
    'ui-full/run.mjs',
    'agent-conversation/run.mjs',
    'agent-quality/run.mjs',
  ]) {
    const source = fs.readFileSync(path.join(here, relative), 'utf8')
    // 去掉注释后再检查凭据来源，避免说明文字中的 `.env` 造成误报或漏报嵌套读取。
    const codeOnly = source
      .replace(/\/\*[\s\S]*?\*\//g, '')
      .replace(/^\s*\/\/.*$/gm, '')
    assert.doesNotMatch(source, /21\.130\.208\.250/, relative)
    assert.doesNotMatch(source, /BOOTSTRAP_ADMIN_PASSWORD/, relative)
    assert.doesNotMatch(codeOnly, /execSync\(/, relative)
    assert.doesNotMatch(codeOnly, /docker inspect ai-eval-platform-api-1/, relative)
    // 合法夹具（如 cases.json）仍可 readFileSync；禁止读取 .env 路径（由下一行断言）。
    assert.doesNotMatch(codeOnly, /['"`][^'"`\n]*\.env['"`]/, relative)
  }
})
