// 用于阻止新工作流执行没有精确目标和空基准保护的旧提交。
function hasDeploymentSafetyContract(script) {
  return script.split(/\r?\n/).includes('# DEPLOY_SAFETY_CONTRACT=1')
}

// 生产部署由全局并发组串行执行；最近 20 条已完成 run 足以覆盖最近一次真实部署及其 skipped 轮次。
// 若窗口内全部跳过或无法证明，返回空基准并保守全量构建。
const RECENT_RUN_LIMIT = 20
const JOB_FETCH_CONCURRENCY = 5

/** 以固定并发度查询 jobs，减少串行 GitHub API 往返，同时避免瞬时触发二级限流。 */
async function mapWithConcurrency(items, limit, mapper) {
  const results = new Array(items.length)
  let cursor = 0
  const workers = Array.from({ length: Math.min(limit, items.length) }, async () => {
    while (cursor < items.length) {
      const index = cursor++
      results[index] = await mapper(items[index], index)
    }
  })
  await Promise.all(workers)
  return results
}

// 只把最近的部署作业确实成功完成时的目标作为基准；失败可能留下部分更新。
async function findLastDeployment(github, owner, repo) {
  const runs = await github.rest.actions.listWorkflowRuns({
    owner, repo, workflow_id: 'deploy.yml', status: 'completed', branch: 'main',
    per_page: RECENT_RUN_LIMIT,
  })
  // workflow 级 skipped 不会执行任何 Deploy job；跳过逐条查询，减少大量空 API 往返。
  const candidates = runs.data.workflow_runs.filter(run => run.conclusion !== 'skipped')
  const jobSets = await mapWithConcurrency(candidates, JOB_FETCH_CONCURRENCY, async run => {
    const jobs = await github.rest.actions.listJobsForWorkflowRun({
      owner, repo, run_id: run.id, filter: 'latest', per_page: 100,
    })
    return jobs.data.jobs
  })
  let latestSha = ''
  let latestTime = -1
  let ambiguous = false
  for (const jobs of jobSets) {
    for (const job of jobs) {
      if (!/^Deploy(?: |$)/i.test(job.name || '')) continue
      if (job.status !== 'completed') return ''
      if (job.conclusion === 'skipped') continue
      const match = /^Deploy ([0-9a-f]{40})$/.exec(job.name || '')
      const completed = Date.parse(job.completed_at)
      // 旧版 job 可能在开发分支上误报成功，只有新版受保护的远程步骤才算可信。
      const verified = Array.isArray(job.steps) && job.steps.some(step =>
        step.name === 'Deploy verified target' && step.status === 'completed' && step.conclusion === 'success')
      const candidate = match && verified && job.conclusion === 'success' ? match[1] : ''
      if (!Number.isFinite(completed)) return ''
      if (completed > latestTime) {
        latestSha = candidate
        latestTime = completed
        ambiguous = false
      } else if (completed === latestTime && latestSha !== candidate) {
        ambiguous = true
      }
    }
  }
  // 最近部署失败、取消或无法证明精确目标时，保守全量构建。
  return ambiguous ? '' : latestSha
}

module.exports = { findLastDeployment, hasDeploymentSafetyContract }
