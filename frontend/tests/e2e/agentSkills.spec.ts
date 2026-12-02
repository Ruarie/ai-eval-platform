import { expect, test } from '@playwright/test'
import type { AgentSkillDocument } from '../../src/api/types'

/** 隔离夹具仅暴露无凭据的浏览器内存状态，用于核对请求与刷新结果。 */
interface SkillFixture {
  document: AgentSkillDocument
  writes: Array<{ id: string; content: string; expected_revision: string }>
  catalogReads: number
  previewReads: number
  failSave: boolean
}

declare global {
  interface Window { __agentSkillsFixture: SkillFixture }
}

/** 真实 Vue 管理组件配合浏览器内存夹具；不接触线上账户、API 或技能卷。 */
test.beforeEach(async ({ page }) => {
  await page.goto('/tests/agent-skills-fixture.html')
  await expect(page.locator('.skill-card-v2')).toHaveCount(1)
})

test('卡片和表格目录只有用例生成，不暴露停用技能', async ({ page }) => {
  await expect(page.getByText('唯一内置用例生成 Skill · 编辑后下回合生效')).toBeVisible()
  const card = page.locator('.skill-card-v2')
  await expect(card).toContainText('用例生成')
  await expect(card).toContainText('2.0')
  await expect(card).toContainText('skill-testcase')
  for (const name of ['基准评测', '知识库评测', '压测', 'skill-benchmark', 'skill-rag', 'skill-stress']) {
    await expect(page.getByText(name, { exact: true })).toHaveCount(0)
  }
  await page.getByRole('button', { name: '表格', exact: true }).click()
  await expect(page.locator('.ds-table tbody tr')).toHaveCount(1)
  await expect(page.locator('.ds-table')).toContainText('skill-testcase')
})

test('目录不读取正文，打开预览才读单个技能并提示回合快照', async ({ page }) => {
  expect(await page.evaluate(() => window.__agentSkillsFixture.previewReads)).toBe(0)
  await page.getByRole('button', { name: '预览 / 编辑', exact: true }).click()
  const modal = page.locator('.n-modal')
  await expect(modal).toContainText('SKILL.md · skill-testcase')
  await expect(modal).toContainText('当前回合保持原版本')
  await expect(modal.locator('.skill-file-preview')).toContainText('## 工作流')
  expect(await page.evaluate(() => window.__agentSkillsFixture.previewReads)).toBe(1)
})

test('保存携带当前修订，目录与刷新预览同步新摘要和版本', async ({ page }) => {
  await page.getByRole('button', { name: '预览 / 编辑', exact: true }).click()
  const modal = page.locator('.n-modal')
  await expect(modal.locator('.skill-file-preview')).toBeVisible()
  const before = await page.evaluate(() => structuredClone(window.__agentSkillsFixture.document))
  const updated = before.content.replace('version: 2.0', 'version: 2.1')
    .replace('核实需求来源与测试分支，生成可执行、可审核的用例草稿', '团队新约定：优先权限与边界覆盖')
  await modal.getByRole('button', { name: '编辑文件', exact: true }).click()
  await modal.locator('textarea').fill(updated)
  await modal.getByRole('button', { name: '保存 SKILL.md', exact: true }).click()
  await expect(modal.locator('.skill-file-preview')).toContainText('version: 2.1')
  await expect(page.getByText('SKILL.md 已保存并写入审计，从下一回合生效', { exact: true })).toBeVisible()
  await expect(page.locator('.skill-card-v2')).toContainText('团队新约定：优先权限与边界覆盖')
  await expect(page.locator('.skill-card-v2')).toContainText('2.1')
  const state = await page.evaluate(() => structuredClone(window.__agentSkillsFixture))
  expect(state.writes).toEqual([{ id: 'skill-testcase', content: updated, expected_revision: before.revision }])
  expect(state.document.revision).not.toBe(before.revision)
  await modal.getByRole('button', { name: '刷新预览', exact: true }).click()
  await expect(modal.locator('.skill-file-preview')).toHaveText(updated)
})

test('修订冲突不改目录或草稿，不显示保存成功', async ({ page }) => {
  await page.getByRole('button', { name: '预览 / 编辑', exact: true }).click()
  const modal = page.locator('.n-modal')
  await expect(modal.locator('.skill-file-preview')).toBeVisible()
  await page.evaluate(() => { window.__agentSkillsFixture.failSave = true })
  await modal.getByRole('button', { name: '编辑文件', exact: true }).click()
  const changed = '---\nid: skill-testcase\n---\n## 工作流\n保留我的未保存草稿。'
  await modal.locator('textarea').fill(changed)
  await modal.getByRole('button', { name: '保存 SKILL.md', exact: true }).click()
  await expect(page.getByText('技能文件已修改，请刷新预览后再保存', { exact: true })).toBeVisible()
  await expect(modal.locator('textarea')).toHaveValue(changed)
  await expect(page.locator('.skill-card-v2')).toContainText('2.0')
  expect(await page.evaluate(() => window.__agentSkillsFixture.writes.length)).toBe(0)
})
