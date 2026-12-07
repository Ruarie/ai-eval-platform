// 用于阻止新工作流执行没有精确目标和空基准保护的旧提交。
function hasDeploymentSafetyContract(script) {
  return script.split(/\r?\n/).includes('# DEPLOY_SAFETY_CONTRACT=1')
}

// 只把最近的部署作业确实成功完成时的目标作为基准；失败可能留下部分更新。
async function findLastDeployment(github, owner, repo) {
  const runs = await github.rest.actions.listWorkflowRuns({
    owner, repo, workflow_id: 'deploy.yml', status: 'completed', branch: 'main', per_page: 100,
  })
  let latestSha = ''
  let latestTime = -1
  let ambiguous = false
  for (const run of runs.data.workflow_runs) {
    const jobs = await github.rest.actions.listJobsForWorkflowRun({
      owner, repo, run_id: run.id, filter: 'latest', per_page: 100,
    })
    for (const job of jobs.data.jobs) {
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
